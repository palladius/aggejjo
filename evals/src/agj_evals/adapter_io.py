"""Shared plumbing for the adapter-driven suites (🧠 MT, 🚦 LG, 🧵 TH).

One place that spawns an adapter, feeds it a JSON request, and turns every way it
can go wrong (no adapter, crash, non-JSON, timeout) into a short human reason.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any

import yaml


@dataclass(frozen=True)
class Verdict:
    case_id: str
    passed: bool
    reason: str


def load_cases(directory: Path, prefix: str, required: set[str]) -> list[dict[str, Any]]:
    """Load `<prefix>-*.yaml` from directory, validating the required top-level keys."""
    cases = []
    for path in sorted(directory.glob(f"{prefix}-*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not required <= data.keys():
            raise ValueError(f"Invalid {prefix} YAML (needs {sorted(required)}): {path}")
        cases.append(data)
    return sorted(cases, key=lambda c: c["id"])


def write_files(ws: Path, files: dict[str, str] | None) -> None:
    for name, content in (files or {}).items():
        p = ws / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")


def fresh_home() -> Path:
    """An isolated AGJ_HOME so evals never read or write the real ~/.agj."""
    return Path(tempfile.mkdtemp(prefix="agj-home-"))


def call_adapter(cmd: list[str], request: dict[str, Any], repo_root: Path, timeout: int, agj_home: Path | None = None) -> tuple[dict[str, Any] | None, str, float]:
    """Run the adapter once. Returns (parsed JSON or None, error reason, wall ms)."""
    env = dict(os.environ)
    if agj_home is not None:
        env["AGJ_HOME"] = str(agj_home)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, input=json.dumps(request), capture_output=True, text=True, cwd=repo_root, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return None, f"adapter timed out after {timeout}s", round((time.monotonic() - t0) * 1000, 1)
    except OSError as e:
        return None, f"adapter could not run: {e}"[:200], 0.0
    wall_ms = round((time.monotonic() - t0) * 1000, 1)
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines() or ["?"]
        err = next((ln for ln in lines if "Error" in ln), lines[-1]).strip()[:160]
        return None, f"adapter exit {proc.returncode}: {err}", wall_ms
    try:
        actual = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, f"adapter did not return JSON: {proc.stdout[:120]!r}", wall_ms
    if not isinstance(actual, dict):
        return None, f"adapter returned {type(actual).__name__}, not an object", wall_ms
    actual["wall_ms"] = wall_ms
    return actual, "", wall_ms


def rmtree(*paths: Path | None) -> None:
    for p in paths:
        if p is not None:
            shutil.rmtree(p, ignore_errors=True)
