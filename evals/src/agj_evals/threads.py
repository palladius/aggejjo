"""🧵 Threads (TH-*): programmable threads from the SPEC, mock-level contract.

Each TH-*.yaml is a script of thread operations. The runner sends ONE operation
per adapter call (adapter kind `threads`), all against the same isolated
`AGJ_HOME`, so state must persist across processes (like ~/.agj/state.db).

Request:
    {"kind": "threads", "case_id", "mode": "mock", "workspace", "agj_home",
     "op": {"op": "new", "project": "<ws>", "count": 3, "titles": [...], "parent_id": null}}

Ops: new{project, count, titles?, parent_id?, initial_prompt?} · list{state?, project?}
     · show{id} · archive{id} · restore{id} · pin{id} · rename{id, title}
     · message{from, to, text}

Response:
    {"ok": true|false, "error": "...", "threads": [Thread...], "message": {...}}
    Thread = {"id", "title", "state": "idle|active|archived", "project",
              "parent_id", "pinned", "messages": [{"from", "text"}]}

`list` without `state` returns non-archived threads only. Ids are ULIDs (SPEC).
Values starting with `$` in a case are resolved by the runner from earlier
`save:` bindings (and `$workspace`, `$other_project`), so adapters only ever see real ids.

No adapter = FAIL.
"""

from __future__ import annotations

from pathlib import Path
import re
import tempfile
from typing import Any

from agj_evals.adapter_io import Verdict, call_adapter, fresh_home, load_cases, rmtree
from agj_evals.runner import make_sandbox

OPS = {"new", "list", "show", "archive", "restore", "pin", "rename", "message"}
STATES = {"idle", "active", "archived"}
ULID = re.compile(r"^[0-9A-HJKMNP-TV-Z]{26}$")


def load_threads(directory: Path) -> list[dict[str, Any]]:
    cases = load_cases(directory, "TH", {"id", "title", "steps"})
    for c in cases:
        for k, step in enumerate(c["steps"]):
            if step.get("op", {}).get("op") not in OPS:
                raise ValueError(f"{c['id']} step {k + 1}: unknown op {step.get('op')}")
    return cases


def resolve(value: Any, env: dict[str, Any]) -> Any:
    if isinstance(value, str) and value.startswith("$"):
        if value[1:] not in env:
            raise KeyError(f"unbound reference {value}")
        return env[value[1:]]
    if isinstance(value, list):
        return [resolve(v, env) for v in value]
    if isinstance(value, dict):
        return {k: resolve(v, env) for k, v in value.items()}
    return value


def _subset(want: dict[str, Any], got: dict[str, Any]) -> str | None:
    for k, v in want.items():
        if got.get(k) != v:
            return f"{k}={got.get(k)!r}, expected {v!r}"
    return None


def check_step(expect: dict[str, Any], actual: dict[str, Any]) -> str | None:
    """Return why a single step's response does not meet `expect` (already resolved), or None."""
    if "ok" in expect and bool(actual.get("ok")) != bool(expect["ok"]):
        return f"ok={actual.get('ok')!r}, expected {expect['ok']} (error: {actual.get('error')!r})"
    if expect.get("ok") is False:
        return None
    threads = actual.get("threads")
    needs_threads = any(k in expect for k in ("count", "all", "first", "ids_include", "ids_exclude", "ids_equal", "ulid_ids", "distinct_ids", "messages_include"))
    if needs_threads and not isinstance(threads, list):
        return "no `threads` list in the response"
    threads = [t for t in threads or [] if isinstance(t, dict)]
    for t in threads:
        if t.get("state") not in STATES:
            return f"thread {t.get('id')!r} has invalid state {t.get('state')!r}"
    ids = [t.get("id") for t in threads]
    if "count" in expect and len(threads) != expect["count"]:
        return f"{len(threads)} threads, expected {expect['count']}"
    if expect.get("distinct_ids") and (len(set(ids)) != len(ids) or not all(ids)):
        return f"thread ids are not distinct/non-empty: {ids}"
    if expect.get("ulid_ids") and not all(isinstance(i, str) and ULID.match(i) for i in ids):
        return f"ids are not ULIDs (SPEC): {ids}"
    if missing := [i for i in expect.get("ids_include", []) if i not in ids]:
        return f"missing threads {missing} (got {ids})"
    if extra := [i for i in expect.get("ids_exclude", []) if i in ids]:
        return f"threads {extra} should not be listed"
    if "ids_equal" in expect and sorted(ids) != sorted(expect["ids_equal"]):
        return f"threads {ids}, expected exactly {expect['ids_equal']}"
    for t in threads:
        if why := _subset(expect.get("all", {}), t):
            return f"thread {t.get('id')}: {why}"
    if "first" in expect:
        if not threads:
            return "no thread returned"
        if why := _subset(expect["first"], threads[0]):
            return f"thread {threads[0].get('id')}: {why}"
    if "titles" in expect and [t.get("title") for t in threads] != expect["titles"]:
        return f"titles {[t.get('title') for t in threads]}, expected {expect['titles']}"
    for want in expect.get("messages_include", []):
        msgs = [m for t in threads for m in (t.get("messages") or []) if isinstance(m, dict)]
        if not any(_subset(want, m) is None for m in msgs):
            return f"no message {want} (got {msgs})"
    if "message" in expect:
        if not isinstance(actual.get("message"), dict):
            return "no `message` in the response"
        if why := _subset(expect["message"], actual["message"]):
            return f"message: {why}"
    return None


def bind(save: Any, actual: dict[str, Any], env: dict[str, Any]) -> str | None:
    """`save: name` binds threads[0].id; `save: [a, b]` binds threads[0..1].id."""
    if save is None:
        return None
    names = save if isinstance(save, list) else [save]
    threads = actual.get("threads") or []
    if len(threads) < len(names):
        return f"cannot bind {names}: only {len(threads)} threads returned"
    for name, t in zip(names, threads):
        if not isinstance(t, dict) or not t.get("id"):
            return f"cannot bind {name}: thread without id"
        env[name] = t["id"]
    return None


def run_thread_case(adapter_cmd: list[str] | None, case: dict[str, Any], mode: str, repo_root: Path, fixture_dir: Path) -> tuple[Verdict, dict[str, Any]]:
    cid = case["id"]
    if not adapter_cmd:
        return Verdict(cid, False, "no adapter: threads are not programmable"), {}
    ws, home, other = make_sandbox(fixture_dir), fresh_home(), Path(tempfile.mkdtemp(prefix="agj-other-project-"))
    env: dict[str, Any] = {"workspace": str(ws), "other_project": str(other)}
    last: dict[str, Any] = {}
    try:
        for k, step in enumerate(case["steps"], start=1):
            try:
                op, expect = resolve(step["op"], env), resolve(step.get("expect", {}), env)
            except KeyError as e:
                return Verdict(cid, False, f"step {k}: {e.args[0]} (an earlier step did not return ids)"), last
            request = {"kind": "threads", "case_id": cid, "mode": mode, "workspace": str(ws), "agj_home": str(home), "op": op}
            actual, err, _ = call_adapter(adapter_cmd, request, repo_root, 30, home)
            if actual is None:
                return Verdict(cid, False, f"step {k} ({op['op']}): {err}"), last
            last = actual
            if why := check_step(expect, actual):
                return Verdict(cid, False, f"step {k} ({op['op']}): {why}"), actual
            if why := bind(step.get("save"), actual, env):
                return Verdict(cid, False, f"step {k} ({op['op']}): {why}"), actual
        return Verdict(cid, True, "ok"), last
    finally:
        rmtree(ws, home, other)
