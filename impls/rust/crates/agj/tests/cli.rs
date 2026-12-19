//! 🧵🎟️ `agj-rs threads` / `agj-rs grants` against an isolated AGJ_HOME.

use serde_json::Value;
use std::process::Command;

fn run(home: &std::path::Path, cwd: &std::path::Path, args: &[&str]) -> Value {
    let out = Command::new(env!("CARGO_BIN_EXE_agj-rs")).args(args).arg("--json").env("AGJ_HOME", home).current_dir(cwd).output().unwrap();
    serde_json::from_slice(&out.stdout).unwrap_or_else(|_| panic!("{}", String::from_utf8_lossy(&out.stdout)))
}

#[test]
fn threads_and_grants_persist_across_processes() {
    let root = std::env::temp_dir().join(format!("agj-cli-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&root);
    let (home, proj) = (root.join("home"), root.join("proj"));
    std::fs::create_dir_all(&proj).unwrap();
    let out = run(&home, &proj, &["threads", "new", "-n", "2", "--title", "uno"]);
    assert_eq!(out["threads"].as_array().unwrap().len(), 2);
    let id = out["threads"][0]["id"].as_str().unwrap().to_string();
    let short = &id[id.len() - 8..];
    let out = run(&home, &proj, &["threads", "archive", short]);
    assert_eq!(out["threads"][0]["state"], "archived", "short suffix resolves: {out}");
    assert_eq!(run(&home, &proj, &["threads", "ls"])["threads"].as_array().unwrap().len(), 1);
    assert_eq!(run(&home, &proj, &["threads", "restore", "NOPE"])["ok"], false);
    let st = Command::new(env!("CARGO_BIN_EXE_agj-rs")).args(["grants", "add", "command(uv add)"]).env("AGJ_HOME", &home).current_dir(&proj).status().unwrap();
    assert!(st.success());
    let l = run(&home, &proj, &["grants", "ls"]);
    assert_eq!(l["project"]["allow"][0], "command(uv add)");
}
