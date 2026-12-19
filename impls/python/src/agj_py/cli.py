"""🐍🚦 agj-py — Aggejjo in Python on the official Google Antigravity SDK.

Usage:
  agj-py                 interactive REPL (prompt in < 1 s, SDK boots in background)
  agj-py --mock          REPL with the offline mock backend
  agj-py gate "<cmd>" [--p-safe 0.42] [--json]   dry-run the gate
  agj-py threads ls|new|archive|restore|switch|pin|rename|msg|inbox [--json]   programmable threads
         (new: [-n 3] [--title T] [--parent ID]; msg: <id> <text> [--from ID])
  agj-py grants ls|add|rm [<grant>] [--global] [--kind allow|ask|deny]   agy-syntax grants
  agj-py import agy [--dry-run] [--allow] [--json]   read-only import of agy grants/hooks/MCP/skills
  agj-py adapter         eval adapter: request JSON on stdin -> ATIF JSON on stdout
  agj-py --version | --help | --ai-help
"""

from __future__ import annotations

import time

T0 = time.monotonic()  # ⚡ startup clock (the interpreter itself is measured by the PTY eval)

import json  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402

from agj_py import __version__  # noqa: E402

LIGHT_TO_DECISION = {"white": "allow", "green": "allow", "yellow": "allow", "orange": "ask", "red": "force_ask", "blocked": "deny"}
AI_HELP = """# agj-py (AI help)
- Python contender of palladius/aggejjo (`impls/python/`), built on `google-antigravity`.
- For agents: `agj-py gate "<cmd>" --p-safe 0.9 --json` (pure decision) and `agj-py adapter < request.json`.
  Never drive the REPL from an agent.
- Startup budget: prompt in < 1000 ms (`just eval-startup`); the SDK is imported in a background thread.
- Commands: chat (REPL, multi-turn, gated tool calls), gate, threads, grants, import agy, adapter. Daemon: TODO.
- Threads/grants live under ~/.agj (override with AGJ_HOME): state.db, config/config.json, config/projects/*.json.
- Non-TTY never prompts: 🟠/🔴 tool calls are denied (gate exit code 4)."""


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    first = args[0] if args else ""
    if first in ("--version", "-v"):
        print(f"agj-py {__version__}")
    elif first == "--ai-help":
        print(AI_HELP)
    elif first in ("--help", "-h"):
        print(__doc__ + "\nSee also: --ai-help")
    elif first == "adapter":
        from agj_py import adapter

        return adapter.run()
    elif first == "threads":
        from agj_py.manage import threads_cmd

        return threads_cmd(args[1:])
    elif first == "grants":
        from agj_py.manage import grants_cmd

        return grants_cmd(args[1:])
    elif first == "import":
        from agj_py import agy_import

        return agy_import.run(args[1:], interactive=sys.stdin.isatty())
    elif first == "gate":
        from agj_py.gate import Gate

        p_safe = float(args[args.index("--p-safe") + 1]) if "--p-safe" in args else None
        skip = {"--json", "--p-safe", args[args.index("--p-safe") + 1] if "--p-safe" in args else None}
        cmd = " ".join(a for a in args[1:] if a not in skip)
        d = Gate().evaluate("run_command", command=cmd, p_safe=p_safe)
        print(json.dumps(d.as_dict()) if "--json" in args else f"{d}  -> {d.decision}  ({d.latency_ms} ms)")
        return {"allow": 0, "ask": 4, "force_ask": 4, "deny": 5}[d.decision]
    else:
        from agj_py import repl

        code = repl.run(T0, mock="--mock" in args or os.environ.get("AGJ_MOCK") == "1")
        sys.stdout.flush()
        os._exit(code)  # do not block on the SDK's background asyncio thread / harness
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
