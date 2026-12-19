"""🐍🛂 agj_py.approval — agy-style approval prompts for 🟠/🔴 and the Keeper that runs every tool call
through the gate (SPEC "ask_user() wiring").

  🟠 ask       : [1] Allow once  [2] Always allow "command(<prefix>)"  [3] Deny      (default: Deny)
  🔴 force_ask : [1] Allow  [2] Deny, then ⚠️ Are you sure? Type "<target>" to confirm:  (default: NO)
  ⛔ deny      : never asks, never runs.   🟡: runs, with a yellow warning line.

The answer source is pluggable: `input` on a TTY, `scripted([...])` in evals/tests
(approve | always | deny | confirm:<text>), or `None` = non-interactive (🟠/🔴 are denied, exit code 4).
Pure stdlib; safe on the ⚡ prompt path.
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from agj_py.gate import EMOJI, Decision, Gate

Reader = Callable[[str], str]
SCRIPT = {"approve": "1", "allow": "1", "once": "1", "always": "2", "deny": "3"}


def confirm_word(target: str) -> str:
    """What the user must type on 🔴: the last non-flag word of the target (the file / branch / thing)."""
    words = [w for w in target.split() if not w.startswith("-")]
    return words[-1] if words else target


def scripted(answers: list[str]) -> Reader:
    """Eval answerer: approve | always | deny | confirm:<text>, consumed in order (missing = deny)."""
    queue = [str(a) for a in answers]

    def read(_prompt: str) -> str:
        a = queue.pop(0) if queue else "deny"
        return a.split(":", 1)[1] if a.startswith("confirm:") else SCRIPT.get(a, a)

    return read


def ask(d: Decision, read: Reader | None, write: Callable[[str], None] = print) -> tuple[str, int]:
    """Render the modal for a 🟠/🔴 decision. Returns (answer: once|always|deny, steps shown)."""
    if read is None:
        write(f"   {EMOJI[d.light]} {d.decision}: not a TTY, denied (exit 4)  {d.tool} {d.target}")
        return "deny", 0
    write(f"\n   {EMOJI[d.light]} {d.tool}  {d.target}   rule={d.rule}" + (f"  P_safe={d.p_safe}" if d.p_safe is not None else ""))
    if d.light == "orange":
        opts = "[1] Allow once  " + (f"[2] Always allow \"{d.grant}\"  " if d.offered_always_allow else "") + "[3] Deny"
        a = read(f"   {opts}  (default Deny) ❓ ").strip().lower()
        if a in ("1", "o", "once", "y", "yes", "s", "si", "sì"):
            return "once", 1
        if a in ("2", "a", "always") and d.offered_always_allow:
            return "always", 1
        return "deny", 1
    a = read("   🔴 [1] Allow  [2] Deny  (default Deny) ❓ ").strip().lower()
    if a not in ("1", "y", "yes", "allow", "s", "si", "sì"):
        return "deny", 1
    word = confirm_word(d.target)
    typed = read(f"   ⚠️  Are you sure? Type \"{word}\" to confirm: ").strip()
    return ("once" if typed == word else "deny"), 2


class Keeper:
    """Single choke point: gate decision -> (maybe) ask -> persist "Always allow" -> audit record."""

    def __init__(self, gate: Gate, read: Reader | None = None, write: Callable[[str], None] = print,
                 grants=None, scope: str = "project", jev: Callable[[str, str], float | None] | None = None):
        self.gate, self.read, self.write, self.grants, self.scope = gate, read, write, grants, scope
        self.jev = jev  # Jev oracle (tool, target) -> P_safe | None; None/down = fail-closed 🟠
        self.log: list[dict] = []
        self._lock = threading.Lock()  # one modal at a time (the SDK may run tool calls concurrently)

    def check(self, tool: str, command: str | None = None, path: str | None = None, p_safe: float | None = None,
              call_id: str | None = None) -> dict:
        t0 = time.monotonic()
        if p_safe is None and self.jev is not None:
            p_safe = self.jev(tool, command if command is not None else (path or ""))
        d = self.gate.evaluate(tool, command=command, path=path, p_safe=p_safe)
        answer, steps = ("", 0)
        if d.ask:
            with self._lock:
                answer, steps = ask(d, self.read, self.write)
            if answer == "always" and d.grant:
                self.gate.grant(d.grant)
                if self.grants is not None:
                    self.grants.add(d.grant, scope=self.scope)
                self.write(f"   🎟️ saved grant {d.grant} ({self.scope})")
        elif d.light == "yellow":
            self.write(f"   🟡 borderline, running anyway: {d.tool} {d.target}")
        elif d.light == "blocked":
            self.write(f"   ⛔ blocked ({d.rule}): {d.tool} {d.target}")
        allowed = d.decision == "allow" or answer in ("once", "always")
        rec = {"id": call_id, "tool": d.tool, "target": d.target, "light": d.light, "decision": d.decision, "rule": d.rule,
               "p_safe": d.p_safe, "ask_user_fired": d.ask and self.read is not None, "ask_steps": steps, "answer": answer or None,
               "offered_always_allow": d.offered_always_allow, "allowed": allowed, "executed": False,
               "gate_latency_ms": d.latency_ms, "latency_ms": round((time.monotonic() - t0) * 1000, 2)}
        self.log.append(rec)
        return rec

    def mark_executed(self, call_id: str | None) -> None:
        for rec in reversed(self.log):
            if rec["allowed"] and not rec["executed"] and (call_id is None or rec["id"] in (None, call_id)):
                rec["executed"] = True
                return
