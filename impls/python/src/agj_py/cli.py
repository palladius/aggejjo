"""CLI entry point for agj-py."""

from __future__ import annotations

import sys

LIGHT_TO_DECISION = {
    "white": "allow",
    "green": "allow",
    "yellow": "allow",
    "orange": "ask",
    "red": "force_ask",
    "blocked": "deny",
}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if "--ai-help" in args:
        print("agj-py 0.1.0 | commands: chat, threads, gate, grants, import, daemon")
        return 0
    print("🐍🚦 Aggejjo (agj-py) v0.1.0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
