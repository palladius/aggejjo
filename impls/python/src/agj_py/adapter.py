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
    if req.get("mode") != "live":
        return result
    from agj_py.backend import Sdk

    t0 = time.monotonic()
    sdk = Sdk(ws, ins.text).boot_async()
    parts: list[str] = []
    sdk.ask(req["prompt"], parts.append)
    return {**result, "answer": "".join(parts).strip(), "backend": "mock" if sdk.failed() else "sdk",
            "backend_status": sdk.status, "live_ms": round((time.monotonic() - t0) * 1000)}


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
    print(json.dumps(chat(req) if req.get("kind") == "chat" else GateRun(req).call(), ensure_ascii=False))
    sys.stdout.flush()
    os._exit(0)  # do not wait on the SDK's background loop thread
