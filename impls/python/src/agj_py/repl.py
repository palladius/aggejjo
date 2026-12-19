"""🐍⌨️ agj_py.repl — prompt first (< 1 s, dealbreaker), heavy SDK boot in background."""

from __future__ import annotations

import os
import subprocess
import sys
import time

from agj_py import __version__
from agj_py.backend import Mock, Sdk
from agj_py.gate import Gate
from agj_py import instructions

PROMPT = "🐍 agj-py ❯ "  # evals look for "❯" on a PTY to measure time-to-first-prompt
HELP = """Slash commands:
  /gate <cmd> [p=0.42]  dry-run the Jev gate (light, rule, decision, latency)
  /status               backend status and startup timings
  /grants               "Always allow" grants of this session
  /help                 this help
  /quit                 bye (also Ctrl-D)
Anything else is sent to the agent (Antigravity Python SDK, or the mock backend)."""


def _tracked(path: str) -> bool:
    return subprocess.run(["git", "ls-files", "--error-unmatch", path], capture_output=True).returncode == 0


def run(t0: float, mock: bool = False) -> int:
    gate = Gate(tracked=_tracked)
    ins = instructions.load(os.getcwd())
    backend = Mock() if mock else Sdk(os.getcwd(), ins.text)
    ready_ms = round((time.monotonic() - t0) * 1000)
    print(f"🐍🚦 Aggejjo agj-py v{__version__}  ⚡ ready in {ready_ms} ms  (/help, /quit)")
    if ins.files:
        print(f"   📜 standing instructions: {', '.join(ins.files)}")
    sys.stdout.flush()
    if isinstance(backend, Sdk):
        backend.boot_async()
    try:
        import readline  # noqa: F401  (line editing + history, cheap)
    except ImportError:
        pass
    while True:
        try:
            line = input(PROMPT).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line in ("/quit", "/exit", "/q"):
            break
        if line == "/help":
            print(HELP)
        elif line == "/status":
            print(f"   ⚡ prompt ready in {ready_ms} ms (budget 1000 ms)\n   {backend.status}")
            print(f"   📜 instructions: {', '.join(ins.files) or '(no AGENTS.md / GEMINI.md here)'}")
        elif line == "/grants":
            print("\n".join(gate.grants) or "(no grants yet)")
        elif line.startswith("/gate "):
            arg = line[6:]
            p_safe = None
            if " p=" in arg:
                arg, p = arg.rsplit(" p=", 1)
                p_safe = float(p)
            d = gate.evaluate("run_command", command=arg, p_safe=p_safe)
            print(f"   {d}  -> {d.decision}  ({d.latency_ms} ms)")
        elif line.startswith("/"):
            print(f"🤷 unknown command {line.split()[0]}, try /help")
        else:
            try:
                backend.ask(line, lambda s: (sys.stdout.write(s), sys.stdout.flush()))
                print()
            except Exception as e:  # noqa: BLE001
                print(f"💥 {type(e).__name__}: {e}")
    print("👋 ciao!")
    return 0
