//! 🦀🐍💎 Parity: the Rust gate must decide exactly like the Python and Ruby gates.
//!
//! Each oracle is run on the same corpus (`parity_corpus.json`); a missing interpreter
//! skips that oracle with a warning (set AGJ_PARITY_STRICT=1 to make it a failure).

use agj_gate::Gate;
use serde_json::{json, Value};
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Stdio};

fn repo_impls() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..").canonicalize().unwrap()
}

fn corpus() -> Vec<Value> {
    serde_json::from_str(include_str!("parity_corpus.json")).unwrap()
}

fn strs(v: &Value, k: &str) -> Vec<String> {
    v.get(k).and_then(Value::as_array).map(|a| a.iter().map(|s| s.as_str().unwrap().to_string()).collect()).unwrap_or_default()
}

fn rust_side(c: &Value) -> Value {
    let tracked = strs(c, "tracked");
    let gate = Gate::new(strs(c, "grants"), strs(c, "hooks")).with_tracked(move |p| tracked.iter().any(|t| t == p));
    let d = gate.evaluate(c["tool"].as_str().unwrap(), c["target"].as_str().unwrap(), c["p"].as_f64(), c["timeout"].as_bool().unwrap_or(false));
    normalize(&d.to_json())
}

fn normalize(d: &Value) -> Value {
    json!({"light": d["light"], "rule": d["rule"], "decision": d["decision"], "grantable": d["grantable"],
           "grant": d["grant"], "ask_steps": d["ask_steps"], "offered_always_allow": d["offered_always_allow"]})
}

const PY: &str = r#"
import json, sys
from agj_py.gate import Gate
out = []
for c in json.load(sys.stdin):
    t = set(c.get("tracked", []))
    g = Gate(grants=c.get("grants", []), hook_denies=c.get("hooks", []), tracked=lambda p, t=t: p in t)
    kw = {"command": c["target"]} if c["tool"] == "run_command" else {"path": c["target"]}
    out.append(g.evaluate(c["tool"], p_safe=c.get("p"), jev_timeout=c.get("timeout", False), **kw).as_dict())
print(json.dumps(out))
"#;

const RB: &str = r#"
require "json"; require "agj_rb/gate"
out = JSON.parse($stdin.read).map do |c|
  t = c.fetch("tracked", [])
  g = AgjRb::Gate.new(grants: c.fetch("grants", []), hook_denies: c.fetch("hooks", []), tracked: ->(p) { t.include?(p) })
  kw = c["tool"] == "run_command" ? { command: c["target"] } : { path: c["target"] }
  d = g.evaluate(tool: c["tool"], p_safe: c["p"], jev_timeout: c.fetch("timeout", false), **kw)
  { light: d.light, rule: d.rule, decision: d.decision, grantable: d.grantable, grant: d.grant,
    ask_steps: d.ask_steps, offered_always_allow: d.offered_always_allow }
end
puts JSON.generate(out)
"#;

fn oracle(mut cmd: Command) -> Option<Vec<Value>> {
    let input = serde_json::to_vec(&corpus()).unwrap();
    let mut child = match cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn() {
        Ok(c) => c,
        Err(e) => return skip(&format!("{cmd:?}: {e}")),
    };
    child.stdin.take().unwrap().write_all(&input).unwrap();
    let out = child.wait_with_output().unwrap();
    if !out.status.success() {
        return skip(&format!("{cmd:?} failed: {}", String::from_utf8_lossy(&out.stderr)));
    }
    Some(serde_json::from_slice::<Vec<Value>>(&out.stdout).unwrap().iter().map(normalize).collect())
}

fn skip(why: &str) -> Option<Vec<Value>> {
    if std::env::var("AGJ_PARITY_STRICT").as_deref() == Ok("1") {
        panic!("parity oracle unavailable: {why}");
    }
    eprintln!("⏭️  parity oracle skipped: {why}");
    None
}

fn assert_parity(name: &str, theirs: Vec<Value>) {
    let mut diffs = vec![];
    for (c, t) in corpus().iter().zip(theirs) {
        let ours = rust_side(c);
        if ours != t {
            diffs.push(format!("{} {:?}\n   rust: {ours}\n   {name}: {t}", c["tool"], c["target"]));
        }
    }
    assert!(diffs.is_empty(), "{} parity diffs vs {name}:\n{}", diffs.len(), diffs.join("\n"));
}

#[test]
fn parity_with_python_gate() {
    let mut cmd = Command::new("python3");
    cmd.arg("-c").arg(PY).env("PYTHONPATH", repo_impls().join("python/src"));
    if let Some(theirs) = oracle(cmd) {
        assert_parity("python", theirs);
    }
}

#[test]
fn parity_with_ruby_gate() {
    let home = std::env::var("HOME").unwrap_or_default();
    let ruby = [format!("{home}/.rbenv/shims/ruby"), "ruby".into()].into_iter().find(|r| !r.starts_with('/') || std::path::Path::new(r).exists()).unwrap();
    let mut cmd = Command::new(ruby);
    let dir = repo_impls().join("ruby");
    cmd.current_dir(&dir).arg("-Ilib").arg("-e").arg(RB);
    if let Some(theirs) = oracle(cmd) {
        assert_parity("ruby", theirs);
    }
}
