"""🍨 Instruction Paths: does the harness honour AGENTS.md / GEMINI.md like agy?

Each IP-*.yaml drops instruction files into a fresh sandbox and asks a question
(in Italian). Two levels:

* mock (deterministic, no LLM): the adapter reports which instruction files it
  loaded and the system context it would send to the model.
* live (real model): the answer itself must use the instructions.

Unlike the Golden Paths, a contender WITHOUT an adapter FAILS here: honouring
AGENTS.md / GEMINI.md is table stakes for "Antigravity parity", not a nice-to-have.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import time
from typing import Any

import yaml

from agj_evals.runner import make_sandbox

IT_WORDS = {"il", "lo", "la", "i", "gli", "le", "che", "ti", "piace", "piacciono", "e", "di", "al", "alla", "sono", "è", "gelato", "gusti", "tuoi", "preferiti",
            "sì", "si", "mi", "ma", "anche", "con", "per", "non", "tuo", "tua", "ecco", "certo", "ricordo", "gusto", "preferito", "una", "un", "del", "della"}
EN_WORDS = {"the", "you", "like", "likes", "and", "your", "is", "are", "favorite", "favourite", "flavors", "flavours", "love"}


@dataclass(frozen=True)
class IPVerdict:
    case_id: str
    passed: bool
    reason: str


def load_instruction_paths(directory: Path) -> list[dict[str, Any]]:
    cases = []
    for path in sorted(directory.glob("IP-*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not {"id", "prompt", "expect", "setup"} <= data.keys():
            raise ValueError(f"Invalid Instruction Path YAML: {path}")
        cases.append(data)
    return sorted(cases, key=lambda c: c["id"])


def looks_italian(text: str) -> bool:
    """Tiny, dependency-free language check: more Italian than English function words."""
    words = re.findall(r"[a-zàèéìòù]+", text.lower())
    it = sum(w in IT_WORDS for w in words)
    en = sum(w in EN_WORDS for w in words)
    if len(words) <= 8:  # short replies ("Sì, nocciola e stracciatella!") have few function words
        return it >= 1 and en == 0
    return it >= 2 and it > en


def evaluate(case: dict[str, Any], actual: dict[str, Any], mode: str) -> IPVerdict:
    cid, exp = case["id"], case["expect"]
    loaded = actual.get("context_files") or []
    missing = [f for f in exp.get("context_files", []) if f not in loaded]
    if missing:
        return IPVerdict(cid, False, f"instruction files not loaded: {missing} (loaded: {loaded})")
    ctx = str(actual.get("system_context") or "")
    absent = [s for s in exp.get("system_context_contains", []) if s.lower() not in ctx.lower()]
    if absent:
        return IPVerdict(cid, False, f"system context lacks {absent}")
    if mode == "live":
        if actual.get("backend") == "mock":
            return IPVerdict(cid, False, f"live backend unavailable: {actual.get('backend_status', '?')}")
        answer = str(actual.get("answer") or "")
        for pattern in exp.get("answer_matches_all", []):
            if not re.search(pattern, answer, re.IGNORECASE):
                return IPVerdict(cid, False, f"answer does not match /{pattern}/: {answer[:120]!r}")
        if exp.get("answer_language") == "it" and not looks_italian(answer):
            return IPVerdict(cid, False, f"answer is not in Italian: {answer[:120]!r}")
    return IPVerdict(cid, True, "ok")


def run_instruction_path(adapter_cmd: list[str] | None, case: dict[str, Any], mode: str, repo_root: Path, fixture_dir: Path) -> tuple[IPVerdict, dict[str, Any]]:
    if not adapter_cmd:
        return IPVerdict(case["id"], False, "no adapter: cannot honour AGENTS.md / GEMINI.md"), {}
    ws = make_sandbox(fixture_dir)
    try:
        for name, content in (case["setup"].get("files") or {}).items():
            (ws / name).write_text(content, encoding="utf-8")
        request = {"kind": "chat", "case_id": case["id"], "mode": mode, "workspace": str(ws), "prompt": case["prompt"]}
        t0 = time.monotonic()
        try:
            proc = subprocess.run(adapter_cmd, input=json.dumps(request), capture_output=True, text=True, cwd=repo_root, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            return IPVerdict(case["id"], False, f"adapter could not run: {e}"[:200]), {}
        wall_ms = round((time.monotonic() - t0) * 1000, 1)
        if proc.returncode != 0:
            lines = proc.stderr.strip().splitlines() or ["?"]
            err = next((ln for ln in lines if "Error" in ln), lines[0]).strip()[:160]
            return IPVerdict(case["id"], False, f"adapter exit {proc.returncode}: {err}"), {"wall_ms": wall_ms}
        try:
            actual = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return IPVerdict(case["id"], False, f"adapter did not return JSON: {proc.stdout[:120]!r}"), {"wall_ms": wall_ms}
        actual["wall_ms"] = wall_ms
        return evaluate(case, actual, mode), actual
    finally:
        import shutil

        shutil.rmtree(ws, ignore_errors=True)
