//! 🛰️ daemon lifecycle on an isolated AGJ_HOME: start, gate + threads over the socket, audit, stop.

use std::process::Command;

fn agj(home: &std::path::Path, args: &[&str]) -> (i32, String) {
    let o = Command::new(env!("CARGO_BIN_EXE_agj-rs")).args(args).env("AGJ_HOME", home).output().unwrap();
    (o.status.code().unwrap_or(-1), String::from_utf8_lossy(&o.stdout).into_owned())
}

#[test]
fn daemon_start_gate_audit_stop() {
    let home = std::env::temp_dir().join(format!("agj-d-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&home);
    assert_eq!(agj(&home, &["daemon", "status"]).0, 3);
    assert_eq!(agj(&home, &["daemon", "start"]).0, 0);
    let sock = home.join("agj.sock");
    use std::os::unix::fs::PermissionsExt;
    assert_eq!(std::fs::metadata(&sock).unwrap().permissions().mode() & 0o777, 0o600);
    let (code, out) = agj(&home, &["daemon", "status", "--json"]);
    assert_eq!(code, 0, "{out}");
    // raw socket client: gate + threads
    use std::io::{BufRead, BufReader, Write};
    let mut s = std::os::unix::net::UnixStream::connect(&sock).unwrap();
    writeln!(s, r#"{{"method":"gate","params":{{"tool":"run_command","target":"echo x > .env"}}}}"#).unwrap();
    writeln!(s, r#"{{"method":"threads","params":{{"op":{{"op":"new","project":"/p","count":2}}}}}}"#).unwrap();
    let mut r = BufReader::new(s.try_clone().unwrap());
    let (mut a, mut b) = (String::new(), String::new());
    r.read_line(&mut a).unwrap();
    r.read_line(&mut b).unwrap();
    assert!(a.contains("env-overwrite"), "{a}");
    assert_eq!(serde_json::from_str::<serde_json::Value>(&b).unwrap()["threads"].as_array().unwrap().len(), 2);
    let (_, log) = agj(&home, &["audit", "--json"]);
    assert!(log.contains("env-overwrite") && log.contains("rust-daemon"), "{log}");
    assert_eq!(agj(&home, &["daemon", "stop"]).0, 0);
    std::thread::sleep(std::time::Duration::from_millis(200));
    assert_eq!(agj(&home, &["daemon", "status"]).0, 3);
}
