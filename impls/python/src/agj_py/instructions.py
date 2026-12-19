"""🐍📜 agj_py.instructions — AGENTS.md / GEMINI.md as standing instructions (agy parity)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

FILES = ("AGENTS.md", "GEMINI.md")
MAX_BYTES = 64 * 1024


@dataclass
class Loaded:
    files: list[str]
    text: str


def load(workspace: str | Path) -> Loaded:
    ws = Path(workspace)
    files = [name for name in FILES if (ws / name).is_file()]
    blocks = [
        f"## Standing instructions from {name} (always follow them)\n\n{(ws / name).read_text(encoding='utf-8', errors='replace')[:MAX_BYTES].strip()}"
        for name in files
    ]
    return Loaded(files, "\n\n".join(blocks))
