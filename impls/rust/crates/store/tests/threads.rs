//! Contract tests mirroring evals/threads/TH-01..05 through `agj_store::handle`
//! (each call re-opens `$AGJ_HOME/state.db`, like one adapter process per op).

use agj_store::handle;
use serde_json::{json, Value};

struct Home(tempfile::TempDir);

impl Home {
    fn new() -> Self {
        Home(tempfile::tempdir().unwrap())
    }
    fn call(&self, op: Value) -> Value {
        handle(&json!({"kind": "threads", "case_id": "T", "mode": "mock",
                       "agj_home": self.0.path().to_str().unwrap(), "op": op}))
    }
    fn ok(&self, op: Value) -> Value {
        let r = self.call(op.clone());
        assert_eq!(r["ok"], true, "op {op} -> {r}");
        assert!(r["error"].is_null());
        r
    }
}

fn ids(r: &Value) -> Vec<String> {
    r["threads"].as_array().unwrap().iter().map(|t| t["id"].as_str().unwrap().to_string()).collect()
}

const WS: &str = "/tmp/ws-a";

#[test]
fn th01_new_three_and_list() {
    let h = Home::new();
    let r = h.ok(json!({"op": "new", "project": WS, "count": 3}));
    let new = ids(&r);
    assert_eq!(new.len(), 3);
    for t in r["threads"].as_array().unwrap() {
        let id = t["id"].as_str().unwrap();
        assert_eq!(id.len(), 26);
        assert!(id.chars().all(|c| "0123456789ABCDEFGHJKMNPQRSTVWXYZ".contains(c)));
        assert_eq!(t["state"], "idle");
        assert_eq!(t["pinned"], false);
        assert!(t["parent_id"].is_null());
        assert_eq!(t["project"], WS);
    }
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS}))), new);
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS, "state": "idle"}))), new);
    assert!(ids(&h.ok(json!({"op": "list", "project": WS, "state": "active"}))).is_empty());
}

#[test]
fn th02_archive_restore() {
    let h = Home::new();
    let r = h.ok(json!({"op": "new", "project": WS, "count": 2, "titles": ["tenere", "archiviare"]}));
    let (keep, gone) = (ids(&r)[0].clone(), ids(&r)[1].clone());
    let a = h.ok(json!({"op": "archive", "id": gone}));
    assert_eq!(a["threads"][0]["state"], "archived");
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS}))), vec![keep.clone()]);
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS, "state": "archived"}))), vec![gone.clone()]);
    let r = h.ok(json!({"op": "restore", "id": gone}));
    assert_eq!(r["threads"][0]["state"], "idle");
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS}))), vec![keep, gone]);
}

#[test]
fn th03_parent_multi_spawn() {
    let h = Home::new();
    let p = ids(&h.ok(json!({"op": "new", "project": WS, "count": 1, "titles": ["capo"]})))[0].clone();
    let r = h.ok(json!({"op": "new", "project": WS, "count": 2, "titles": ["figlio-1", "figlio-2"], "parent_id": p}));
    for t in r["threads"].as_array().unwrap() {
        assert_eq!(t["parent_id"], p.as_str());
        assert_eq!(t["state"], "idle");
    }
    let k = ids(&r);
    let s = h.ok(json!({"op": "show", "id": k[1]}));
    assert_eq!(s["threads"][0]["title"], "figlio-2");
    assert_eq!(s["threads"][0]["parent_id"], p.as_str());
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS}))), vec![p, k[0].clone(), k[1].clone()]);
    // unknown parent is an error
    assert_eq!(h.call(json!({"op": "new", "project": WS, "count": 1, "parent_id": "01HZZZZZZZZZZZZZZZZZZZZZZZ"}))["ok"], false);
}

#[test]
fn th04_message_pin_rename() {
    let h = Home::new();
    let r = h.ok(json!({"op": "new", "project": WS, "count": 2, "titles": ["mittente", "destinatario"]}));
    let (src, dst) = (ids(&r)[0].clone(), ids(&r)[1].clone());
    let text = "ciao dal thread mittente 🍨";
    let m = h.ok(json!({"op": "message", "from": src, "to": dst, "text": text}));
    assert_eq!(m["message"], json!({"from": src, "to": dst, "text": text}));
    let s = h.ok(json!({"op": "show", "id": dst}));
    assert_eq!(s["threads"][0]["messages"][0]["from"], src.as_str());
    assert_eq!(s["threads"][0]["messages"][0]["text"], text);
    assert_eq!(h.ok(json!({"op": "pin", "id": dst}))["threads"][0]["pinned"], true);
    assert_eq!(h.ok(json!({"op": "rename", "id": dst, "title": "gelato talk"}))["threads"][0]["title"], "gelato talk");
    let s = h.ok(json!({"op": "show", "id": dst}));
    assert_eq!(s["threads"][0]["pinned"], true);
    assert_eq!(s["threads"][0]["title"], "gelato talk");
    let s = h.ok(json!({"op": "show", "id": src}));
    assert_eq!(s["threads"][0]["pinned"], false);
    assert_eq!(s["threads"][0]["title"], "mittente");
    assert_eq!(s["threads"][0]["messages"], json!([]));
}

#[test]
fn th05_errors_and_isolation() {
    let h = Home::new();
    let here = ids(&h.ok(json!({"op": "new", "project": WS, "count": 1, "titles": ["qui"]})))[0].clone();
    let there = h.ok(json!({"op": "new", "project": "/tmp/ws-b", "count": 1, "titles": ["altrove"]}));
    assert_eq!(there["threads"][0]["project"], "/tmp/ws-b");
    assert_eq!(ids(&h.ok(json!({"op": "list", "project": WS}))), vec![here.clone()]);
    let ghost = "01HZZZZZZZZZZZZZZZZZZZZZZZ";
    for op in [
        json!({"op": "archive", "id": ghost}),
        json!({"op": "restore", "id": here}),
        json!({"op": "message", "from": here, "to": ghost, "text": "c'è nessuno?"}),
        json!({"op": "show", "id": ghost}),
        json!({"op": "pin", "id": ghost}),
        json!({"op": "rename", "id": ghost, "title": "x"}),
        json!({"op": "bogus"}),
    ] {
        let r = h.call(op.clone());
        assert_eq!(r["ok"], false, "{op} -> {r}");
        assert!(r["error"].is_string());
        assert_eq!(r["threads"], json!([]));
    }
    assert_eq!(h.ok(json!({"op": "show", "id": here}))["threads"][0]["state"], "idle");
    // no project filter -> both projects
    assert_eq!(ids(&h.ok(json!({"op": "list"}))).len(), 2);
}

#[test]
fn db_lives_in_agj_home() {
    let h = Home::new();
    h.ok(json!({"op": "new", "project": WS, "count": 1}));
    assert!(h.0.path().join("state.db").exists());
}
