"""⚡ Startup dealbreaker: time-to-first-prompt (TTFP) for every contender.

TTFP = wall clock from spawning the REPL on a real PTY to the first "❯" byte on
screen, i.e. how long a human waits before they can type. Every run must stay
under `startup_budget_ms` (default 1000 ms): one slow run disqualifies.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import pty
import select
import signal
import statistics
import time
from pathlib import Path
from typing import Any

import yaml

PROMPT_MARKER = "❯".encode()
REPO_ROOT = Path(__file__).resolve().parents[3]
ADAPTERS_FILE = REPO_ROOT / "evals" / "adapters.yaml"


@dataclass(frozen=True)
class StartupResult:
    impl: str
    runs_ms: list[float]
    budget_ms: int
    status: str  # "pass" | "fail" | "no_prompt" | "skipped"

    @property
    def cold_ms(self) -> float | None:
        return self.runs_ms[0] if self.runs_ms else None

    @property
    def p50_ms(self) -> float | None:
        return statistics.median(self.runs_ms) if self.runs_ms else None

    @property
    def max_ms(self) -> float | None:
        return max(self.runs_ms) if self.runs_ms else None


def load_adapters(path: Path = ADAPTERS_FILE) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def time_to_prompt(cmd: list[str], cwd: Path = REPO_ROOT, timeout_s: float = 5.0) -> float | None:
    """Spawn cmd on a PTY, return ms until the prompt marker appears (None if never)."""
    t0 = time.monotonic()
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            os.chdir(cwd)
            os.execvp(cmd[0], cmd)
        finally:
            os._exit(127)  # exec failed (e.g. binary not built): never fall back into the race
    buf = b""
    try:
        while PROMPT_MARKER not in buf:
            remaining = timeout_s - (time.monotonic() - t0)
            if remaining <= 0:
                return None
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                return None
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk
        return round((time.monotonic() - t0) * 1000, 1)
    finally:
        try:
            os.kill(pid, signal.SIGTERM)
            os.waitpid(pid, 0)
        except (ProcessLookupError, ChildProcessError):
            pass
        os.close(fd)


def measure(impl: str, spec: dict[str, Any], budget_ms: int, runs: int = 5) -> StartupResult:
    cmd = spec.get("interactive")
    if not cmd:
        return StartupResult(impl, [], budget_ms, "skipped")
    samples: list[float] = []
    for _ in range(runs):
        ms = time_to_prompt(cmd)
        if ms is None:
            return StartupResult(impl, samples, budget_ms, "no_prompt")
        samples.append(ms)
    status = "pass" if max(samples) < budget_ms else "fail"
    return StartupResult(impl, samples, budget_ms, status)


def report(results: list[StartupResult], emoji: dict[str, str]) -> str:
    icon = {"pass": "✅", "fail": "❌ DEALBREAKER", "no_prompt": "❌ no prompt", "skipped": "⏭️  not implemented"}
    lines = ["⚡ Startup (time-to-first-prompt on a PTY, budget per run)"]
    for r in sorted(results, key=lambda r: (r.status == "skipped", r.p50_ms or 1e9, r.impl)):
        if r.runs_ms:
            nums = f"cold {r.cold_ms:6.0f} ms  p50 {r.p50_ms:6.0f} ms  max {r.max_ms:6.0f} ms"
        else:
            nums = " " * 44
        lines.append(f"  {emoji.get(r.impl, '?')} {r.impl:<7} {nums}  {icon[r.status]}")
    return "\n".join(lines)
