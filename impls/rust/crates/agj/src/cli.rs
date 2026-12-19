//! 🧵🎟️ `agj-rs threads …` and `agj-rs grants …` (SPEC CLI), thin layers over agj-store / grants.

use serde_json::{json, Value};

fn flag(args: &[String], name: &str) -> bool {
    args.iter().any(|a| a == name)
}

fn opt<'a>(args: &'a [String], name: &str) -> Option<&'a str> {
    args.iter().position(|a| a == name).and_then(|i| args.get(i + 1)).map(String::as_str)
}

fn opts<'a>(args: &'a [String], name: &str) -> Vec<&'a str> {
    args.windows(2).filter(|w| w[0] == name).map(|w| w[1].as_str()).collect()
}

/// Positional args (skipping flags and their values).
fn positional(args: &[String]) -> Vec<&str> {
    const WITH_VALUE: &[&str] = &["-n", "--title", "--parent", "--prompt", "--state", "--kind", "--project"];
    let mut out = vec![];
    let mut skip = false;
    for a in args {
        if skip {
            skip = false;
        } else if WITH_VALUE.contains(&a.as_str()) {
            skip = true;
        } else if !a.starts_with("--") {
            out.push(a.as_str());
        }
    }
    out
}

fn cwd() -> String {
    let d = std::env::current_dir().unwrap_or_else(|_| ".".into());
    d.canonicalize().unwrap_or(d).display().to_string()
}

pub fn threads(args: &[String]) -> i32 {
    let pos = positional(args);
    let sub = pos.first().copied().unwrap_or("ls");
    let arg = |i: usize| pos.get(i).copied().unwrap_or("");
    let op = match sub {
        "ls" | "list" => {
            let mut o = json!({"op": "list"});
            if !flag(args, "--all") {
                o["project"] = json!(opt(args, "--project").map(String::from).unwrap_or_else(cwd));
            }
            if let Some(s) = opt(args, "--state") {
                o["state"] = json!(s);
            }
            o
        }
        "new" => json!({"op": "new", "project": opt(args, "--project").map(String::from).unwrap_or_else(cwd),
                        "count": opt(args, "-n").and_then(|n| n.parse::<u64>().ok()).unwrap_or(1),
                        "titles": opts(args, "--title"), "parent_id": opt(args, "--parent"), "initial_prompt": opt(args, "--prompt")}),
        "show" | "archive" | "restore" | "pin" | "unpin" => json!({"op": sub, "id": resolve(arg(1))}),
        "rename" => json!({"op": "rename", "id": resolve(arg(1)), "title": pos[2.min(pos.len())..].join(" ")}),
        "msg" | "message" => json!({"op": "message", "from": resolve(arg(1)), "to": resolve(arg(2)), "text": pos[3.min(pos.len())..].join(" ")}),
        other => {
            eprintln!("🤷 unknown threads command {other:?} (ls|new|show|archive|restore|pin|unpin|rename|msg)");
            return 2;
        }
    };
    let out = agj_store::handle(&json!({"kind": "threads", "op": op}));
    if flag(args, "--json") {
        println!("{out}");
    } else if out["ok"] != json!(true) {
        println!("💥 {}", out["error"].as_str().unwrap_or("error"));
    } else {
        let list = out["threads"].as_array().cloned().unwrap_or_default();
        if list.is_empty() && out.get("message").is_none() {
            println!("   (no threads)");
        }
        for t in &list {
            print_thread(t, sub == "show");
        }
        if let Some(m) = out.get("message") {
            println!("   ✉️  {} -> {}: {}", short(&m["from"]), short(&m["to"]), m["text"].as_str().unwrap_or(""));
        }
    }
    if out["ok"] == json!(true) { 0 } else { 1 }
}

/// Short form shown to humans: the LAST 8 chars (the ULID's random part; the first 8 are the
/// millisecond timestamp, identical for threads opened together).
fn short(v: &Value) -> String {
    let s = v.as_str().unwrap_or("");
    s[s.len().saturating_sub(8)..].to_string()
}

/// Full id from a unique prefix or suffix (like agj-py); unknown/ambiguous refs pass through unchanged.
fn resolve(r: &str) -> String {
    if r.len() == 26 || r.is_empty() {
        return r.to_string();
    }
    let Ok(st) = agj_store::Store::open(agj_store::resolve_home(None)) else { return r.to_string() };
    let up = r.to_uppercase();
    let mut hits: Vec<String> = vec![];
    for state in [None, Some(agj_store::ThreadState::Archived)] {
        for t in st.list(state, None).unwrap_or_default() {
            if (t.id.starts_with(&up) || t.id.ends_with(&up)) && !hits.contains(&t.id) {
                hits.push(t.id);
            }
        }
    }
    if hits.len() == 1 { hits.remove(0) } else { r.to_string() }
}

fn print_thread(t: &Value, full: bool) {
    let state = match t["state"].as_str() {
        Some("active") => "🟢",
        Some("archived") => "📦",
        _ => "💤",
    };
    let pin = if t["pinned"] == json!(true) { "📌" } else { "  " };
    let parent = t["parent_id"].as_str().map(|p| format!("  ↖ {}", short(&json!(p)))).unwrap_or_default();
    println!("   {state}{pin} {}  {}{parent}", short(&t["id"]), t["title"].as_str().unwrap_or(""));
    if full {
        println!("      id={}  project={}", t["id"].as_str().unwrap_or(""), t["project"].as_str().unwrap_or(""));
        for m in t["messages"].as_array().into_iter().flatten() {
            println!("      ✉️  {}: {}", short(&m["from"]), m["text"].as_str().unwrap_or(""));
        }
    }
}

/// `agj-rs audit [--limit 20] [--json]`: the last gate decisions (SPEC step 9).
pub fn audit(args: &[String]) -> i32 {
    let limit = opt(args, "--limit").and_then(|n| n.parse().ok()).unwrap_or(20);
    let rows = agj_store::Store::open(agj_store::resolve_home(None)).and_then(|st| st.audit_log(limit));
    match rows {
        Ok(rows) if flag(args, "--json") => println!("{}", json!(rows)),
        Ok(rows) => {
            for r in rows.iter().rev() {
                let emoji = match r["light"].as_str() {
                    Some("white") => "⚪",
                    Some("green") => "🟢",
                    Some("yellow") => "🟡",
                    Some("orange") => "🟠",
                    Some("red") => "🔴",
                    _ => "⛔",
                };
                let ran = if r["executed"] == json!(true) { "ran" } else { "—" };
                println!("   {emoji} {:<12} {:<40} {:<26} {ran}", r["tool"].as_str().unwrap_or(""), r["target"].as_str().unwrap_or(""), r["rule"].as_str().unwrap_or(""));
            }
        }
        Err(e) => {
            eprintln!("💥 {e}");
            return 1;
        }
    }
    0
}

pub fn grants(args: &[String]) -> i32 {
    let pos = positional(args);
    let g = crate::grants::Grants::new(std::path::Path::new(&cwd()), None);
    let kind = opt(args, "--kind").unwrap_or("allow");
    let global = flag(args, "--global");
    match pos.first().copied().unwrap_or("ls") {
        "ls" | "list" => {
            let l = g.ls();
            if flag(args, "--json") {
                println!("{l}");
            } else {
                for scope in ["project", "global", "repo"] {
                    for k in crate::grants::KINDS {
                        for x in l[scope][k].as_array().into_iter().flatten() {
                            println!("   {scope:<7} {k:<5} {}", x.as_str().unwrap_or(""));
                        }
                    }
                }
                println!("   📁 {}  {}", l["config"].as_str().unwrap_or(""), l["project_file"].as_str().unwrap_or(""));
            }
            0
        }
        sub @ ("add" | "rm") => {
            let Some(grant) = pos.get(1) else {
                eprintln!("usage: agj-rs grants {sub} 'command(uv add)' [--global] [--kind allow|ask|deny]");
                return 2;
            };
            match g.edit(grant, global, kind, sub == "add") {
                Ok(changed) => {
                    let verb = if sub == "add" { "added" } else { "removed" };
                    println!("   🎟️  {} {kind} {grant} ({})", if changed { verb } else { "unchanged" }, if global { "global" } else { "project" });
                    0
                }
                Err(e) => {
                    eprintln!("💥 {e}");
                    2
                }
            }
        }
        other => {
            eprintln!("🤷 unknown grants command {other:?} (ls|add|rm)");
            2
        }
    }
}
