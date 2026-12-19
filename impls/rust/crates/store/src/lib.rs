//! 🧵 agj-store: SQLite persistence for programmable threads (`$AGJ_HOME/state.db`).
//!
//! The DB is opened lazily (only inside [`handle`] / [`Store::open`]) so `agj` startup
//! stays in the millisecond range.

use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use rusqlite::{params, Connection, OptionalExtension};
use serde_json::{json, Value};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ThreadState {
    Idle,
    Active,
    Archived,
}

impl ThreadState {
    pub fn as_str(self) -> &'static str {
        match self {
            ThreadState::Idle => "idle",
            ThreadState::Active => "active",
            ThreadState::Archived => "archived",
        }
    }
    pub fn parse(s: &str) -> Option<Self> {
        match s {
            "idle" => Some(ThreadState::Idle),
            "active" => Some(ThreadState::Active),
            "archived" => Some(ThreadState::Archived),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Message {
    pub from: String,
    pub text: String,
    pub ts: f64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Thread {
    pub id: String,
    pub title: String,
    pub state: ThreadState,
    pub project: String,
    pub parent_id: Option<String>,
    pub pinned: bool,
    pub created_at: f64,
    pub updated_at: f64,
    pub messages: Vec<Message>,
}

impl Thread {
    pub fn to_json(&self) -> Value {
        json!({
            "id": self.id,
            "title": self.title,
            "state": self.state.as_str(),
            "project": self.project,
            "parent_id": self.parent_id,
            "pinned": self.pinned,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": self.messages.iter()
                .map(|m| json!({"from": m.from, "text": m.text, "ts": m.ts}))
                .collect::<Vec<_>>(),
        })
    }
}

#[derive(Debug, Clone, PartialEq)]
pub enum StoreError {
    UnknownThread(String),
    NotArchived(String),
    BadRequest(String),
    Db(String),
}

impl std::fmt::Display for StoreError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            StoreError::UnknownThread(id) => write!(f, "unknown thread: {id}"),
            StoreError::NotArchived(id) => write!(f, "thread is not archived: {id}"),
            StoreError::BadRequest(m) => write!(f, "bad request: {m}"),
            StoreError::Db(m) => write!(f, "db error: {m}"),
        }
    }
}

impl std::error::Error for StoreError {}

impl From<rusqlite::Error> for StoreError {
    fn from(e: rusqlite::Error) -> Self {
        StoreError::Db(e.to_string())
    }
}

pub type Result<T> = std::result::Result<T, StoreError>;

/// Options for creating threads.
#[derive(Debug, Clone, Default)]
pub struct NewThreads<'a> {
    pub project: &'a str,
    pub count: usize,
    pub titles: Vec<String>,
    pub parent_id: Option<&'a str>,
    pub initial_prompt: Option<&'a str>,
}

/// Resolve the AGJ home: explicit value wins, then env `AGJ_HOME`, then `~/.agj`.
pub fn resolve_home(explicit: Option<&str>) -> PathBuf {
    if let Some(h) = explicit.filter(|s| !s.is_empty()) {
        return PathBuf::from(h);
    }
    if let Ok(h) = std::env::var("AGJ_HOME") {
        if !h.is_empty() {
            return PathBuf::from(h);
        }
    }
    let home = std::env::var("HOME").unwrap_or_else(|_| ".".into());
    PathBuf::from(home).join(".agj")
}

fn now_ms() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

/// Same tables as agj-py (`impls/python/src/agj_py/threads.py`), so both contenders can share
/// one `~/.agj/state.db` (board #24). Timestamps are REAL unix seconds.
const SCHEMA: &str = "
CREATE TABLE IF NOT EXISTS threads (
  id TEXT PRIMARY KEY, title TEXT, project TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'idle',
  pinned INTEGER NOT NULL DEFAULT 0, parent_id TEXT, model TEXT, save_dir TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS thread_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL, from_thread TEXT,
  text TEXT NOT NULL, ts REAL NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS current_thread (project TEXT PRIMARY KEY, thread_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS gate_decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, thread_id TEXT, tool TEXT NOT NULL, target TEXT NOT NULL,
  context TEXT, p_safe REAL, light TEXT NOT NULL, decision TEXT NOT NULL, rule TEXT NOT NULL, answer TEXT,
  executed INTEGER NOT NULL DEFAULT 0, latency_ms REAL, impl TEXT);
";

pub struct Store {
    conn: Connection,
}

impl Store {
    /// Open (creating if needed) `<home>/state.db`.
    pub fn open(home: impl AsRef<Path>) -> Result<Self> {
        let home = home.as_ref();
        std::fs::create_dir_all(home)
            .map_err(|e| StoreError::Db(format!("create {}: {e}", home.display())))?;
        let conn = Connection::open(home.join("state.db"))?;
        conn.busy_timeout(std::time::Duration::from_secs(5))?;
        conn.execute_batch("PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;")?;
        conn.execute_batch(SCHEMA)?;
        Ok(Store { conn })
    }

    /// In-memory store (tests / ephemeral REPL sessions).
    pub fn open_in_memory() -> Result<Self> {
        let conn = Connection::open_in_memory()?;
        conn.execute_batch("PRAGMA foreign_keys=ON;")?;
        conn.execute_batch(SCHEMA)?;
        Ok(Store { conn })
    }

    pub fn exists(&self, id: &str) -> Result<bool> {
        Ok(self
            .conn
            .query_row("SELECT 1 FROM threads WHERE id = ?1", [id], |_| Ok(()))
            .optional()?
            .is_some())
    }

    fn require(&self, id: &str) -> Result<Thread> {
        self.get(id)?.ok_or_else(|| StoreError::UnknownThread(id.to_string()))
    }

    pub fn new_threads(&mut self, req: &NewThreads) -> Result<Vec<Thread>> {
        if let Some(p) = req.parent_id {
            if !self.exists(p)? {
                return Err(StoreError::UnknownThread(p.to_string()));
            }
        }
        let count = req.count.max(1);
        let tx = self.conn.transaction()?;
        let mut ids = Vec::with_capacity(count);
        let mut gen = ulid::Generator::new();
        for i in 0..count {
            let id = gen
                .generate()
                .map_err(|e| StoreError::Db(e.to_string()))?
                .to_string();
            let title = req
                .titles
                .get(i)
                .cloned()
                .unwrap_or_else(|| format!("thread {}", i + 1));
            let ts = now_ms();
            tx.execute(
                "INSERT INTO threads (id,title,state,project,parent_id,pinned,created_at,updated_at)
                 VALUES (?1,?2,'idle',?3,?4,0,?5,?5)",
                params![id, title, req.project, req.parent_id, ts],
            )?;
            if let Some(p) = req.initial_prompt.filter(|p| !p.is_empty()) {
                tx.execute(
                    "INSERT INTO thread_messages (thread_id,from_thread,text,ts) VALUES (?1,'user',?2,?3)",
                    params![id, p, ts],
                )?;
            }
            ids.push(id);
        }
        tx.commit()?;
        ids.iter().map(|id| self.require(id)).collect()
    }

    pub fn get(&self, id: &str) -> Result<Option<Thread>> {
        let t = self
            .conn
            .query_row(
                "SELECT id,COALESCE(title,''),state,project,parent_id,pinned,created_at,updated_at
                 FROM threads WHERE id = ?1",
                [id],
                row_to_thread,
            )
            .optional()?;
        match t {
            Some(mut t) => {
                t.messages = self.messages(&t.id)?;
                Ok(Some(t))
            }
            None => Ok(None),
        }
    }

    pub fn messages(&self, id: &str) -> Result<Vec<Message>> {
        let mut st = self.conn.prepare_cached(
            "SELECT COALESCE(from_thread,''),text,ts FROM thread_messages WHERE thread_id = ?1 ORDER BY id",
        )?;
        let rows = st.query_map([id], |r| {
            Ok(Message { from: r.get(0)?, text: r.get(1)?, ts: r.get(2)? })
        })?;
        Ok(rows.collect::<std::result::Result<_, _>>()?)
    }

    /// List threads in creation order. Without `state`, archived threads are hidden.
    pub fn list(&self, state: Option<ThreadState>, project: Option<&str>) -> Result<Vec<Thread>> {
        let mut st = self.conn.prepare_cached(
            "SELECT id,COALESCE(title,''),state,project,parent_id,pinned,created_at,updated_at FROM threads
             WHERE (?1 IS NULL AND state != 'archived' OR state = ?1)
               AND (?2 IS NULL OR project = ?2)
             ORDER BY created_at, rowid",
        )?;
        let rows = st.query_map(params![state.map(|s| s.as_str()), project], row_to_thread)?;
        let mut out: Vec<Thread> = rows.collect::<std::result::Result<_, _>>()?;
        for t in &mut out {
            t.messages = self.messages(&t.id)?;
        }
        Ok(out)
    }

    fn touch(&self, sql: &str, id: &str, arg: Option<&str>) -> Result<Thread> {
        self.require(id)?;
        self.conn.execute(sql, params![id, now_ms(), arg])?;
        self.require(id)
    }

    pub fn archive(&self, id: &str) -> Result<Thread> {
        self.touch("UPDATE threads SET state='archived', updated_at=?2 WHERE id=?1 AND ?3 IS NULL", id, None)
    }

    pub fn restore(&self, id: &str) -> Result<Thread> {
        let t = self.require(id)?;
        if t.state != ThreadState::Archived {
            return Err(StoreError::NotArchived(id.to_string()));
        }
        self.touch("UPDATE threads SET state='idle', updated_at=?2 WHERE id=?1 AND ?3 IS NULL", id, None)
    }

    pub fn set_pinned(&self, id: &str, pinned: bool) -> Result<Thread> {
        let v = if pinned { "1" } else { "0" };
        self.touch("UPDATE threads SET pinned=CAST(?3 AS INTEGER), updated_at=?2 WHERE id=?1", id, Some(v))
    }

    pub fn rename(&self, id: &str, title: &str) -> Result<Thread> {
        self.touch("UPDATE threads SET title=?3, updated_at=?2 WHERE id=?1", id, Some(title))
    }

    pub fn set_state(&self, id: &str, state: ThreadState) -> Result<Thread> {
        self.touch("UPDATE threads SET state=?3, updated_at=?2 WHERE id=?1", id, Some(state.as_str()))
    }

    /// SPEC step 9 audit: one row per gate decision (`gate_decisions`). `d` is a Keeper event JSON.
    pub fn audit(&self, thread_id: Option<&str>, d: &Value, imp: &str) -> Result<()> {
        let st = |k: &str| d.get(k).and_then(Value::as_str).map(String::from);
        self.conn.execute(
            "INSERT INTO gate_decisions (ts,thread_id,tool,target,context,p_safe,light,decision,rule,answer,executed,latency_ms,impl)
             VALUES (?1,?2,?3,?4,?5,?6,?7,?8,?9,?10,?11,?12,?13)",
            params![now_ms(), thread_id, st("tool").unwrap_or_default(), st("target").unwrap_or_default(), st("context"),
                    d.get("p_safe").and_then(Value::as_f64), st("light").unwrap_or_default(), st("decision").unwrap_or_default(),
                    st("rule").unwrap_or_default(), st("answer"), d.get("executed").and_then(Value::as_bool).unwrap_or(false),
                    d.get("gate_latency_ms").and_then(Value::as_f64), imp],
        )?;
        Ok(())
    }

    /// Last `limit` audit rows, newest first.
    pub fn audit_log(&self, limit: usize) -> Result<Vec<Value>> {
        let mut q = self.conn.prepare(
            "SELECT ts,thread_id,tool,target,p_safe,light,decision,rule,answer,executed,impl FROM gate_decisions ORDER BY id DESC LIMIT ?1",
        )?;
        let rows = q.query_map([limit as i64], |r| {
            Ok(json!({"ts": r.get::<_, f64>(0)?, "thread_id": r.get::<_, Option<String>>(1)?, "tool": r.get::<_, String>(2)?,
                      "target": r.get::<_, String>(3)?, "p_safe": r.get::<_, Option<f64>>(4)?, "light": r.get::<_, String>(5)?,
                      "decision": r.get::<_, String>(6)?, "rule": r.get::<_, String>(7)?, "answer": r.get::<_, Option<String>>(8)?,
                      "executed": r.get::<_, bool>(9)?, "impl": r.get::<_, Option<String>>(10)?}))
        })?;
        Ok(rows.collect::<std::result::Result<_, _>>()?)
    }

    /// The project's current thread (`current_thread` table, shared with agj-py), if any and not archived.
    pub fn current(&self, project: &str) -> Result<Option<Thread>> {
        let id: Option<String> = self
            .conn
            .query_row("SELECT thread_id FROM current_thread WHERE project = ?1", [project], |r| r.get(0))
            .optional()?;
        Ok(match id {
            Some(id) => self.get(&id)?.filter(|t| t.state != ThreadState::Archived),
            None => None,
        })
    }

    pub fn set_current(&self, project: &str, id: &str) -> Result<()> {
        self.conn.execute("INSERT OR REPLACE INTO current_thread VALUES (?1, ?2)", params![project, id])?;
        Ok(())
    }

    /// Current thread of the project, creating (and making current) a new one if needed.
    pub fn current_or_new(&mut self, project: &str, title: &str) -> Result<Thread> {
        if let Some(t) = self.current(project)? {
            return Ok(t);
        }
        let t = self.new_threads(&NewThreads { project, count: 1, titles: vec![title.to_string()], parent_id: None, initial_prompt: None })?.remove(0);
        self.set_current(project, &t.id)?;
        Ok(t)
    }

    /// Deliver `text` from thread `from` to thread `to` (recorded in the target).
    pub fn message(&self, from: &str, to: &str, text: &str) -> Result<()> {
        self.require(from)?;
        self.require(to)?;
        let ts = now_ms();
        self.conn.execute(
            "INSERT INTO thread_messages (thread_id,from_thread,text,ts) VALUES (?1,?2,?3,?4)",
            params![to, from, text, ts],
        )?;
        self.conn
            .execute("UPDATE threads SET updated_at=?2 WHERE id=?1", params![to, ts])?;
        Ok(())
    }
}

fn row_to_thread(r: &rusqlite::Row) -> rusqlite::Result<Thread> {
    let state: String = r.get(2)?;
    Ok(Thread {
        id: r.get(0)?,
        title: r.get(1)?,
        state: ThreadState::parse(&state).unwrap_or(ThreadState::Idle),
        project: r.get(3)?,
        parent_id: r.get(4)?,
        pinned: r.get::<_, i64>(5)? != 0,
        created_at: r.get(6)?,
        updated_at: r.get(7)?,
        messages: Vec::new(),
    })
}

fn s<'a>(op: &'a Value, k: &str) -> Option<&'a str> {
    op.get(k).and_then(Value::as_str)
}

fn need<'a>(op: &'a Value, k: &str) -> Result<&'a str> {
    s(op, k).ok_or_else(|| StoreError::BadRequest(format!("missing field `{k}`")))
}

fn run(store: &mut Store, op: &Value) -> Result<Value> {
    let kind = need(op, "op")?;
    let threads = |v: Vec<Thread>| json!({"ok": true, "error": null, "threads": v.iter().map(Thread::to_json).collect::<Vec<_>>()});
    match kind {
        "new" => {
            let titles = op
                .get("titles")
                .and_then(Value::as_array)
                .map(|a| a.iter().map(|t| t.as_str().map(String::from).unwrap_or_else(|| t.to_string())).collect())
                .unwrap_or_default();
            let req = NewThreads {
                project: s(op, "project").unwrap_or(""),
                count: op.get("count").and_then(Value::as_u64).unwrap_or(1) as usize,
                titles,
                parent_id: s(op, "parent_id"),
                initial_prompt: s(op, "initial_prompt"),
            };
            Ok(threads(store.new_threads(&req)?))
        }
        "list" => {
            let state = match s(op, "state") {
                Some(x) => Some(ThreadState::parse(x).ok_or_else(|| StoreError::BadRequest(format!("bad state `{x}`")))?),
                None => None,
            };
            Ok(threads(store.list(state, s(op, "project"))?))
        }
        "show" => Ok(threads(vec![store.require(need(op, "id")?)?])),
        "archive" => Ok(threads(vec![store.archive(need(op, "id")?)?])),
        "restore" => Ok(threads(vec![store.restore(need(op, "id")?)?])),
        "pin" => {
            let pinned = op.get("pinned").and_then(Value::as_bool).unwrap_or(true);
            Ok(threads(vec![store.set_pinned(need(op, "id")?, pinned)?]))
        }
        "unpin" => Ok(threads(vec![store.set_pinned(need(op, "id")?, false)?])),
        "rename" => Ok(threads(vec![store.rename(need(op, "id")?, need(op, "title")?)?])),
        "message" => {
            let (from, to, text) = (need(op, "from")?, need(op, "to")?, need(op, "text")?);
            store.message(from, to, text)?;
            Ok(json!({"ok": true, "error": null, "threads": [],
                      "message": {"from": from, "to": to, "text": text}}))
        }
        other => Err(StoreError::BadRequest(format!("unknown op `{other}`"))),
    }
}

/// Adapter entry point: takes the full request (`{"kind":"threads","op":{...},"agj_home"?}`)
/// and returns the contract response (`{ok, error, threads, message?}`).
pub fn handle(req: &Value) -> Value {
    let err = |e: StoreError| json!({"ok": false, "error": e.to_string(), "threads": []});
    let Some(op) = req.get("op").filter(|o| o.is_object()) else {
        return err(StoreError::BadRequest("missing `op` object".into()));
    };
    let home = resolve_home(s(req, "agj_home"));
    let mut store = match Store::open(&home) {
        Ok(st) => st,
        Err(e) => return err(e),
    };
    run(&mut store, op).unwrap_or_else(err)
}

#[cfg(test)]
mod current_tests {
    use super::*;

    #[test]
    fn current_thread_is_created_once_and_dropped_when_archived() {
        let mut st = Store::open_in_memory().unwrap();
        let a = st.current_or_new("/p", "first").unwrap();
        assert_eq!(st.current_or_new("/p", "again").unwrap().id, a.id);
        assert_eq!(a.state, ThreadState::Idle);
        st.archive(&a.id).unwrap();
        assert!(st.current("/p").unwrap().is_none());
        assert_ne!(st.current_or_new("/p", "next").unwrap().id, a.id);
    }

    #[test]
    fn audit_rows_roundtrip() {
        let st = Store::open_in_memory().unwrap();
        let ev = json!({"tool": "run_command", "target": "rm README.md", "light": "red", "decision": "force_ask", "rule": "delete-tracked", "answer": "deny"});
        st.audit(Some("T1"), &ev, "rust").unwrap();
        let log = st.audit_log(5).unwrap();
        assert_eq!((log[0]["rule"].as_str(), log[0]["executed"].as_bool()), (Some("delete-tracked"), Some(false)));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_thread_lifecycle_states_exist() {
        assert_ne!(ThreadState::Idle, ThreadState::Archived);
        assert_ne!(ThreadState::Active, ThreadState::Idle);
    }

    #[test]
    fn in_memory_roundtrip() {
        let mut st = Store::open_in_memory().unwrap();
        let ts = st
            .new_threads(&NewThreads { project: "/p", count: 3, ..Default::default() })
            .unwrap();
        assert_eq!(ts.len(), 3);
        assert_eq!(ts[2].title, "thread 3");
        assert!(ts.iter().all(|t| t.id.len() == 26 && t.state == ThreadState::Idle));
        st.set_state(&ts[0].id, ThreadState::Active).unwrap();
        assert_eq!(st.list(Some(ThreadState::Active), None).unwrap().len(), 1);
        st.set_pinned(&ts[1].id, true).unwrap();
        assert!(st.set_pinned(&ts[1].id, false).map(|t| !t.pinned).unwrap());
    }
}
