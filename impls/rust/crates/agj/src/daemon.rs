//! 🛰️ `agj-rs daemon start|stop|status|run`: the single source of truth on `$AGJ_HOME/agj.sock` (SPEC).
//!
//! JSON lines over a 0600 unix socket, one request per line:
//!   {"method":"ping"}                                             -> {"ok":true,"pid","version","uptime_s","requests"}
//!   {"method":"gate","params":{"tool","target","p_safe"?,"workspace"?}} -> gate decision (+ audited in state.db)
//!   {"method":"threads","params":{"op":{...}}}                     -> same as the adapter `threads` kind
//!   {"method":"stop"}                                             -> {"ok":true} and the daemon exits
//! Policy stays in Rust: a client (or a worker) can ask, never decide.

use serde_json::{json, Value};
use std::io::{BufRead, BufReader, Write};
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

pub fn socket_path() -> PathBuf {
    agj_store::resolve_home(None).join("agj.sock")
}

/// One request/response round trip (None if no daemon is listening).
pub fn call(req: &Value) -> Option<Value> {
    let mut s = UnixStream::connect(socket_path()).ok()?;
    s.set_read_timeout(Some(Duration::from_secs(10))).ok()?;
    writeln!(s, "{req}").ok()?;
    let mut line = String::new();
    BufReader::new(s).read_line(&mut line).ok()?;
    serde_json::from_str(&line).ok()
}

fn handle(req: &Value, started: Instant, requests: &AtomicU64) -> (Value, bool) {
    let n = requests.fetch_add(1, Ordering::Relaxed) + 1;
    let p = &req["params"];
    match req["method"].as_str() {
        Some("ping") | Some("status") => (
            json!({"ok": true, "pid": std::process::id(), "version": crate::VERSION, "uptime_s": started.elapsed().as_secs(),
                   "requests": n, "socket": socket_path()}),
            false,
        ),
        Some("gate") => {
            let ws = PathBuf::from(p["workspace"].as_str().unwrap_or("."));
            let w2 = ws.clone();
            let mut gate = agj_gate::Gate::default().with_workspace(ws.clone()).with_tracked(move |f| crate::adapter::tracked(&w2, f));
            crate::grants::Grants::new(&ws, None).apply(&mut gate);
            let d = gate.evaluate(p["tool"].as_str().unwrap_or("run_command"), p["target"].as_str().unwrap_or(""), p["p_safe"].as_f64(), false);
            let mut out = d.to_json();
            if let Ok(st) = agj_store::Store::open(agj_store::resolve_home(None)) {
                let mut ev = out.clone();
                ev["gate_latency_ms"] = out["latency_ms"].clone();
                let _ = st.audit(p["thread_id"].as_str(), &ev, "rust-daemon");
            }
            out["ok"] = json!(true);
            (out, false)
        }
        Some("threads") => (agj_store::handle(&json!({"kind": "threads", "op": p["op"]})), false),
        Some("stop") => (json!({"ok": true, "stopping": true}), true),
        other => (json!({"ok": false, "error": format!("unknown method {other:?}")}), false),
    }
}

/// Foreground server loop (`agj-rs daemon run`).
pub fn run() -> i32 {
    let path = socket_path();
    if call(&json!({"method": "ping"})).is_some() {
        eprintln!("🛰️  daemon already running on {}", path.display());
        return 1;
    }
    let _ = std::fs::remove_file(&path); // stale socket
    if let Some(d) = path.parent() {
        let _ = std::fs::create_dir_all(d);
    }
    let listener = match UnixListener::bind(&path) {
        Ok(l) => l,
        Err(e) => {
            eprintln!("💥 bind {}: {e}", path.display());
            return 1;
        }
    };
    let _ = std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600));
    let started = Instant::now();
    let requests = Arc::new(AtomicU64::new(0));
    let stopping = Arc::new(std::sync::atomic::AtomicBool::new(false));
    for conn in listener.incoming() {
        if stopping.load(Ordering::SeqCst) {
            break;
        }
        let Ok(conn) = conn else { continue };
        let (reqs, stop, wake) = (requests.clone(), stopping.clone(), path.clone());
        std::thread::spawn(move || {
            let Ok(mut w) = conn.try_clone() else { return };
            for line in BufReader::new(conn).lines().map_while(Result::ok) {
                let req: Value = serde_json::from_str(&line).unwrap_or(Value::Null);
                let (resp, s) = handle(&req, started, &reqs);
                if writeln!(w, "{resp}").is_err() {
                    break;
                }
                if s {
                    stop.store(true, Ordering::SeqCst);
                    let _ = UnixStream::connect(&wake); // wake the accept loop
                    break;
                }
            }
        });
    }
    let _ = std::fs::remove_file(&path);
    0
}

pub fn cli(args: &[String]) -> i32 {
    match args.first().map(String::as_str).unwrap_or("status") {
        "run" => run(),
        "start" => {
            if let Some(s) = call(&json!({"method": "ping"})) {
                println!("🛰️  already running: pid {} ({})", s["pid"], socket_path().display());
                return 0;
            }
            let exe = std::env::current_exe().unwrap_or_else(|_| "agj-rs".into());
            let spawned = std::process::Command::new(exe)
                .args(["daemon", "run"])
                .stdin(std::process::Stdio::null())
                .stdout(std::process::Stdio::null())
                .stderr(std::process::Stdio::null())
                .spawn();
            if let Err(e) = spawned {
                eprintln!("💥 cannot start daemon: {e}");
                return 1;
            }
            for _ in 0..50 {
                if let Some(s) = call(&json!({"method": "ping"})) {
                    println!("🛰️  started: pid {} on {} (0600)", s["pid"], socket_path().display());
                    return 0;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
            eprintln!("💥 daemon did not come up");
            1
        }
        "stop" => match call(&json!({"method": "stop"})) {
            Some(_) => {
                println!("🛑 daemon stopped");
                0
            }
            None => {
                println!("💤 no daemon running");
                0
            }
        },
        "status" => match call(&json!({"method": "ping"})) {
            Some(s) if args.iter().any(|a| a == "--json") => {
                println!("{s}");
                0
            }
            Some(s) => {
                println!("🛰️  running: pid {} v{} up {}s, {} requests, {}", s["pid"], s["version"].as_str().unwrap_or(""), s["uptime_s"], s["requests"], socket_path().display());
                0
            }
            None => {
                println!("💤 no daemon running ({})", socket_path().display());
                3
            }
        },
        other => {
            eprintln!("🤷 unknown daemon command {other:?} (start|stop|status|run)");
            2
        }
    }
}
