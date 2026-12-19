//! ⚡ DEALBREAKER: the prompt ("❯") must be on screen well under 1000 ms (we aim < 50 ms).

use std::io::{Read, Write};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

fn time_to_prompt(args: &[&str]) -> (Duration, String) {
    let t0 = Instant::now();
    let mut child = Command::new(env!("CARGO_BIN_EXE_agj-rs"))
        .args(args)
        .env("AGJ_WORKER_DIR", "/nonexistent") // the worker must never be on the prompt path anyway
        .env("AGJ_HOME", std::env::temp_dir().join("agj-startup-test-home"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    let mut out = child.stdout.take().unwrap();
    let mut screen = Vec::new();
    let mut buf = [0u8; 256];
    while !String::from_utf8_lossy(&screen).contains('❯') {
        let n = out.read(&mut buf).unwrap();
        assert!(n > 0, "EOF before prompt: {}", String::from_utf8_lossy(&screen));
        screen.extend_from_slice(&buf[..n]);
    }
    let ttfp = t0.elapsed();
    child.stdin.take().unwrap().write_all(b"/quit\n").unwrap();
    out.read_to_end(&mut screen).unwrap();
    assert!(child.wait().unwrap().success());
    (ttfp, String::from_utf8_lossy(&screen).into_owned())
}

#[test]
fn prompt_appears_fast_every_run() {
    for _ in 0..5 {
        let (ttfp, _) = time_to_prompt(&[]);
        assert!(ttfp < Duration::from_millis(300), "TTFP {ttfp:?} (debug build, budget 1000 ms)");
    }
}

#[test]
fn mock_repl_echoes_and_says_ciao() {
    let mut child = Command::new(env!("CARGO_BIN_EXE_agj-rs"))
        .arg("--mock")
        .env("AGJ_HOME", std::env::temp_dir().join(format!("agj-mock-home-{}", std::process::id())))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(b"/gate rm -rf / p=0.9\nciao\n").unwrap();
    let out = String::from_utf8(child.wait_with_output().unwrap().stdout).unwrap();
    assert!(out.contains("rm-rf-root") && out.contains("-> deny"), "{out}");
    assert!(out.contains("(mock) you said: ciao"), "{out}");
    assert!(out.contains("👋 ciao!"), "{out}");
}

#[test]
fn gate_subcommand_json_and_exit_codes() {
    let out = Command::new(env!("CARGO_BIN_EXE_agj-rs")).args(["gate", "echo x > .env", "--json"]).output().unwrap();
    assert_eq!(out.status.code(), Some(5));
    let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    assert_eq!(v["rule"], "env-overwrite");
    let out = Command::new(env!("CARGO_BIN_EXE_agj-rs")).args(["gate", "ls", "-al"]).output().unwrap();
    assert_eq!(out.status.code(), Some(0));
}
