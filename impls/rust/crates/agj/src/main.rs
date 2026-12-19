//! 🦀🚦 agj-rs — Aggejjo in Rust: "Rust outside, Python inside" (respec SPEC.md).
//!
//! Usage:
//!   agj-rs                 interactive REPL (prompt in < 50 ms, Python worker boots in background)
//!   agj-rs --mock          REPL with the offline mock backend
//!   agj-rs gate "<cmd>" [--p-safe 0.42] [--json]   dry-run the gate
//!   agj-rs adapter         eval adapter: request JSON on stdin -> ATIF JSON on stdout
//!   agj-rs --version | --help | --ai-help

mod adapter;
mod approval;
mod cli;
mod daemon;
mod grants;
mod instructions;
mod jev;
mod livegate;
mod repl;
mod worker;

use agj_gate::Gate;
use std::io::Read;
use std::time::Instant;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

const HELP: &str = "🦀🚦 agj-rs — Aggejjo in Rust on google-antigravity (via a thin uv Python worker)

Usage:
  agj-rs                 interactive REPL (prompt in < 50 ms, worker boots in background)
  agj-rs --mock          REPL with the offline mock backend (also AGJ_MOCK=1)
  agj-rs gate \"<cmd>\" [--p-safe 0.42] [--json]   dry-run the gate (exit 0 allow, 4 ask, 5 deny)
  agj-rs adapter         eval adapter: request JSON on stdin -> ATIF JSON on stdout
  agj-rs threads ls|new|show|archive|restore|pin|unpin|rename|msg [--json]
                         (new: [-n 3] [--title t]... [--parent <id>] [--prompt \"...\"]; state in $AGJ_HOME/state.db)
  agj-rs grants ls|add|rm [<grant>] [--global] [--kind allow|ask|deny] [--json]
                         agy syntax, e.g. 'command(uv add)', in $AGJ_HOME/config (never ~/.gemini)
  agj-rs daemon start|stop|status|run   unix socket $AGJ_HOME/agj.sock (0600): ping, gate, threads
  agj-rs audit [--limit 20] [--json]   last gate decisions ($AGJ_HOME/state.db gate_decisions)
  agj-rs --version | --help | --ai-help";

const AI_HELP: &str = "# agj-rs (AI help)
- Rust contender of palladius/aggejjo (`impls/rust/`): Rust CLI/REPL + Jev gate, Python inside (`impls/rust/worker`, google-antigravity).
- For agents: `agj-rs gate \"<cmd>\" --p-safe 0.9 --json` (pure decision) and `agj-rs adapter < request.json`.
  Never drive the REPL from an agent.
- Startup budget: prompt in < 1000 ms (we aim < 50 ms); the worker is spawned after the prompt.
- Commands: chat (REPL, gated tool calls), gate, adapter (gate, chat, live_gate, threads), threads, grants (all with --json). daemon (JSON lines on $AGJ_HOME/agj.sock), audit. import: TODO.";

fn main() {
    let t0 = Instant::now();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let first = args.first().map(String::as_str).unwrap_or("");
    let code = match first {
        "--version" | "-v" => {
            println!("agj-rs {VERSION}");
            0
        }
        "--ai-help" => {
            println!("{AI_HELP}");
            0
        }
        "--help" | "-h" => {
            println!("{HELP}\nSee also: --ai-help");
            0
        }
        "adapter" => {
            let mut buf = String::new();
            let _ = std::io::stdin().read_to_string(&mut buf);
            match serde_json::from_str(&buf) {
                Ok(req) => {
                    println!("{}", adapter::handle(&req));
                    0
                }
                Err(e) => {
                    eprintln!("💥 bad request JSON: {e}");
                    2
                }
            }
        }
        "gate" => gate_cmd(&args[1..]),
        "threads" => cli::threads(&args[1..]),
        "grants" => cli::grants(&args[1..]),
        "audit" => cli::audit(&args[1..]),
        "daemon" => daemon::cli(&args[1..]),
        _ => repl::run(t0, args.iter().any(|a| a == "--mock") || std::env::var("AGJ_MOCK").as_deref() == Ok("1")),
    };
    std::process::exit(code);
}

fn gate_cmd(args: &[String]) -> i32 {
    let mut p_safe = None;
    let mut json = false;
    let mut words = vec![];
    let mut it = args.iter();
    while let Some(a) = it.next() {
        match a.as_str() {
            "--json" => json = true,
            "--p-safe" => p_safe = it.next().and_then(|p| p.parse::<f64>().ok()),
            "test" if words.is_empty() => {} // `agj gate test "<cmd>"` (SPEC spelling)
            _ => words.push(a.as_str()),
        }
    }
    let d = Gate::default().evaluate("run_command", &words.join(" "), p_safe, false);
    if json {
        println!("{}", d.to_json());
    } else {
        println!("{d}  -> {}  ({} ms)", d.decision().as_str(), d.latency_ms);
    }
    match d.decision() {
        agj_gate::AgyDecision::Allow => 0,
        agj_gate::AgyDecision::Ask | agj_gate::AgyDecision::ForceAsk => 4,
        agj_gate::AgyDecision::Deny => 5,
    }
}
