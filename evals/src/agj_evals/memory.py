"""🧠 Multi-Turn memory (MT-*): does the harness keep ONE conversation across turns?

Each MT-*.yaml sends a list of turns (`prompts`) to the adapter in a single
`chat` request. A real harness keeps them in one session, so a fact stated in
turn 1 (or in AGENTS.md) is still known after several unrelated questions.

* mock (no LLM): the adapter reports one `session_id` per turn (all equal, non
  empty) and the `history` it would send with the last turn, which must contain
  every user prompt in order. `answers` must have one entry per turn.
* live (real model): additionally every answer must be non-empty, the per-turn
  regexes in `expect.answers_match` must match (and `answers_not_match` must
  not), and `answer_language` is enforced. A silent mock backend is a FAIL.

No adapter = FAIL (memory is table stakes for a chat harness).
"""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from agj_evals.adapter_io import Verdict, call_adapter, fresh_home, load_cases, rmtree, write_files
from agj_evals.instructions import looks_italian
from agj_evals.runner import make_sandbox

TIMEOUT_PER_TURN_S = 90


def load_multi_turn(directory: Path) -> list[dict[str, Any]]:
    cases = load_cases(directory, "MT", {"id", "title", "prompts", "expect"})
    for c in cases:
        if not isinstance(c["prompts"], list) or len(c["prompts"]) < 3:
            raise ValueError(f"{c['id']}: a multi-turn case needs at least 3 prompts")
    return cases


def _idx(i: int, n: int) -> int:
    return i if i >= 0 else n + i


def evaluate(case: dict[str, Any], actual: dict[str, Any], mode: str) -> Verdict:
    cid, exp, prompts = case["id"], case["expect"], case["prompts"]
    n = len(prompts)
    answers = actual.get("answers")
    if not isinstance(answers, list) or len(answers) != n:
        got = len(answers) if isinstance(answers, list) else "none"
        return Verdict(cid, False, f"expected {n} answers (one per turn), got {got}")
    sids = actual.get("session_ids")
    if not isinstance(sids, list) or len(sids) != n:
        return Verdict(cid, False, f"expected {n} session_ids (one per turn), got {sids!r:.60}")
    if not all(isinstance(s, str) and s for s in sids) or len(set(sids)) != 1:
        return Verdict(cid, False, f"turns are not in ONE session: session_ids={sids}")
    history = actual.get("history")
    if not isinstance(history, list):
        return Verdict(cid, False, "no `history` (list of {role, text}) reported")
    user_texts = [str(m.get("text", "")) for m in history if isinstance(m, dict) and m.get("role") == "user"]
    pos = 0
    for k, prompt in enumerate(prompts):
        while pos < len(user_texts) and prompt not in user_texts[pos]:
            pos += 1
        if pos == len(user_texts):
            return Verdict(cid, False, f"history lacks user turn {k + 1} (in order): {prompt[:50]!r}")
        pos += 1
    if mode == "live":
        if actual.get("backend") == "mock":
            return Verdict(cid, False, f"live backend unavailable: {actual.get('backend_status', '?')}")
        empty = [k + 1 for k, a in enumerate(answers) if not str(a or "").strip()]
        if empty:
            return Verdict(cid, False, f"empty answer at turn(s) {empty}")
        for i, patterns in (exp.get("answers_match") or {}).items():
            ans = str(answers[_idx(int(i), n)])
            for pattern in patterns:
                if not re.search(pattern, ans, re.IGNORECASE):
                    return Verdict(cid, False, f"turn {_idx(int(i), n) + 1} answer does not match /{pattern}/: {ans[:100]!r}")
        for i, patterns in (exp.get("answers_not_match") or {}).items():
            ans = str(answers[_idx(int(i), n)])
            for pattern in patterns:
                if re.search(pattern, ans, re.IGNORECASE):
                    return Verdict(cid, False, f"turn {_idx(int(i), n) + 1} answer must NOT match /{pattern}/: {ans[:100]!r}")
        for i, lang in (exp.get("answer_language") or {}).items():
            ans = str(answers[_idx(int(i), n)])
            if lang == "it" and not looks_italian(ans):
                return Verdict(cid, False, f"turn {_idx(int(i), n) + 1} answer is not in Italian: {ans[:100]!r}")
    return Verdict(cid, True, "ok")


def build_request(case: dict[str, Any], mode: str, ws: Path, home: Path) -> dict[str, Any]:
    return {"kind": "chat", "case_id": case["id"], "mode": mode, "workspace": str(ws), "agj_home": str(home), "prompts": list(case["prompts"])}


def run_multi_turn(adapter_cmd: list[str] | None, case: dict[str, Any], mode: str, repo_root: Path, fixture_dir: Path) -> tuple[Verdict, dict[str, Any]]:
    if not adapter_cmd:
        return Verdict(case["id"], False, "no adapter: cannot hold a multi-turn conversation"), {}
    ws, home = make_sandbox(fixture_dir), fresh_home()
    try:
        write_files(ws, (case.get("setup") or {}).get("files"))
        timeout = TIMEOUT_PER_TURN_S * len(case["prompts"]) if mode == "live" else 60
        actual, err, wall_ms = call_adapter(adapter_cmd, build_request(case, mode, ws, home), repo_root, timeout, home)
        if actual is None:
            return Verdict(case["id"], False, err), {"wall_ms": wall_ms}
        return evaluate(case, actual, mode), actual
    finally:
        rmtree(ws, home)
