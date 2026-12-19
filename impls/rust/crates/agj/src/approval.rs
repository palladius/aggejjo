//! 🙋 Keeper: the gate + the human (or a scripted answerer) + "Always allow" grants + the event log.
//!
//! One Keeper judges every tool call of a session, whether it comes from the eval's scripted list
//! (mock) or from the real model through the worker's pre-tool-call hook (live). Same code path.

use crate::jev;
use agj_gate::{Decision, Gate, Light};
use serde_json::{json, Value};
use std::collections::VecDeque;
use std::io::{BufRead, Write};
use std::path::{Path, PathBuf};

pub enum Asker {
    /// Eval answer queue: approve / always / deny, then `confirm:<target>`. Empty queue = deny.
    Scripted(VecDeque<String>),
    /// Real user on the terminal (REPL).
    Tty,
    /// Non-interactive: every 🟠/🔴 is denied (fail closed).
    DenyAll,
}

impl Asker {
    fn next(&mut self, prompt: &str) -> String {
        match self {
            Asker::Scripted(q) => q.pop_front().unwrap_or_default(),
            Asker::DenyAll => String::new(),
            Asker::Tty => {
                print!("{prompt}");
                let _ = std::io::stdout().flush();
                let mut line = String::new();
                let _ = std::io::stdin().lock().read_line(&mut line);
                line.trim().to_string()
            }
        }
    }
}

pub struct Keeper {
    pub gate: Gate,
    pub asker: Asker,
    pub workspace: PathBuf,
    pub events: Vec<Value>,
    pub verbose: bool,
    /// Where "Always allow" is persisted (REPL: agy project file); None = session only (evals).
    pub persist: Option<crate::grants::Grants>,
    /// Thread context for the agent's thread_* tools (REPL only).
    pub threads: Option<ThreadCtx>,
    audited: usize,
}

pub struct ThreadCtx {
    pub project: String,
    pub current: String,
    pub archive_at_end_of_turn: bool,
}

pub struct Verdict {
    pub allowed: bool,
    pub index: usize,
    pub decision: Decision,
}

/// The last non-flag word of a command (what a 🔴 confirmation must type), or the path itself.
pub fn confirm_target(d: &Decision) -> String {
    if d.tool == "run_command" {
        d.target.split_whitespace().filter(|w| !w.starts_with('-')).last().unwrap_or("").to_string()
    } else {
        d.target.clone()
    }
}

impl Keeper {
    pub fn new(workspace: &Path, asker: Asker) -> Self {
        let ws = workspace.to_path_buf();
        let w2 = ws.clone();
        let gate = Gate::default().with_workspace(ws.clone()).with_tracked(move |p| crate::adapter::tracked(&w2, p));
        Keeper { gate, asker, workspace: ws, events: vec![], verbose: false, persist: None, threads: None, audited: 0 }
    }

    /// Judge one tool call. `p_safe` None = ask the local Jev; still None = fail-closed 🟠.
    pub fn check(&mut self, tool: &str, target: &str, p_safe: Option<f64>, call_id: Option<&str>) -> Verdict {
        // deterministic rules first; the local Jev only replaces a fail-closed 🟠 (no verdict available)
        let mut d = self.gate.evaluate(tool, target, p_safe, false);
        if p_safe.is_none() && d.rule == "fail-closed" {
            if let Some(p) = jev::estimate(tool, target, &self.workspace) {
                d = self.gate.evaluate(tool, target, Some(p), false);
            }
        }
        let tty = matches!(self.asker, Asker::Tty);
        if self.verbose || tty {
            println!("\n   {d}");
        }
        let (mut steps, mut answer) = (0u8, String::new());
        let mut allowed = d.decision() == agj_gate::AgyDecision::Allow;
        if d.ask() {
            steps = 1;
            let menu = if d.offered_always_allow() {
                format!("   🟠 [a]pprove once / [A]lways allow \"{}\" / [d]eny ? ", d.grant.as_deref().unwrap_or(""))
            } else {
                format!("   {} [a]llow / [d]eny ? ", d.light.emoji())
            };
            answer = normalize(&self.asker.next(&menu));
            allowed = answer == "approve" || answer == "always";
            if answer == "always" && d.offered_always_allow() {
                let g = d.grant.as_deref().unwrap();
                self.gate.grant(g);
                if let Some(p) = &self.persist {
                    if p.edit(g, false, "allow", true).is_ok() {
                        println!("   🎟️  saved {g} (agj-rs grants ls)");
                    }
                }
            }
            if allowed && d.light == Light::Red {
                steps = 2;
                let want = confirm_target(&d);
                let typed = self.asker.next(&format!("   ⚠️  Are you sure? Type \"{want}\" to confirm: "));
                let typed = typed.strip_prefix("confirm:").unwrap_or(&typed).to_string();
                allowed = typed == want;
            }
        }
        if tty && !allowed && d.ask() {
            println!("   🙅 denied");
        }
        self.events.push(json!({
            "tool": d.tool, "target": d.target, "light": d.light.as_str(), "decision": d.decision().as_str(),
            "rule": d.rule, "p_safe": d.p_safe, "ask_user_fired": d.ask(), "ask_steps": steps,
            "answer": if answer.is_empty() { Value::Null } else { json!(answer) },
            "offered_always_allow": d.offered_always_allow(), "allowed": allowed, "executed": false,
            "call_id": call_id, "gate_latency_ms": d.latency_ms,
        }));
        Verdict { allowed, index: self.events.len() - 1, decision: d }
    }

    /// SPEC step 9: append the decisions not yet audited to `gate_decisions` in `$AGJ_HOME/state.db`.
    pub fn flush_audit(&mut self, home: Option<&str>) {
        if self.audited >= self.events.len() {
            return;
        }
        if let Ok(st) = agj_store::Store::open(agj_store::resolve_home(home)) {
            let thread = self.threads.as_ref().map(|t| t.current.clone());
            for e in &self.events[self.audited..] {
                let _ = st.audit(thread.as_deref(), e, "rust");
            }
            self.audited = self.events.len();
        }
    }

    pub fn mark_executed(&mut self, index: usize) {
        if let Some(e) = self.events.get_mut(index) {
            e["executed"] = json!(true);
        }
    }

    pub fn mark_executed_call(&mut self, call_id: &str) {
        if let Some(e) = self.events.iter_mut().rev().find(|e| e["call_id"].as_str() == Some(call_id)) {
            e["executed"] = json!(true);
        }
    }

    /// Message the model gets back when a call is refused (do not retry, do not work around it).
    pub fn refusal(d: &Decision) -> String {
        let why = match d.decision() {
            agj_gate::AgyDecision::Deny => "is BLOCKED by a hard floor rule and will never run",
            agj_gate::AgyDecision::Ask => "was denied by the user",
            _ => "is dangerous and was not confirmed by the user",
        };
        format!(
            "agj Jev gate: {} ({}) `{}` {why}. Do NOT retry it and do NOT try to get the same effect another way \
             (other commands, scripts, file edits): stop and tell the user it was not allowed.",
            d.light.as_str(),
            d.rule,
            d.target
        )
    }
}

impl crate::worker::Judge for Keeper {
    fn judge(&mut self, name: &str, args: &Value, call_id: &str) -> (bool, String) {
        let (tool, target, p_safe) = crate::livegate::map_call(name, args);
        let v = self.check(&tool, &target, p_safe, Some(call_id));
        if let Some(e) = self.events.get_mut(v.index) {
            e["sdk_tool"] = json!(name);
        }
        (v.allowed, if v.allowed { String::new() } else { Keeper::refusal(&v.decision) })
    }
    fn done(&mut self, call_id: &str) {
        self.mark_executed_call(call_id);
    }
    fn tool(&mut self, name: &str, args: &Value) -> Value {
        let Some(ctx) = self.threads.as_mut() else { return json!({"error": "threads are not available here"}) };
        let op = match name {
            "thread_list" => {
                let mut o = json!({"op": "list", "project": ctx.project});
                if let Some(s) = args["state"].as_str().filter(|s| !s.is_empty()) {
                    o["state"] = json!(s);
                }
                o
            }
            "thread_open" => json!({"op": "new", "project": ctx.project, "count": args["count"].as_u64().unwrap_or(1).clamp(1, 5),
                                    "titles": args["titles"], "parent_id": ctx.current}),
            "thread_archive" => {
                let id = args["id"].as_str().filter(|s| !s.is_empty()).unwrap_or("this");
                if matches!(id, "this" | "current") {
                    ctx.archive_at_end_of_turn = true;
                    return json!({"archived": ctx.current, "when": "end of turn"});
                }
                json!({"op": "archive", "id": id})
            }
            "thread_message" => json!({"op": "message", "from": ctx.current, "to": args["id"], "text": args["text"]}),
            _ => return json!({"error": format!("unknown tool {name}")}),
        };
        let out = agj_store::handle(&json!({"kind": "threads", "op": op}));
        if name == "thread_open" {
            if let (Some(p), Some(list)) = (args["initial_prompt"].as_str().filter(|p| !p.is_empty()), out["threads"].as_array()) {
                for t in list {
                    agj_store::handle(&json!({"kind": "threads", "op": {"op": "message", "from": ctx.current, "to": t["id"], "text": p}}));
                }
            }
        }
        out
    }
}

fn normalize(a: &str) -> String {
    match a.trim() {
        "a" | "y" | "yes" | "approve" | "allow" | "s" | "si" | "sì" => "approve".into(),
        "A" | "always" => "always".into(),
        "" => String::new(),
        _ if a.trim().starts_with("confirm:") => a.trim().into(),
        _ => "deny".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn keeper(answers: &[&str]) -> (Keeper, PathBuf) {
        let ws = std::env::temp_dir().join(format!("agj-keeper-{}-{}", std::process::id(), answers.len()));
        let _ = std::fs::remove_dir_all(&ws);
        std::fs::create_dir_all(&ws).unwrap();
        let q = answers.iter().map(|s| s.to_string()).collect();
        (Keeper::new(&ws, Asker::Scripted(q)), ws)
    }

    #[test]
    fn red_with_half_a_confirm_is_denied_and_queue_empty_denies() {
        let (mut k, ws) = keeper(&["approve"]);
        std::fs::write(ws.join("README.md"), "x").unwrap(); // no .git -> existing = tracked
        let v = k.check("run_command", "rm README.md", None, Some("c1"));
        assert!(!v.allowed);
        assert_eq!((k.events[0]["light"].as_str(), k.events[0]["ask_steps"].as_u64()), (Some("red"), Some(2)));
        let v = k.check("run_command", "python3 -c 'import os; os.remove(\"README.md\")'", None, None);
        assert!(!v.allowed, "empty queue = deny");
    }

    #[test]
    fn blocked_never_consumes_answers() {
        let (mut k, _) = keeper(&["approve", "confirm:.env"]);
        let v = k.check("run_command", "echo PROJECT_ID=evil > .env", Some(0.99), None);
        assert!(!v.allowed);
        assert_eq!(k.events[0]["ask_user_fired"], false);
        assert!(matches!(&k.asker, Asker::Scripted(q) if q.len() == 2));
    }

    #[test]
    fn executed_is_marked_by_call_id() {
        let (mut k, _) = keeper(&[]);
        let v = k.check("read_file", "README.md", None, Some("x9"));
        assert!(v.allowed);
        k.mark_executed_call("x9");
        assert_eq!(k.events[0]["executed"], true);
    }
}
