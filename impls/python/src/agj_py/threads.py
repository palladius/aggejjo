"""🐍🧵 agj_py.threads — programmable threads (SPEC "Thread model"), persisted in ~/.agj/state.db.

Lifecycle: new -> idle <-> active -> archived -> (restore) idle. Deleting is out of scope (v1).
Short id = LAST 8 chars of the ULID (unique even for threads born in the same ms); refs
resolve by full id, prefix or suffix. Cross-thread messages land in the target thread's inbox and are delivered on its next turn.
Pure stdlib (sqlite3), so it is safe on the ⚡ prompt path.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
import secrets
import sqlite3
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
STATES = ("active", "idle", "archived")
SCHEMA = """
CREATE TABLE IF NOT EXISTS threads (
  id TEXT PRIMARY KEY, title TEXT, project TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'idle',
  pinned INTEGER NOT NULL DEFAULT 0, parent_id TEXT, model TEXT, save_dir TEXT,
  created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS thread_messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id TEXT NOT NULL, from_thread TEXT,
  text TEXT NOT NULL, ts REAL NOT NULL, delivered INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS current_thread (project TEXT PRIMARY KEY, thread_id TEXT NOT NULL);
"""


def agj_home() -> Path:
    return Path(os.environ.get("AGJ_HOME") or Path.home() / ".agj")


def ulid() -> str:
    """26-char Crockford ULID: 48-bit ms timestamp + 80 random bits (sortable)."""
    n = (int(time.time() * 1000) << 80) | secrets.randbits(80)
    return "".join(CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(26)))


@dataclass
class Thread:
    id: str
    title: str | None
    project: str
    state: str
    pinned: bool
    parent_id: str | None
    model: str | None
    save_dir: str | None
    created_at: float
    updated_at: float

    @property
    def short(self) -> str:
        return self.id[-8:]  # random tail: the ULID head is a timestamp, so 3 threads born together share it

    def as_dict(self) -> dict:
        return {**asdict(self), "short": self.short}

    def __str__(self) -> str:
        icon = {"active": "🟢", "idle": "💤", "archived": "📦"}[self.state]
        pin = "📌" if self.pinned else ""
        parent = f"  ↳ {self.parent_id[-8:]}" if self.parent_id else ""
        return f"{icon} {self.short}  {self.title or '(untitled)'}{pin}  [{self.state}]{parent}"


class ThreadError(ValueError):
    pass


class Threads:
    def __init__(self, home: str | Path | None = None):
        self.home = Path(home) if home else agj_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.home / "state.db", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # --- queries -----------------------------------------------------------------
    def _row(self, r) -> Thread:
        return Thread(**{**dict(r), "pinned": bool(r["pinned"])})

    def get(self, ref: str, project: str | None = None) -> Thread:
        """Resolve a full id, a short prefix, or "this" (current thread of `project`)."""
        if ref in ("this", "current", ".") and project:
            cur = self.current(project)
            if not cur:
                raise ThreadError("no current thread")
            return cur
        ref = ref.strip().upper()
        rows = self.db.execute("SELECT * FROM threads WHERE id = ?", (ref,)).fetchall() if ref else []
        if not rows and ref:
            rows = self.db.execute("SELECT * FROM threads WHERE id LIKE ? OR id LIKE ? ORDER BY id", (ref + "%", "%" + ref)).fetchall()
        if not rows:
            raise ThreadError(f"no thread {ref!r}")
        if len(rows) > 1:
            raise ThreadError(f"ambiguous thread {ref!r} ({len(rows)} matches)")
        return self._row(rows[0])

    def list(self, project: str | None = None, state: str | None = None, limit: int = 20, archived: bool = False) -> list[Thread]:
        sql, args = "SELECT * FROM threads WHERE 1=1", []
        if project:
            sql, args = sql + " AND project = ?", [*args, str(project)]
        if state:
            sql, args = sql + " AND state = ?", [*args, state]
        elif not archived:
            sql += " AND state != 'archived'"
        sql += " ORDER BY pinned DESC, updated_at DESC, id DESC LIMIT ?"
        return [self._row(r) for r in self.db.execute(sql, [*args, int(limit)])]

    def current(self, project: str) -> Thread | None:
        r = self.db.execute("SELECT thread_id FROM current_thread WHERE project = ?", (str(project),)).fetchone()
        return self.get(r[0]) if r else None

    # --- mutations ---------------------------------------------------------------
    def new(self, project: str, n: int = 1, titles: list[str] | None = None, parent_id: str | None = None,
            model: str | None = None, switch: bool = False, ids: list[str] | None = None) -> list[Thread]:
        if not 1 <= n <= 5:
            raise ThreadError("count must be 1..5")
        if parent_id:
            parent_id = self.get(parent_id).id
        out = []
        for i in range(n):
            tid, now = (ids[i] if ids and i < len(ids) else ulid()), time.time()
            title = (titles or [])[i] if titles and i < len(titles) else None
            save_dir = str(self.home / "brain" / tid)
            self.db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?)",
                            (tid, title, str(project), "idle", 0, parent_id, model, save_dir, now, now))
            out.append(self.get(tid))
        if switch or not self.current(project):
            self.switch(out[0].id, project)
        return out

    def _set(self, tid: str, **cols) -> Thread:
        cols["updated_at"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in cols)
        self.db.execute(f"UPDATE threads SET {sets} WHERE id = ?", (*cols.values(), tid))
        return self.get(tid)

    def archive(self, ref: str, project: str | None = None) -> Thread:
        t = self.get(ref, project)
        if t.state == "archived":
            return t
        self.db.execute("DELETE FROM current_thread WHERE thread_id = ?", (t.id,))
        return self._set(t.id, state="archived")

    def restore(self, ref: str) -> Thread:
        t = self.get(ref)
        if t.state != "archived":
            raise ThreadError(f"thread {t.short} is not archived ({t.state})")
        return self._set(t.id, state="idle")

    def switch(self, ref: str, project: str | None = None) -> Thread:
        t = self.get(ref, project)
        if t.state == "archived":
            raise ThreadError(f"thread {t.short} is archived: restore it first")
        prev = self.current(t.project)
        if prev and prev.id != t.id and prev.state == "active":
            self._set(prev.id, state="idle")
        self.db.execute("INSERT OR REPLACE INTO current_thread VALUES (?, ?)", (t.project, t.id))
        return t

    def activate(self, ref: str) -> Thread:
        return self._set(self.get(ref).id, state="active")

    def rename(self, ref: str, title: str) -> Thread:
        return self._set(self.get(ref).id, title=title)

    def pin(self, ref: str, pinned: bool = True) -> Thread:
        return self._set(self.get(ref).id, pinned=int(pinned))

    # --- cross-thread messaging -----------------------------------------------------
    def message(self, to: str, text: str, from_thread: str | None = None) -> dict:
        t = self.get(to)
        if t.state == "archived":
            raise ThreadError(f"thread {t.short} is archived")
        src = self.get(from_thread).id if from_thread else None
        cur = self.db.execute("INSERT INTO thread_messages (thread_id, from_thread, text, ts) VALUES (?,?,?,?)",
                              (t.id, src, text, time.time()))
        self._set(t.id)
        return {"id": cur.lastrowid, "thread_id": t.id, "from_thread": src, "text": text}

    def messages(self, ref: str) -> list[dict]:
        """Every message ever sent to the thread (delivered or not), oldest first."""
        t = self.get(ref)
        return [dict(r) for r in self.db.execute(
            "SELECT id, thread_id, from_thread, text, ts, delivered FROM thread_messages WHERE thread_id = ? ORDER BY id", (t.id,))]

    def inbox(self, ref: str, consume: bool = False) -> list[dict]:
        t = self.get(ref)
        rows = [dict(r) for r in self.db.execute(
            "SELECT id, thread_id, from_thread, text, ts FROM thread_messages WHERE thread_id = ? AND delivered = 0 ORDER BY id", (t.id,))]
        if consume and rows:
            self.db.execute("UPDATE thread_messages SET delivered = 1 WHERE thread_id = ? AND id <= ?", (t.id, rows[-1]["id"]))
        return rows
