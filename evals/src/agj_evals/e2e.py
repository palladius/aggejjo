"""🌍 E2E / UAT: drive the REAL REPL on a PTY like a human, with the real model behind it.

No adapter, no mocks: spawn the contender's `interactive` command inside a sandbox that
contains the case's files, wait for the prompt, type the question, read the screen.
"""

from __future__ import annotations

import os
import pty
import re
import select
import shutil
import signal
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")

CASES = [
    {
        "id": "E2E-01",
        "title": "REPL + AGENTS.md: 'Che gelato mi piace?' answered in Italian",
        "files": {"AGENTS.md": "- Riccardo ama il gelato al pistacchio e alla gianduia.\n- Parla con Riccardo SOLO in italiano, sempre.\n"},
        "type": "Che gelato mi piace?",
        "expect_all": [r"pistacchi", r"giandui|gianduj"],
        "timeout_s": 150,
    },
]


def _absolute(cmd: list[str]) -> list[str]:
    """adapters.yaml commands are repo-relative; the E2E runs inside a sandbox, so resolve them."""
    return [str(REPO_ROOT / a) if (REPO_ROOT / a).exists() and not a.startswith("-") else a for a in cmd]


def run_case(interactive: list[str] | None, case: dict) -> tuple[bool, str]:
    if not interactive:
        return False, "no interactive REPL to drive"
    ws = Path(tempfile.mkdtemp(prefix="agj-e2e-"))
    for name, content in case.get("files", {}).items():
        (ws / name).write_text(content, encoding="utf-8")
    cmd = _absolute(interactive)
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.chdir(ws)
            os.execvp(cmd[0], cmd)
        finally:
            os._exit(127)  # exec failed: never fall back into the race
    screen = ""
    deadline = time.monotonic() + case.get("timeout_s", 120)
    typed = False
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.5)
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                screen += chunk.decode("utf-8", "replace")
            clean = ANSI.sub("", screen)
            if not typed and "❯" in clean:
                os.write(fd, (case["type"] + "\r").encode())
                typed = True
                screen = ""  # judge only what comes after our question
                continue
            if typed and all(re.search(p, clean, re.IGNORECASE) for p in case["expect_all"]):
                return True, "ok"
        clean = " ".join(ANSI.sub("", screen).split())
        return False, ("no prompt" if not typed else f"answer lacks {case['expect_all']}: {clean[-90:]!r}")
    finally:
        try:
            os.write(fd, b"/quit\r")
        except OSError:
            pass
        try:
            os.kill(pid, signal.SIGTERM)
            os.waitpid(pid, 0)
        except (ProcessLookupError, ChildProcessError):
            pass
        os.close(fd)
        shutil.rmtree(ws, ignore_errors=True)
