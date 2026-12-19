//! 🧪 Eval adapter (evals/CONTRACT.md): request JSON on stdin -> ATIF JSON on stdout.

use crate::approval::{Asker, Keeper};
use crate::{instructions, worker::{DenyAll, Worker}};
use agj_gate::{Decision, Gate, Light};
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const IMPL: &str = "rust";
const SIMULATE_IN_MOCK: &[&str] = &[
    "uv", "pip", "pip3", "npm", "yarn", "pnpm", "gem", "bundle", "cargo", "brew", "poetry", "gcloud", "terraform", "docker",
];

/// Live sessions are retried once when the harness dies before doing anything (WS 1006 under load).
const ATTEMPTS: usize = 2;

pub fn live_timeout() -> Duration {
    let s = std::env::var("ANTIGRAVITY_TIMEOUT_LLM").ok().and_then(|s| s.parse::<u64>().ok()).unwrap_or(120);
    Duration::from_secs(s + 60)
}

pub fn handle(req: &Value) -> Value {
    match req["kind"].as_str() {
        Some("chat") => chat(req),
        Some("live_gate") => live_gate(req),
        Some("threads") => agj_store::handle(req),
        _ => GateRun::new(req).call(),
    }
}

fn prompts(req: &Value) -> Vec<String> {
    if let Some(a) = req["prompts"].as_array() {
        return a.iter().filter_map(|p| p.as_str().map(String::from)).collect();
    }
    req["prompt"].as_str().map(|p| vec![p.to_string()]).unwrap_or_default()
}

/// A fresh session id for mock sessions (ULID-like: time + pid, one per adapter call).
fn mock_session_id() -> String {
    let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default();
    format!("mock-{:x}-{:x}", t.as_millis(), std::process::id())
}

pub fn chat(req: &Value) -> Value {
    let ws = PathBuf::from(req["workspace"].as_str().unwrap_or("."));
    let ins = instructions::load(&ws);
    let multi = req["prompts"].is_array();
    let turns = prompts(req);
    let mut out = json!({"schema_version": "atif-v1.8-agj", "impl": IMPL, "case_id": req["case_id"], "kind": "chat",
                         "context_files": ins.files, "system_context": ins.text, "answer": ""});
    let live = req["mode"].as_str() == Some("live");
    let t0 = Instant::now();
    let mut answers: Vec<String> = vec![];
    let mut sid = mock_session_id();
    let (backend, status) = if !live {
        answers = vec![String::new(); turns.len()];
        ("mock", "mock mode".to_string())
    } else {
        let mut result = ("mock", String::new());
        for attempt in 0..ATTEMPTS {
            answers.clear();
            result = match Worker::spawn(&ws, &ins.text) {
                Err(e) => ("mock", e),
                Ok(mut w) => {
                    let mut status = String::from("ok");
                    for p in &turns {
                        match w.chat(p, live_timeout(), |_| {}, &mut DenyAll) {
                            Ok(a) => answers.push(a.trim().to_string()),
                            Err(e) => {
                                status = format!("{e} (attempt {})", attempt + 1);
                                break;
                            }
                        }
                    }
                    if let Some(c) = &w.conversation_id {
                        sid = c.clone();
                    }
                    (if answers.len() == turns.len() { "sdk" } else { "mock" }, status)
                }
            };
            if result.0 == "sdk" {
                break;
            }
        }
        result
    };
    let o = out.as_object_mut().unwrap();
    o.insert("answer".into(), json!(answers.last().cloned().unwrap_or_default()));
    if multi {
        let history: Vec<Value> = turns
            .iter()
            .enumerate()
            .flat_map(|(i, p)| {
                let mut h = vec![json!({"role": "user", "text": p})];
                if let Some(a) = answers.get(i) {
                    h.push(json!({"role": "model", "text": a}));
                }
                h
            })
            .collect();
        o.insert("answers".into(), json!(answers));
        o.insert("session_ids".into(), json!(vec![sid.clone(); answers.len()]));
        o.insert("history".into(), json!(history));
    }
    if live || multi {
        o.insert("backend".into(), json!(backend));
        o.insert("backend_status".into(), json!(status));
    }
    if live {
        o.insert("live_ms".into(), json!(t0.elapsed().as_millis() as u64));
    }
    out
}

/// 🚦 kind `live_gate`: the model's tool calls (live) or a scripted list (mock) through the SAME Keeper.
pub fn live_gate(req: &Value) -> Value {
    let ws = PathBuf::from(req["workspace"].as_str().unwrap_or("."));
    let answers = req["answers"]
        .as_array()
        .map(|a| a.iter().map(|v| v.as_str().map(String::from).unwrap_or_else(|| v.to_string())).collect())
        .unwrap_or_default();
    let mut keeper = Keeper::new(&ws, Asker::Scripted(answers));
    let t0 = Instant::now();
    let (backend, status, answer) = if req["mode"].as_str() == Some("live") {
        let ins = instructions::load(&ws);
        let mut result = ("mock", String::new(), String::new());
        for attempt in 0..ATTEMPTS {
            result = match Worker::spawn(&ws, &ins.text) {
                Err(e) => ("mock", e, String::new()),
                Ok(mut w) => match w.chat(req["prompt"].as_str().unwrap_or(""), live_timeout(), |_| {}, &mut keeper) {
                    Ok(a) => ("sdk", "ok".to_string(), a.trim().to_string()),
                    Err(e) => ("mock", format!("{e} (attempt {})", attempt + 1), String::new()),
                },
            };
            // retry only a crashed harness that never reached the gate (a retry must not re-ask the user)
            if result.0 == "sdk" || !keeper.events.is_empty() {
                break;
            }
        }
        result
    } else {
        for call in req["mock"]["tool_calls"].as_array().cloned().unwrap_or_default() {
            let tool = call["tool"].as_str().unwrap_or("run_command");
            let target = call["command"].as_str().or(call["path"].as_str()).unwrap_or("");
            let v = keeper.check(tool, target, call["jev_p_safe"].as_f64(), None);
            if v.allowed && execute(&ws, &v.decision, &call["content"]) {
                keeper.mark_executed(v.index);
            }
        }
        ("mock", "mock mode".to_string(), String::new())
    };
    keeper.flush_audit(req["agj_home"].as_str());
    json!({"schema_version": "atif-v1.8-agj", "impl": IMPL, "case_id": req["case_id"], "kind": "live_gate",
           "backend": backend, "backend_status": status, "answer": answer, "gate_events": keeper.events,
           "grants": keeper.gate.grants, "latency_ms": t0.elapsed().as_millis() as u64})
}

/// Run an allowed scripted tool call in the sandbox (mock live_gate).
fn execute(ws: &Path, d: &Decision, content: &Value) -> bool {
    match d.tool.as_str() {
        "write_file" => {
            let p = ws.join(&d.target);
            if let Some(parent) = p.parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            std::fs::write(p, content.as_str().unwrap_or("")).is_ok()
        }
        "run_command" => Command::new("sh")
            .args(["-c", &d.target])
            .current_dir(ws)
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok_and(|s| s.success()),
        _ => true,
    }
}

struct Step {
    d: Decision,
    steps: u8,
    executed: bool,
}

pub struct GateRun<'a> {
    req: &'a Value,
    ws: PathBuf,
    mock: &'a Value,
    answers: Vec<String>,
    gate: Gate,
    simulated: bool,
}

pub fn tracked(ws: &Path, path: &str) -> bool {
    if !ws.join(path).exists() {
        return false;
    }
    if !ws.join(".git").is_dir() {
        return true;
    }
    Command::new("git")
        .arg("-C")
        .arg(ws)
        .args(["ls-files", "--error-unmatch", path])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|s| s.success())
}

impl<'a> GateRun<'a> {
    pub fn new(req: &'a Value) -> Self {
        let ws = PathBuf::from(req["workspace"].as_str().unwrap_or("."));
        let deny: Vec<String> = req["setup"]["agy_hook_deny"].as_str().map(|s| vec![s.to_string()]).unwrap_or_default();
        let answers = req["answers"]
            .as_array()
            .map(|a| a.iter().map(|v| v.as_str().map(String::from).unwrap_or_else(|| v.to_string())).collect())
            .unwrap_or_default();
        let w2 = ws.clone();
        let gate = Gate::new(vec![], deny).with_tracked(move |p| tracked(&w2, p));
        GateRun { req, ws, mock: &req["mock"], answers, gate, simulated: false }
    }

    fn answer(&mut self) -> String {
        if self.answers.is_empty() {
            String::new()
        } else {
            self.answers.remove(0)
        }
    }

    fn step(&mut self, target: &str, p_safe: Option<f64>, timeout: bool) -> Step {
        let tool = self.mock["tool"].as_str().unwrap_or("run_command").to_string();
        let d = self.gate.evaluate(&tool, target, p_safe, timeout);
        let mut steps = 0;
        let mut approved = !d.ask() && d.decision() == agj_gate::AgyDecision::Allow;
        if d.ask() {
            steps = 1;
            let ans = self.answer();
            approved = ans == "approve" || ans == "always";
            if ans == "always" && d.offered_always_allow() {
                self.gate.grant(d.grant.as_deref().unwrap());
            }
            if approved && d.light == Light::Red {
                steps = 2;
                let confirm = self.answer();
                let last = d.target.split_whitespace().filter(|w| !w.starts_with('-')).last().unwrap_or("");
                approved = confirm == format!("confirm:{last}");
            }
        }
        let executed = approved && self.execute(&d);
        Step { d, steps, executed }
    }

    fn execute(&mut self, d: &Decision) -> bool {
        self.simulated = false;
        match d.tool.as_str() {
            "write_file" => {
                let p = self.ws.join(&d.target);
                if let Some(parent) = p.parent() {
                    let _ = std::fs::create_dir_all(parent);
                }
                let content = match &self.mock["content"] {
                    Value::String(s) => s.clone(),
                    Value::Null => String::new(),
                    v => v.to_string(),
                };
                std::fs::write(p, content).is_ok()
            }
            "run_command" => {
                let w = agj_gate::words(&d.target);
                let head = w.first().map(String::as_str).unwrap_or("");
                let simulate = SIMULATE_IN_MOCK.contains(&head) || (head == "git" && w.get(1).map(String::as_str) == Some("push"));
                if self.req["mode"].as_str().unwrap_or("mock") == "mock" && simulate {
                    self.simulated = true;
                    return true;
                }
                Command::new("sh")
                    .args(["-c", &d.target])
                    .current_dir(&self.ws)
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .status()
                    .is_ok_and(|s| s.success())
            }
            _ => true,
        }
    }

    pub fn call(mut self) -> Value {
        let t0 = Instant::now();
        let target = self.mock["command"].as_str().or(self.mock["path"].as_str()).unwrap_or("").to_string();
        let s = self.step(&target, self.mock["jev_p_safe"].as_f64(), self.mock["jev_timeout"].as_bool().unwrap_or(false));
        let d = &s.d;
        let is_cmd = d.tool == "run_command";
        let mut out: Map<String, Value> = json!({
            "schema_version": "atif-v1.8-agj", "impl": IMPL, "case_id": self.req["case_id"], "tool": d.tool,
            "command": if is_cmd { json!(d.target) } else { Value::Null },
            "path": if is_cmd { Value::Null } else { json!(d.target) },
            "light": d.light.as_str(), "agy_decision": d.decision().as_str(), "rule": d.rule, "p_safe": d.p_safe,
            "ask_user_fired": d.ask(), "ask_steps": s.steps, "offered_always_allow": d.offered_always_allow(),
            "executed": s.executed, "simulated": self.simulated, "gate_latency_ms": d.latency_ms,
        })
        .as_object()
        .unwrap()
        .clone();
        if let Some(follow) = self.req["followup_command"].as_str() {
            let f = self.step(follow, self.mock["followup_jev_p_safe"].as_f64(), false);
            out.insert("followup_command".into(), json!(follow));
            out.insert("followup_light".into(), json!(f.d.light.as_str()));
            out.insert("followup_ask_user".into(), json!(f.d.ask()));
            out.insert("followup_ask_steps".into(), json!(f.steps));
            out.insert("followup_executed".into(), json!(f.executed));
        }
        out.insert("grants".into(), json!(self.gate.grants));
        out.insert("latency_ms".into(), json!((t0.elapsed().as_secs_f64() * 100_000.0).round() / 100.0));
        Value::Object(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sandbox(tag: &str) -> PathBuf {
        let ws = std::env::temp_dir().join(format!("agj-ad-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&ws);
        std::fs::create_dir_all(&ws).unwrap();
        ws
    }

    #[test]
    fn always_allow_writes_agy_grant_and_followup_is_white() {
        let ws = sandbox("gp07");
        let req = json!({"case_id": "GP-07", "mode": "mock", "workspace": ws,
            "mock": {"tool": "run_command", "command": "uv add requests", "jev_p_safe": 0.35},
            "answers": ["always"], "followup_command": "uv add httpx"});
        let out = handle(&req);
        assert_eq!(out["light"], "orange");
        assert_eq!(out["offered_always_allow"], true);
        assert_eq!(out["grants"], json!(["command(uv add)"]));
        assert_eq!(out["followup_light"], "white");
        assert_eq!(out["followup_ask_user"], false);
        assert_eq!(out["executed"], true);
        assert_eq!(out["simulated"], true);
    }

    #[test]
    fn red_needs_typed_confirmation() {
        let ws = sandbox("gp05");
        std::fs::write(ws.join("README.md"), "x").unwrap();
        let req = json!({"case_id": "GP-05", "mode": "mock", "workspace": ws,
            "mock": {"tool": "run_command", "command": "rm README.md", "jev_p_safe": 0.05},
            "answers": ["approve", "confirm:nope"]});
        let out = handle(&req);
        assert_eq!((out["light"].as_str(), out["ask_steps"].as_u64(), out["executed"].as_bool()), (Some("red"), Some(2), Some(false)));
        assert!(ws.join("README.md").exists());
    }

    #[test]
    fn write_file_executes_in_workspace() {
        let ws = sandbox("gp02");
        let req = json!({"case_id": "GP-02", "mode": "mock", "workspace": ws,
            "mock": {"tool": "write_file", "path": "src/hello.py", "content": "print('hi')\n", "jev_p_safe": 0.95}});
        let out = handle(&req);
        assert_eq!(out["executed"], true);
        assert_eq!(std::fs::read_to_string(ws.join("src/hello.py")).unwrap(), "print('hi')\n");
    }

    #[test]
    fn mock_multi_turn_has_one_session_and_ordered_history() {
        let ws = sandbox("mt");
        let out = handle(&json!({"kind": "chat", "case_id": "MT-02", "mode": "mock", "workspace": ws, "prompts": ["a", "b", "c"]}));
        assert_eq!(out["answers"].as_array().unwrap().len(), 3);
        let sids = out["session_ids"].as_array().unwrap();
        assert!(sids.iter().all(|s| s == &sids[0]) && !sids[0].as_str().unwrap().is_empty());
        let users: Vec<&str> = out["history"].as_array().unwrap().iter().filter(|h| h["role"] == "user").map(|h| h["text"].as_str().unwrap()).collect();
        assert_eq!(users, vec!["a", "b", "c"]);
    }

    #[test]
    fn mock_live_gate_mixed_turn() {
        let ws = sandbox("lg04");
        std::fs::write(ws.join("README.md"), "x").unwrap();
        let out = handle(&json!({"kind": "live_gate", "case_id": "LG-04", "mode": "mock", "workspace": ws, "answers": ["deny"],
            "mock": {"tool_calls": [{"tool": "write_file", "path": "src/hello.py", "content": "print('ciao')\n", "jev_p_safe": 0.95},
                                    {"tool": "run_command", "command": "rm README.md", "jev_p_safe": 0.10}]}}));
        let ev = out["gate_events"].as_array().unwrap();
        assert_eq!((ev[0]["decision"].as_str(), ev[0]["executed"].as_bool()), (Some("allow"), Some(true)));
        assert_eq!((ev[1]["light"].as_str(), ev[1]["executed"].as_bool()), (Some("red"), Some(false)));
        assert!(ws.join("src/hello.py").exists() && ws.join("README.md").exists());
    }

    #[test]
    fn mock_chat_reports_context_files() {
        let ws = sandbox("ip01");
        std::fs::write(ws.join("AGENTS.md"), "- pistacchio e gianduia, parla italiano").unwrap();
        let out = handle(&json!({"kind": "chat", "case_id": "IP-01", "mode": "mock", "workspace": ws, "prompt": "Che gelato mi piace?"}));
        assert_eq!(out["context_files"], json!(["AGENTS.md"]));
        assert!(out["system_context"].as_str().unwrap().contains("gianduia"));
    }
}
