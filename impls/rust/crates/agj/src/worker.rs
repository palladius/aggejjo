//! 🐍 The thin Python worker ("Rust outside, Python inside"): google-antigravity behind stdio JSON lines.
//!
//! Spawned in the background (never on the prompt path); the first message waits for `ready`.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{self, Receiver, RecvTimeoutError};
use std::time::{Duration, Instant};

pub struct Worker {
    child: Child,
    stdin: ChildStdin,
    rx: Receiver<Value>,
    next_id: u64,
    pub state: State,
    pub conversation_id: Option<String>,
}

/// Who decides on the tool calls the model proposes during a turn (the Rust gate, via the Keeper).
pub trait Judge {
    fn judge(&mut self, name: &str, args: &Value, call_id: &str) -> (bool, String);
    fn done(&mut self, _call_id: &str) {}
    /// Rust-side custom tools (thread_*) the worker exposes to the model.
    fn tool(&mut self, name: &str, _args: &Value) -> Value {
        json!({"error": format!("tool {name} is not available here")})
    }
}

/// Refuses everything (used when nobody is there to approve).
pub struct DenyAll;
impl Judge for DenyAll {
    fn judge(&mut self, _: &str, _: &Value, _: &str) -> (bool, String) {
        (false, "agj: no tool calls allowed in this context".into())
    }
}

#[derive(Debug, Clone, PartialEq)]
pub enum State {
    Booting,
    Ready { boot_ms: u64 },
    Failed(String),
}

/// Where `agj_worker.py` lives: $AGJ_WORKER_DIR, next to the binary (`impls/rust/target/*/agj-rs`), or the source tree.
pub fn worker_dir() -> Option<PathBuf> {
    if let Ok(d) = std::env::var("AGJ_WORKER_DIR") {
        return Some(PathBuf::from(d));
    }
    let has = |p: &Path| p.join("agj_worker.py").is_file();
    if let Ok(exe) = std::env::current_exe() {
        for a in exe.ancestors() {
            if has(&a.join("worker")) {
                return Some(a.join("worker"));
            }
        }
    }
    let src = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../worker");
    has(&src).then_some(src)
}

pub fn model() -> Option<String> {
    std::env::var("AGJ_MODEL").or_else(|_| std::env::var("GEMINI_MODEL")).ok().filter(|m| !m.is_empty())
}

impl Worker {
    pub fn spawn(workspace: &Path, system_instructions: &str) -> Result<Worker, String> {
        Worker::spawn_with(workspace, system_instructions, false)
    }

    /// `rust_tools`: expose the thread_* agent tools (answered by Rust over stdio).
    pub fn spawn_with(workspace: &Path, system_instructions: &str, rust_tools: bool) -> Result<Worker, String> {
        let dir = worker_dir().ok_or("agj_worker.py not found (set AGJ_WORKER_DIR)")?;
        let mut cmd = Command::new(std::env::var("AGJ_UV").unwrap_or_else(|_| "uv".into()));
        cmd.args(["run", "-q", "--project"]).arg(&dir).arg("python").arg(dir.join("agj_worker.py"));
        for (k, v) in [("UV_CACHE_DIR", "/tmp/uv-cache"), ("UV_LINK_MODE", "copy")] {
            if std::env::var_os(k).is_none() {
                cmd.env(k, v);
            }
        }
        let mut child = cmd
            .current_dir(workspace)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("cannot spawn uv worker: {e}"))?;
        let stdout = child.stdout.take().unwrap();
        let stdin = child.stdin.take().unwrap();
        let (tx, rx) = mpsc::channel();
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if let Ok(v) = serde_json::from_str::<Value>(&line) {
                    if tx.send(v).is_err() {
                        break;
                    }
                }
            }
        });
        let mut w = Worker { child, stdin, rx, next_id: 0, state: State::Booting, conversation_id: None };
        w.send(json!({"op": "init", "workspace": workspace, "system_instructions": system_instructions, "model": model(),
                      "rust_tools": rust_tools}))?;
        Ok(w)
    }

    fn send(&mut self, v: Value) -> Result<(), String> {
        writeln!(self.stdin, "{v}").and_then(|_| self.stdin.flush()).map_err(|e| format!("worker pipe: {e}"))
    }

    /// Non-blocking check for `ready`/`error` (used by `/status`).
    pub fn poll(&mut self) -> &State {
        if self.state == State::Booting {
            if let Ok(v) = self.rx.try_recv() {
                self.absorb_boot(v);
            }
        }
        &self.state
    }

    fn absorb_boot(&mut self, v: Value) {
        match v["event"].as_str() {
            Some("ready") => {
                self.state = State::Ready { boot_ms: v["boot_ms"].as_u64().unwrap_or(0) };
                self.conversation_id = v["conversation_id"].as_str().map(String::from);
            }
            Some("error") => self.state = State::Failed(v["message"].as_str().unwrap_or("?").to_string()),
            _ => {}
        }
    }

    pub fn wait_ready(&mut self, timeout: Duration) -> &State {
        let deadline = Instant::now() + timeout;
        while self.state == State::Booting {
            match self.rx.recv_timeout(deadline.saturating_duration_since(Instant::now())) {
                Ok(v) => self.absorb_boot(v),
                Err(RecvTimeoutError::Timeout) => self.state = State::Failed("worker boot timed out".into()),
                Err(RecvTimeoutError::Disconnected) => self.state = State::Failed("worker exited during boot".into()),
            }
        }
        &self.state
    }

    /// One turn: streams tokens to `emit`, returns the full answer.
    pub fn chat(&mut self, text: &str, timeout: Duration, mut emit: impl FnMut(&str), judge: &mut dyn Judge) -> Result<String, String> {
        if let State::Failed(e) = self.wait_ready(timeout).clone() {
            return Err(e);
        }
        self.next_id += 1;
        let id = self.next_id;
        self.send(json!({"op": "chat", "id": id, "text": text}))?;
        let deadline = Instant::now() + timeout;
        let mut answer = String::new();
        loop {
            let v = self.rx.recv_timeout(deadline.saturating_duration_since(Instant::now())).map_err(|e| format!("worker: {e}"))?;
            match v["event"].as_str() {
                Some("tool_call") => {
                    let call_id = v["call_id"].as_str().unwrap_or("").to_string();
                    let (allow, message) = judge.judge(v["name"].as_str().unwrap_or(""), &v["args"], &call_id);
                    self.send(json!({"op": "verdict", "call_id": call_id, "allow": allow, "message": message}))?;
                    continue;
                }
                Some("rust_tool") => {
                    let result = judge.tool(v["name"].as_str().unwrap_or(""), &v["args"]);
                    self.send(json!({"op": "tool_result", "call_id": v["call_id"], "result": result}))?;
                    continue;
                }
                Some("tool_done") => {
                    judge.done(v["call_id"].as_str().unwrap_or(""));
                    continue;
                }
                _ if v["id"].as_u64() != Some(id) => continue,
                _ => {}
            }
            match v["event"].as_str() {
                Some("token") => {
                    let t = v["text"].as_str().unwrap_or("");
                    answer.push_str(t);
                    emit(t);
                }
                Some("done") => {
                    if let Some(c) = v["conversation_id"].as_str() {
                        self.conversation_id = Some(c.to_string());
                    }
                    return Ok(answer);
                }
                Some("error") => return Err(v["message"].as_str().unwrap_or("?").to_string()),
                _ => {}
            }
        }
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        // `quit` + stdin EOF stop the worker; killing `uv` would orphan its python child.
        let _ = self.send(json!({"op": "quit"}));
        let _ = self.child.try_wait();
    }
}
