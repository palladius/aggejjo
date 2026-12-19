"""⚡ DEALBREAKER: agj-py prompt on screen in < 1000 ms, every run (real backend, PTY)."""

import os
import pty
import select
import sys
import time
from pathlib import Path

BIN = str(Path(sys.executable).with_name("agj-py"))


def time_to_prompt() -> float:
    t0 = time.monotonic()
    pid, fd = pty.fork()
    if pid == 0:
        os.execv(BIN, [BIN])
    buf = b""
    try:
        while "❯".encode() not in buf:
            if not select.select([fd], [], [], 5)[0]:
                return float("inf")
            buf += os.read(fd, 4096)
        return (time.monotonic() - t0) * 1000
    finally:
        os.kill(pid, 15)
        os.waitpid(pid, 0)
        os.close(fd)


def test_time_to_first_prompt_under_one_second():
    runs = [round(time_to_prompt()) for _ in range(3)]
    print(f"\n   ⚡ agj-py time-to-first-prompt: {runs} ms (budget 1000 ms)")
    assert max(runs) < 1000, f"DEALBREAKER: {max(runs)} ms"
