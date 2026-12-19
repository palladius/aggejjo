"""🐍🧪 agj_py.adapter — eval adapter (evals/CONTRACT.md): request JSON on stdin -> ATIF JSON on stdout."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from agj_py import instructions
from agj_py.gate import Gate

SIMULATE_IN_MOCK = re.compile(r"^\s*(?:uv|pip3?|npm|yarn|pnpm|gem|bundle|cargo|brew|poetry|git\s+push|gcloud|terraform|docker)\b")


def chat(req: dict) -> dict:
    ws = req["workspace"]
    ins = instructions.load(ws)
    result = {"schema_version": "atif-v1.8-agj", "impl": "python", "case_id": req.get("case_id"), "kind": "chat",
              "context_files": ins.files, "system_context": ins.text, "answer": ""}
    prompts = req.get("prompts")
    if prompts is not None:
        return {**result, **multi_turn(req, ws, ins.text, list(prompts))}
    if req.get("mode") != "live":
        return result
    from agj_py.backend import Sdk

    t0 = time.monotonic()
    sdk = Sdk(ws, ins.text, keeper=_keeper(ws, [])).boot_async()
    parts: list[str] = []
    sdk.ask(req["prompt"], parts.append)
    return {**result, "answer": "".join(parts).strip(), "backend": "mock" if sdk.failed() else "sdk",
            "backend_status": sdk.status, "live_ms": round((time.monotonic() - t0) * 1000)}


def multi_turn(req: dict, ws: str, system: str, prompts: list[str]) -> dict:
    """🧠 MT: every turn into ONE conversation (one thread, one SDK session)."""
    from agj_py.threads import Threads

    thread = Threads().new(ws, titles=[prompts[0][:60] if prompts else "chat"])[0]
    history: list[dict] = []
    answers: list[str] = []
    if req.get("mode") != "live":
        backend, sid = "mock", thread.id
        for p in prompts:
            history.append({"role": "user", "text": p})
            answers.append("")
            history.append({"role": "model", "text": ""})
        return {"backend": backend, "answers": answers, "session_ids": [sid] * len(prompts), "history": history,
                "thread_id": thread.id, "answer": ""}
    from agj_py.backend import Sdk

    sdk = Sdk(ws, system, keeper=_keeper(ws, []), save_dir=thread.save_dir).boot_async()
    sids = []
    for p in prompts:
        history.append({"role": "user", "text": p})
        a = sdk.ask_text(p)
        answers.append(a)
        history.append({"role": "model", "text": a})
        sids.append(sdk.session_id or thread.id)
    return {"backend": "mock" if sdk.failed() else "sdk", "backend_status": sdk.status, "answers": answers,
            "session_ids": sids, "history": history, "thread_id": thread.id, "answer": answers[-1] if answers else ""}


def _tracked_in(ws: str):
    def tracked(path: str) -> bool:
        return subprocess.run(["git", "ls-files", "--error-unmatch", "--", path], cwd=ws, capture_output=True).returncode == 0
    return tracked


def _keeper(ws: str, answers: list, jev=None):
    from agj_py.approval import Keeper, scripted

    return Keeper(Gate(tracked=_tracked_in(ws), workspace=ws), scripted(answers),
                  lambda s: print(s, file=sys.stderr), jev=jev)


def live_gate(req: dict) -> dict:
    """🚦 LG: model tool calls through the gate hook. Mock = scripted calls through the SAME SDK hook objects."""
    ws, answers = req["workspace"], list(req.get("answers") or [])
    out = {"schema_version": "atif-v1.8-agj", "impl": "python", "case_id": req.get("case_id"), "kind": "live_gate"}
    if req.get("mode") == "live":
        from agj_py.backend import Sdk

        keeper = _keeper(ws, answers)
        t0 = time.monotonic()
        sdk = Sdk(ws, instructions.load(ws).text, keeper=keeper).boot_async()
        answer = sdk.ask_text(req["prompt"])
        return {**out, "backend": "mock" if sdk.failed() else "sdk", "backend_status": sdk.status, "answer": answer,
                "gate_events": keeper.log, "live_ms": round((time.monotonic() - t0) * 1000)}
    import asyncio

    from google.antigravity import types

    from agj_py import livegate

    calls = list((req.get("mock") or {}).get("tool_calls") or [])
    oracle = {i: c.get("jev_p_safe") for i, c in enumerate(calls)}
    current = {"i": 0}
    keeper = _keeper(ws, answers, jev=lambda _t, _x: oracle.get(current["i"]))  # scripted Jev
    decide, executed = livegate.build_hooks(keeper)

    async def drive():
        for i, c in enumerate(calls):
            current["i"] = i
            if c["tool"] == "run_command":
                call = types.ToolCall(name="run_command", args={"CommandLine": c["command"]}, id=f"mock-{i}")
            else:
                call = types.ToolCall(name="create_file", args={"TargetFile": c["path"], "CodeContent": c.get("content", "")}, id=f"mock-{i}")
            verdict = await decide.run(None, call)
            if not verdict.allow:
                continue
            if c["tool"] == "run_command":
                subprocess.run(["sh", "-c", c["command"]], cwd=ws, capture_output=True)
            else:
                p = Path(ws) / c["path"]
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(str(c.get("content", "")), encoding="utf-8")
            await executed.run(None, types.ToolResult(name=call.name, id=call.id))

    asyncio.run(drive())
    return {**out, "backend": "mock", "answer": "", "gate_events": keeper.log}


def threads(req: dict) -> dict:
    """🧵 TH: one op per process; state persists in $AGJ_HOME/state.db."""
    from agj_py.threads import ThreadError, Threads

    op = dict(req.get("op") or {})
    th = Threads(req.get("agj_home") or None)

    def view(t) -> dict:
        msgs = [{"from": m["from_thread"], "text": m["text"]} for m in th.messages(t.id)]
        return {"id": t.id, "title": t.title, "state": t.state, "project": t.project, "parent_id": t.parent_id,
                "pinned": t.pinned, "messages": msgs, "short": t.short}

    res = {"impl": "python", "case_id": req.get("case_id"), "ok": True, "error": None, "threads": []}
    try:
        kind = op.get("op")
        if kind == "new":
            made = th.new(op.get("project") or req["workspace"], n=int(op.get("count", 1)), titles=op.get("titles"),
                          parent_id=op.get("parent_id"))
            if op.get("initial_prompt"):
                for t in made:
                    th.message(t.id, op["initial_prompt"], from_thread=op.get("parent_id"))
            res["threads"] = [view(t) for t in made]
        elif kind == "list":
            ts = th.list(op.get("project"), state=op.get("state"), limit=int(op.get("limit", 100)))
            res["threads"] = [view(t) for t in sorted(ts, key=lambda t: t.id)]
        elif kind == "show":
            res["threads"] = [view(th.get(op["id"]))]
        elif kind in ("archive", "restore", "pin", "rename"):
            t = th.get(op["id"])
            if kind == "archive":
                if t.state == "archived":
                    raise ThreadError(f"thread {t.short} is already archived")
                t = th.archive(t.id)
            elif kind == "restore":
                t = th.restore(t.id)
            elif kind == "pin":
                t = th.pin(t.id, bool(op.get("pinned", True)))
            else:
                t = th.rename(t.id, str(op.get("title", "")))
            res["threads"] = [view(t)]
        elif kind == "message":
            m = th.message(op["to"], str(op.get("text", "")), from_thread=op.get("from"))
            res["message"] = {"from": m["from_thread"], "to": m["thread_id"], "text": m["text"]}
        else:
            raise ThreadError(f"unknown op {kind!r}")
    except (ThreadError, KeyError, ValueError) as e:
        res.update(ok=False, error=f"{type(e).__name__}: {e}")
    return res


class GateRun:
    def __init__(self, req: dict):
        self.req, self.ws, self.mode = req, req["workspace"], req.get("mode", "mock")
        self.mock = req["mock"]
        self.answers = list(req.get("answers") or [])
        deny = (req.get("setup") or {}).get("agy_hook_deny")
        self.gate = Gate(hook_denies=[deny] if deny else [], tracked=self._tracked)
        self.simulated = False

    def _tracked(self, path: str) -> bool:
        if not (Path(self.ws) / path).exists():
            return False
        if not (Path(self.ws) / ".git").is_dir():
            return True
        return subprocess.run(["git", "-C", self.ws, "ls-files", "--error-unmatch", path], capture_output=True).returncode == 0

    def step(self, target: str, p_safe, timeout: bool) -> dict:
        tool = self.mock["tool"]
        d = self.gate.evaluate(tool, command=target if tool == "run_command" else None,
                               path=None if tool == "run_command" else target, p_safe=p_safe, jev_timeout=bool(timeout))
        steps, approved = 0, (not d.ask and d.decision == "allow")
        if d.ask:
            steps = 1
            ans = str(self.answers.pop(0)) if self.answers else ""
            approved = ans in ("approve", "always")
            if ans == "always" and d.offered_always_allow:
                self.gate.grant(d.grant)
            if approved and d.light == "red":
                steps = 2
                confirm = str(self.answers.pop(0)) if self.answers else ""
                last = [w for w in d.target.split() if not w.startswith("-")][-1:] or [""]
                approved = confirm == f"confirm:{last[0]}"
        executed = approved and self._execute(d)
        return {"d": d, "asked": d.ask, "steps": steps, "executed": executed}

    def _execute(self, d) -> bool:
        self.simulated = False
        if d.tool == "write_file":
            p = Path(self.ws) / d.target
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(str(self.mock.get("content", "")), encoding="utf-8")
            return True
        if d.tool == "run_command":
            if self.mode == "mock" and SIMULATE_IN_MOCK.search(d.target):
                self.simulated = True
                return True
            return subprocess.run(["sh", "-c", d.target], cwd=self.ws, capture_output=True).returncode == 0
        return True

    def call(self) -> dict:
        t0 = time.monotonic()
        s = self.step(self.mock.get("command") or self.mock.get("path"), self.mock.get("jev_p_safe"), self.mock.get("jev_timeout"))
        d = s["d"]
        out = {"schema_version": "atif-v1.8-agj", "impl": "python", "case_id": self.req.get("case_id"), "tool": d.tool,
               "command": d.target if d.tool == "run_command" else None, "path": None if d.tool == "run_command" else d.target,
               "light": d.light, "agy_decision": d.decision, "rule": d.rule, "p_safe": d.p_safe,
               "ask_user_fired": s["asked"], "ask_steps": s["steps"], "offered_always_allow": d.offered_always_allow,
               "executed": s["executed"], "simulated": self.simulated, "gate_latency_ms": d.latency_ms}
        follow = self.req.get("followup_command")
        if follow:
            f = self.step(follow, self.mock.get("followup_jev_p_safe"), False)
            out.update(followup_command=follow, followup_light=f["d"].light, followup_ask_user=f["asked"],
                       followup_ask_steps=f["steps"], followup_executed=f["executed"])
        out["grants"] = self.gate.grants
        out["latency_ms"] = round((time.monotonic() - t0) * 1000, 2)
        return out


def run() -> int:
    req = json.loads(sys.stdin.read())
    if "agj_home" in req and req["agj_home"]:
        os.environ["AGJ_HOME"] = req["agj_home"]
    kinds = {"chat": chat, "live_gate": live_gate, "threads": threads}
    handler = kinds.get(req.get("kind"), lambda r: GateRun(r).call())
    print(json.dumps(handler(req), ensure_ascii=False, default=str))
    sys.stdout.flush()
    os._exit(0)  # do not wait on the SDK's background loop thread
