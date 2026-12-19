//! ⌨️ REPL: prompt first (⚡ dealbreaker < 1 s, we aim for < 50 ms), the Python worker boots in the background.

use crate::approval::{Asker, Keeper};
use crate::{instructions, worker::{State, Worker}, VERSION};
use std::io::{BufRead, IsTerminal, Write};
use std::time::Instant;

pub const PROMPT: &str = "🦀 agj-rs ❯ "; // evals look for "❯" on a PTY to measure time-to-first-prompt
const HELP: &str = "Slash commands:
  /gate <cmd> [p=0.42]  dry-run the Jev gate (light, rule, decision, latency)
  /status               backend status and startup timings
  /grants               \"Always allow\" / ask / deny grants in force (agy syntax, ~/.agj/config)
  /threads              threads of this project (state.db)
  /new [n]              open n new threads in this project
  /help                 this help
  /quit                 bye (also Ctrl-D)
Anything else is sent to the agent (google-antigravity in the uv Python worker, or the mock backend).";

pub fn run(t0: Instant, mock: bool) -> i32 {
    let cwd = std::env::current_dir().unwrap_or_else(|_| ".".into());
    let ins = instructions::load(&cwd);
    let ready_ms = t0.elapsed().as_secs_f64() * 1000.0;
    let mut out = std::io::stdout().lock();
    let _ = writeln!(out, "🦀🚦 Aggejjo agj-rs v{VERSION}  ⚡ ready in {ready_ms:.1} ms  (/help, /quit)");
    if !ins.files.is_empty() {
        let _ = writeln!(out, "   📜 standing instructions: {}", ins.files.join(", "));
    }
    let _ = write!(out, "{PROMPT}");
    let _ = out.flush();
    drop(out);

    // 🐍 heavy stuff only after the prompt is on screen
    let mut worker: Option<Result<Worker, String>> = (!mock).then(|| Worker::spawn_with(&cwd, &ins.text, true));
    // 🙋 every tool call the model proposes is judged here: gate + approval modal (🟠 1 step, 🔴 type the target)
    let asker = if std::io::stdin().is_terminal() { Asker::Tty } else { Asker::DenyAll };
    let mut keeper = Keeper::new(&cwd, asker);
    let grants = crate::grants::Grants::new(&cwd, None);
    grants.apply(&mut keeper.gate);
    keeper.persist = Some(grants);

    let stdin = std::io::stdin();
    let mut line = String::new();
    let mut first = true;
    loop {
        if !first {
            print!("{PROMPT}");
            let _ = std::io::stdout().flush();
        }
        first = false;
        line.clear();
        match stdin.lock().read_line(&mut line) {
            Ok(0) | Err(_) => break,
            _ => {}
        }
        let line = line.trim();
        match line {
            "" => continue,
            "/quit" | "/exit" | "/q" => break,
            "/help" => println!("{HELP}"),
            "/status" => {
                println!("   ⚡ prompt ready in {ready_ms:.1} ms (budget 1000 ms)");
                println!("   {}", status(&mut worker));
                let files = if ins.files.is_empty() { "(no AGENTS.md / GEMINI.md here)".to_string() } else { ins.files.join(", ") };
                println!("   📜 instructions: {files}");
            }
            "/grants" => {
                let g = &keeper.gate;
                if g.grants.is_empty() && g.asks.is_empty() && g.hook_denies.is_empty() {
                    println!("(no grants yet)");
                }
                for (k, list) in [("allow", &g.grants), ("ask", &g.asks), ("deny", &g.hook_denies)] {
                    for x in list.iter() {
                        println!("   {k:<5} {x}");
                    }
                }
            }
            "/threads" => {
                crate::cli::threads(&["ls".into()]);
            }
            l if l == "/new" || l.starts_with("/new ") => {
                let n = l[4..].trim();
                let mut a = vec!["new".to_string()];
                if !n.is_empty() {
                    a.extend(["-n".to_string(), n.to_string()]);
                }
                let _ = crate::cli::threads(&a);
            }
            l if l.starts_with("/gate ") => {
                let (cmd, p) = match l[6..].rsplit_once(" p=") {
                    Some((c, p)) => (c, p.parse::<f64>().ok()),
                    None => (&l[6..], None),
                };
                let d = keeper.gate.evaluate("run_command", cmd, p, false);
                println!("   {d}  -> {}  ({} ms)", d.decision().as_str(), d.latency_ms);
            }
            l if l.starts_with('/') => println!("🤷 unknown command {}, try /help", l.split_whitespace().next().unwrap_or(l)),
            text => ask(&mut worker, text, &mut keeper),
        }
    }
    if let Some(ctx) = &keeper.threads {
        // lifecycle idle ⇄ active: no live worker after we leave
        if let Ok(st) = agj_store::Store::open(agj_store::resolve_home(None)) {
            let _ = st.set_state(&ctx.current, agj_store::ThreadState::Idle);
        }
    }
    println!("👋 ciao!");
    0
}

fn status(worker: &mut Option<Result<Worker, String>>) -> String {
    match worker {
        None => "🧸 mock backend (offline echo)".into(),
        Some(Err(e)) => format!("🔌 worker unavailable ({e}) -> using mock"),
        Some(Ok(w)) => match w.poll() {
            State::Booting => "⏳ booting the google-antigravity worker in background…".into(),
            State::Ready { boot_ms } => format!("🟢 google-antigravity worker ready ({boot_ms} ms, in background)"),
            State::Failed(e) => format!("🔌 worker failed ({e}) -> using mock"),
        },
    }
}

/// 🧵 SPEC: the REPL talks in the project's current thread (created on the first message, not on startup).
fn enter_thread(keeper: &mut Keeper, text: &str) {
    if keeper.threads.is_some() {
        return;
    }
    let project = keeper.workspace.canonicalize().unwrap_or_else(|_| keeper.workspace.clone()).display().to_string();
    let title: String = text.chars().take(48).collect();
    let current = agj_store::Store::open(agj_store::resolve_home(None))
        .and_then(|mut st| st.current_or_new(&project, &title).and_then(|t| st.set_state(&t.id, agj_store::ThreadState::Active)));
    if let Ok(t) = current {
        keeper.threads = Some(crate::approval::ThreadCtx { project, current: t.id, archive_at_end_of_turn: false });
    }
}

fn leave_thread_if_archived(keeper: &mut Keeper) {
    if keeper.threads.as_ref().is_some_and(|c| c.archive_at_end_of_turn) {
        let ctx = keeper.threads.take().unwrap();
        agj_store::handle(&serde_json::json!({"kind": "threads", "op": {"op": "archive", "id": ctx.current}}));
        println!("   📦 thread {} archived (next message opens a new one)", &ctx.current[ctx.current.len() - 8..]);
    }
}

fn ask(worker: &mut Option<Result<Worker, String>>, text: &str, keeper: &mut Keeper) {
    enter_thread(keeper, text);
    ask_inner(worker, text, keeper);
    keeper.flush_audit(None);
    leave_thread_if_archived(keeper);
}

fn ask_inner(worker: &mut Option<Result<Worker, String>>, text: &str, keeper: &mut Keeper) {
    let echo = || println!("🧸 (mock) you said: {text}");
    match worker {
        Some(Ok(w)) => {
            let r = w.chat(text, crate::adapter::live_timeout(), |t| {
                print!("{t}");
                let _ = std::io::stdout().flush();
            }, keeper);
            match r {
                Ok(_) => println!(),
                Err(e) => {
                    println!("💥 {e}");
                    if matches!(w.state, State::Failed(_)) {
                        echo();
                    }
                }
            }
        }
        _ => echo(),
    }
}
