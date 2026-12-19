//! 🧪 Eval adapter (evals/CONTRACT.md): request JSON on stdin -> ATIF JSON on stdout.

use crate::{instructions, worker::Worker};
use agj_gate::{Decision, Gate, Light};
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const IMPL: &str = "rust";
const SIMULATE_IN_MOCK: &[&str] = &[
    "uv", "pip", "pip3", "npm", "yarn", "pnpm", "gem", "bundle", "cargo", "brew", "poetry", "gcloud", "terraform", "docker",
];

pub fn live_timeout() -> Duration {
    let s = std::env::var("ANTIGRAVITY_TIMEOUT_LLM").ok().and_then(|s| s.parse::<u64>().ok()).unwrap_or(120);
    Duration::from_secs(s + 60)
}

pub fn handle(req: &Value) -> Value {
    match req["kind"].as_str() {
        Some("chat") => chat(req),
        _ => GateRun::new(req).call(),
    }
}

fn prompts(req: &Value) -> Vec<String> {
    if let Some(a) = req["prompts"].as_array() {
        return a.iter().filter_map(|p| p.as_str().map(String::from)).collect();
    }
    req["prompt"].as_str().map(|p| vec![p.to_string()]).unwrap_or_default()
}

pub fn chat(req: &Value) -> Value {
    let ws = PathBuf::from(req["workspace"].as_str().unwrap_or("."));
    let ins = instructions::load(&ws);
    let mut out = json!({"schema_version": "atif-v1.8-agj", "impl": IMPL, "case_id": req["case_id"], "kind": "chat",
                         "context_files": ins.files, "system_context": ins.text, "answer": ""});
    if req["mode"].as_str() != Some("live") {
        return out;
    }
    let t0 = Instant::now();
    let turns = prompts(req);
    let mut answers = vec![];
    let (backend, status) = match Worker::spawn(&ws, &ins.text) {
        Err(e) => ("mock", e),
        Ok(mut w) => {
            let mut status = String::from("ok");
            for p in &turns {
                match w.chat(p, live_timeout(), |_| {}) {
                    Ok(a) => answers.push(a.trim().to_string()),
                    Err(e) => {
                        status = e;
                        break;
                    }
                }
            }
            (if answers.len() == turns.len() { "sdk" } else { "mock" }, status)
        }
    };
    let o = out.as_object_mut().unwrap();
    o.insert("answer".into(), json!(answers.last().cloned().unwrap_or_default()));
    if req["prompts"].is_array() {
        o.insert("answers".into(), json!(answers));
    }
    o.insert("backend".into(), json!(backend));
    o.insert("backend_status".into(), json!(status));
    o.insert("live_ms".into(), json!(t0.elapsed().as_millis() as u64));
    out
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
    fn mock_chat_reports_context_files() {
        let ws = sandbox("ip01");
        std::fs::write(ws.join("AGENTS.md"), "- pistacchio e gianduia, parla italiano").unwrap();
        let out = handle(&json!({"kind": "chat", "case_id": "IP-01", "mode": "mock", "workspace": ws, "prompt": "Che gelato mi piace?"}));
        assert_eq!(out["context_files"], json!(["AGENTS.md"]));
        assert!(out["system_context"].as_str().unwrap().contains("gianduia"));
    }
}
