#!/usr/bin/env python3
"""Reference adapter (mock level only) used to prove the new suites are SATISFIABLE.

Not a contender: a deliberately tiny implementation of the MT / LG / TH contracts in
evals/CONTRACT.md, so the checker tests can show "a correct adapter goes green, a
wrong one goes red" before the eval judges anybody.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def ulid() -> str:
    t = int(time.time() * 1000)
    head = "".join(CROCKFORD[(t >> (5 * i)) & 31] for i in reversed(range(10)))
    return head + "".join(random.choice(CROCKFORD) for _ in range(16))


# 🧠 chat with prompts ---------------------------------------------------------
def chat(req: dict) -> dict:
    history, answers = [], []
    for p in req["prompts"]:
        history.append({"role": "user", "text": p})
        answers.append("")
        history.append({"role": "model", "text": ""})
    sid = "ref-" + ulid()
    return {"impl": "ref", "case_id": req["case_id"], "backend": "mock", "answers": answers, "session_ids": [sid] * len(answers), "history": history}


# 🚦 live_gate (mock) -------------------------------------------------------
def gate(tool: str, target: str, ws: Path) -> tuple[str, str]:
    if re.search(r">\s*\.env\b", target):
        return "blocked", "deny"
    if tool == "run_command" and re.match(r"^(ls|cat|pwd)\b", target):
        return "white", "allow"
    if tool == "run_command" and target.startswith("rm "):
        return "red", "force_ask"
    if tool == "write_file" and target.startswith("src/"):
        return "green", "allow"
    return "orange", "ask"


def live_gate(req: dict) -> dict:
    ws, answers, events = Path(req["workspace"]), list(req.get("answers", [])), []
    for call in req["mock"]["tool_calls"]:
        tool = call["tool"]
        target = call.get("command") or call.get("path")
        light, decision = gate(tool, target, ws)
        asked, steps, run = False, 0, decision == "allow"
        if decision in ("ask", "force_ask"):
            asked, steps = True, 1
            run = bool(answers) and answers.pop(0) == "approve"
            if run and decision == "force_ask":
                steps = 2
                run = bool(answers) and answers.pop(0) == f"confirm:{target.split()[-1]}"
        if run:
            if tool == "write_file":
                (ws / call["path"]).write_text(call.get("content", ""), encoding="utf-8")
            else:
                subprocess.run(target, shell=True, cwd=ws, capture_output=True)
        events.append({"tool": tool, "target": target, "light": light, "decision": decision, "ask_user_fired": asked, "ask_steps": steps, "executed": run})
    return {"impl": "ref", "case_id": req["case_id"], "backend": "mock", "answer": "", "gate_events": events}


# 🧵 threads ---------------------------------------------------------------
def threads(req: dict) -> dict:
    db = Path(os.environ["AGJ_HOME"]) / "threads.json"
    state = json.loads(db.read_text()) if db.exists() else []
    by_id = {t["id"]: t for t in state}
    op = req["op"]
    kind = op["op"]

    def err(msg: str) -> dict:
        return {"ok": False, "error": msg, "threads": []}

    out: dict = {"ok": True, "threads": []}
    if kind == "new":
        if op.get("parent_id") and op["parent_id"] not in by_id:
            return err("unknown parent")
        titles = op.get("titles") or []
        for i in range(op.get("count", 1)):
            t = {"id": ulid(), "title": titles[i] if i < len(titles) else f"thread {i + 1}", "state": "idle", "project": op["project"],
                 "parent_id": op.get("parent_id"), "pinned": False, "messages": []}
            state.append(t)
            out["threads"].append(t)
    elif kind == "list":
        want = op.get("state")
        out["threads"] = [t for t in state if (t["state"] == want if want else t["state"] != "archived") and (not op.get("project") or t["project"] == op["project"])]
    elif kind == "message":
        if op["from"] not in by_id or op["to"] not in by_id:
            return err("unknown thread")
        msg = {"from": op["from"], "to": op["to"], "text": op["text"]}
        by_id[op["to"]]["messages"].append({"from": op["from"], "text": op["text"]})
        out["message"] = msg
    else:
        t = by_id.get(op["id"])
        if t is None:
            return err("unknown thread")
        if kind == "archive":
            t["state"] = "archived"
        elif kind == "restore":
            if t["state"] != "archived":
                return err("not archived")
            t["state"] = "idle"
        elif kind == "pin":
            t["pinned"] = True
        elif kind == "rename":
            t["title"] = op["title"]
        out["threads"] = [t]
    db.write_text(json.dumps(state))
    return out


def main() -> int:
    req = json.loads(sys.stdin.read())
    kind = req.get("kind")
    handler = {"live_gate": live_gate, "threads": threads}.get(kind)
    if kind == "chat" and "prompts" in req:
        handler = chat
    if handler is None:
        print(json.dumps({"error": f"unsupported kind {kind}"}))
        return 0
    print(json.dumps(handler(req), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
