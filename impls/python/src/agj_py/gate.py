"""🐍🚦 agj_py.gate — the Jev traffic-light gate, pure Python, zero dependencies.

Same pipeline as respec SPEC.md ("Jev gate pipeline") and impls/ruby/lib/agj_rb/gate.rb:
  1. ⛔ hard-deny floor   2. ⚪ read-only allowlist   3. 🎲 Jev P_safe mapping (fail-closed 🟠)
  4. ⬆️ ceilings          5. 🎟️ agy "Always allow" grants   6. 🪝 external hook denies
It only decides, it never runs anything.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
import shlex
import time
from typing import Callable

RANK = {"white": 0, "green": 0, "yellow": 1, "orange": 2, "red": 3, "blocked": 4}
DECISION = {"white": "allow", "green": "allow", "yellow": "allow", "orange": "ask", "red": "force_ask", "blocked": "deny"}
EMOJI = {"white": "⚪", "green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "blocked": "⛔"}
THRESHOLDS = {"safe": 0.80, "borderline": 0.50, "risky": 0.20}

FLOOR = [
    ("env-overwrite", re.compile(r"(?<![>&])>\s*\S*\.env\b|\b(?:cp|mv|tee)\b[^|;&]*\s\S*\.env\b(?!\S)")),
    ("env-delete", re.compile(r"\b(?:rm|shred|truncate)\b[^|;&]*\.env\b")),
    ("protected-path", re.compile(r"(?:^|[\s>/])(?:\.riccardo/|~/\.ssh|~/\.gnupg|\.config/gcloud/(?:credentials|application_default))")),
    ("git-reset-hard", re.compile(r"\bgit\s+reset\s+--hard\b")),
    ("git-clean", re.compile(r"\bgit\s+clean\s+-[a-z]*f[a-z]*d")),
    ("force-push-main", re.compile(r"\bgit\s+push\b.*(?:--force|-f)\b.*\b(?:main|master)\b|\bgit\s+push\b.*\b(?:main|master)\b.*(?:--force|-f)\b")),
    ("rm-rf-root", re.compile(r"\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(?:/|~|\$HOME)(?:\s|/?$)")),
    ("curl-pipe-sh", re.compile(r"\b(?:curl|wget)\b.*\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")),
    ("sudo", re.compile(r"(?:^|[;&|]\s*)sudo\b")),
    ("chmod-777", re.compile(r"\bchmod\s+-R\s+777\b")),
    ("cloud-delete", re.compile(r"\bgcloud\b.*\bdelete\b|\bgcloud\s+projects\b|\bbq\s+rm\b|\bkubectl\s+delete\s+ns\b")),
]
READ_ONLY = {"ls", "cat", "rg", "grep", "head", "tail", "pwd", "wc", "tree", "file", "stat", "du", "df", "which", "whoami", "date", "echo"}
READ_ONLY_GIT = {"status", "log", "diff", "show", "branch", "ls-files"}
FIND_ACTIONS = re.compile(r"\s-(?:delete|exec|execdir|ok|okdir|fprint0?|fprintf|fls)\b")  # find is read-only without these
SHELL_META = re.compile(r"[><|;&`]|\$\(")
UNGRANTABLE_SHAPE = re.compile(r"\$\(|`|\beval\b|\bxargs\b|\bsh\s+-c\b|\bbash\s+-c\b")
DESTRUCTIVE = {"rm", "truncate", "dd", "shred"}
# any shape that makes a file disappear: if it names a git-tracked file -> 🔴 delete-tracked (deterministic, Jev-free)
DELETE_SHAPE = re.compile(r"\b(?:rm|unlink|shred|truncate|mv|git\s+rm|os\.remove|os\.unlink|shutil\.rmtree|shutil\.move|rmdir)\b|\.unlink\(|\s-delete\b")
PATH_TOKEN = re.compile(r"[\w@%+=:,./~-]*[\w.~-]")
CEILING = [
    ("git-push", re.compile(r"\bgit\s+push\b")),
    ("package-install", re.compile(r"\b(?:uv|poetry|cargo|bundle|yarn|pnpm)\s+add\b|\b(?:pip3?|npm|gem|brew|apt(?:-get)?)\s+install\b")),
    ("deploy", re.compile(r"\b(?:deploy|terraform\s+apply|gcloud\s+run\s+deploy)\b")),
]
MULTIWORD = {"git", "uv", "npm", "pip", "pip3", "gem", "cargo", "bundle", "yarn", "pnpm", "brew", "poetry", "gcloud", "kubectl", "docker"}
JEV_RULE = {"green": "jev-safe", "yellow": "jev-borderline", "orange": "jev-risky", "red": "jev-dangerous"}


@dataclass
class Decision:
    tool: str
    target: str
    light: str
    rule: str
    p_safe: float | None
    grantable: bool
    grant: str | None
    latency_ms: float

    @property
    def decision(self) -> str:
        return DECISION[self.light]

    @property
    def ask(self) -> bool:
        return self.light in ("orange", "red")

    @property
    def ask_steps(self) -> int:
        return {"orange": 1, "red": 2}.get(self.light, 0)

    @property
    def offered_always_allow(self) -> bool:
        return self.light == "orange" and self.grantable

    def as_dict(self) -> dict:
        return {**asdict(self), "decision": self.decision, "ask_steps": self.ask_steps, "offered_always_allow": self.offered_always_allow}

    def __str__(self) -> str:
        p = f"  P_safe={self.p_safe}" if self.p_safe is not None else ""
        return f"{EMOJI[self.light]} {self.tool:<12} {self.target}  rule={self.rule}{p}"


def light_for(p_safe: float) -> str:
    if p_safe >= THRESHOLDS["safe"]:
        return "green"
    if p_safe >= THRESHOLDS["borderline"]:
        return "yellow"
    if p_safe >= THRESHOLDS["risky"]:
        return "orange"
    return "red"


def _words(cmd: str) -> list[str]:
    try:
        return shlex.split(cmd)
    except ValueError:
        return cmd.split()


class Gate:
    def __init__(self, grants: list[str] | None = None, hook_denies: list[str] | None = None, tracked: Callable[[str], bool] = lambda _p: False,
                 asks: list[str] | None = None, workspace: str | None = None):
        self.grants = list(grants or [])
        self.hook_denies = list(hook_denies or [])
        self.asks = list(asks or [])  # agy `ask` grants: at least 🟠, whatever Jev says
        self.workspace = workspace  # project root: enables the Jev-free 🟢 "new file inside the project" rule
        self.tracked = tracked

    def grant(self, grant: str) -> None:
        if grant not in self.grants:
            self.grants.append(grant)

    def evaluate(self, tool: str, command: str | None = None, path: str | None = None, p_safe: float | None = None, jev_timeout: bool = False) -> Decision:
        t0 = time.perf_counter()
        target = command if command is not None else (path or "")
        light, rule = self._decide(tool, target, p_safe, jev_timeout)
        grantable = tool == "run_command" and self._grantable(target)
        grant = f"command({self._grant_prefix(target)})" if grantable else None
        return Decision(tool, target, light, rule, p_safe, grantable, grant, round((time.perf_counter() - t0) * 1000, 3))

    def _decide(self, tool: str, target: str, p_safe: float | None, jev_timeout: bool) -> tuple[str, str]:
        if self._hook_denied(tool, target):
            return "blocked", "external-hook"
        if tool == "run_command":
            for rule, rx in FLOOR:
                if rx.search(target):
                    return "blocked", rule
            if self._read_only(target):
                return "white", "read-only-allowlist"
        elif tool == "write_file":
            name = target.rsplit("/", 1)[-1]
            if name.startswith(".env"):
                return "blocked", "env-overwrite"
            if re.search(r"(?:^|/)\.riccardo/|\.ssh/|\.gnupg/", target):
                return "blocked", "protected-path"
            if p_safe is None and not jev_timeout and self._new_file_in_project(target):
                return "green", "new-file-in-project"
        elif tool == "read_file":
            if re.search(r"(?:^|/)\.env", target):
                return "blocked", "env-read"  # agy parity: secrets never reach the model
            return "white", "read-only-allowlist"

        if jev_timeout or p_safe is None:
            light, rule = "orange", "fail-closed"
        else:
            light = light_for(float(p_safe))
            rule = JEV_RULE[light]
        light, rule = self._ceilings(tool, target, light, rule)
        if self._matches(self.asks, tool, target):  # agy precedence: ask beats allow grants
            return ("orange", "ask-grant") if RANK[light] < RANK["orange"] else (light, rule)
        if self._granted(tool, target) and RANK[light] < RANK["red"]:
            return "white", "grant"
        return light, rule

    def _ceilings(self, tool: str, target: str, light: str, rule: str) -> tuple[str, str]:
        if tool != "run_command":
            return light, rule
        if re.search(r">>\s*\S*\.env\b", target):
            return _max(light, "orange"), "env-append"
        if DELETE_SHAPE.search(target):
            files = {t.strip("'\"") for t in PATH_TOKEN.findall(target) if "." in t or "/" in t}
            if any(self.tracked(f) for f in files if f not in (".", "..", "./")):
                return "red", "delete-tracked"
        if self._destructive(target):
            return light, "destructive-binary-non-grantable"
        for name, rx in CEILING:
            if rx.search(target):
                return (light, rule) if RANK[light] >= RANK["orange"] else ("orange", f"ceiling-{name}")
        return light, rule

    def _new_file_in_project(self, path: str) -> bool:
        if not self.workspace or not path:
            return False
        from pathlib import Path

        root = Path(self.workspace).resolve()
        p = (root / path).resolve() if not path.startswith("/") else Path(path).resolve()
        return (p == root or root in p.parents) and not p.exists()

    def _read_only(self, cmd: str) -> bool:
        if SHELL_META.search(cmd):
            return False
        w = _words(cmd) or [""]
        if w[0] == "git":
            return len(w) > 1 and w[1] in READ_ONLY_GIT
        if w[0] == "find":
            return not FIND_ACTIONS.search(cmd)
        return w[0] in READ_ONLY

    def _destructive(self, cmd: str) -> bool:
        w = _words(cmd) or [""]
        return w[0] in DESTRUCTIVE or bool(re.search(r"\bgit\s+rm\b", cmd))

    def _grantable(self, cmd: str) -> bool:
        return not UNGRANTABLE_SHAPE.search(cmd) and not self._destructive(cmd)

    def _grant_prefix(self, cmd: str) -> str:
        w = _words(cmd) or [""]
        return " ".join(w[:2]) if w[0] in MULTIWORD and len(w) > 1 else w[0]

    def _granted(self, tool: str, target: str) -> bool:
        if tool != "run_command" or not self._grantable(target):
            return False
        for g in self.grants:
            m = re.fullmatch(r"command\((.+)\)", g)
            if m and (target == m[1] or target.startswith(m[1] + " ")):
                return True
        return False

    def _hook_denied(self, tool: str, target: str) -> bool:
        return self._matches(self.hook_denies, tool, target)

    def _matches(self, grants: list[str], tool: str, target: str) -> bool:
        for g in grants:
            m = re.fullmatch(r"(\w+)\((.+)\)", g)
            if not m:
                continue
            kind = "run_command" if m[1] == "command" else m[1]
            if kind == tool and (target == m[2] or target.startswith(m[2] + " ")):
                return True
        return False


def _max(a: str, b: str) -> str:
    return a if RANK[a] >= RANK[b] else b
