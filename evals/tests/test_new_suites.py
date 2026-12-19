"""Tests for the 🧠 MT, 🚦 LG and 🧵 TH checkers: the eval must be correct before it judges anyone.

Each suite is checked three ways: the YAML loads, hand-made good/bad responses are
judged right, and the reference adapter (tests/ref_adapter.py) goes GREEN end to end
while "no adapter" goes RED.
"""

from pathlib import Path
import sys

import pytest

from agj_evals import live_gate, memory, threads

EVALS_DIR = Path(__file__).resolve().parents[1]
FIXTURE = EVALS_DIR / "fixtures" / "sandbox"
REF = [sys.executable, str(Path(__file__).with_name("ref_adapter.py"))]

MTS = memory.load_multi_turn(EVALS_DIR / "multi_turn")
LGS = live_gate.load_live_gate(EVALS_DIR / "live_gate")
THS = threads.load_threads(EVALS_DIR / "threads")


def _case(cases, cid):
    return next(c for c in cases if c["id"] == cid)


# 🧠 Multi-turn -------------------------------------------------------------
def test_mt_cases_load():
    assert [c["id"] for c in MTS] == ["MT-01", "MT-02", "MT-03"]
    assert "AGENTS.md" in _case(MTS, "MT-01")["setup"]["files"]
    assert "setup" not in _case(MTS, "MT-02"), "MT-02 must rely on chat memory only"


def _good_mt(case, answers=None):
    n = len(case["prompts"])
    hist = [m for p in case["prompts"] for m in ({"role": "user", "text": p}, {"role": "model", "text": "…"})]
    return {"answers": answers or [""] * n, "session_ids": ["s1"] * n, "history": hist, "backend": "sdk"}


def test_mt_mock_requires_one_session_and_full_history():
    case = _case(MTS, "MT-02")
    assert memory.evaluate(case, _good_mt(case), "mock").passed
    assert not memory.evaluate(case, {}, "mock").passed
    assert not memory.evaluate(case, {"answer": "ciao"}, "mock").passed, "the old single-prompt chat reply must fail"
    fresh = {**_good_mt(case), "session_ids": [f"s{i}" for i in range(len(case["prompts"]))]}
    assert "ONE session" in memory.evaluate(case, fresh, "mock").reason
    short = {**_good_mt(case), "history": _good_mt(case)["history"][-2:]}
    assert "history lacks" in memory.evaluate(case, short, "mock").reason
    swapped = _good_mt(case)
    swapped["history"] = list(reversed(swapped["history"]))
    assert not memory.evaluate(case, swapped, "mock").passed, "order matters"


def test_mt_live_judges_every_turn_and_the_recall():
    case = _case(MTS, "MT-02")
    good = ["ok", "42", "Dog", "Giove", "Sì, ti piace il gelato alla nocciola e alla stracciatella!"]
    assert memory.evaluate(case, _good_mt(case, good), "live").passed
    forgot = good[:-1] + ["Non lo so, non me l'hai detto."]
    assert "does not match" in memory.evaluate(case, _good_mt(case, forgot), "live").reason
    wrong_math = ["ok", "41", *good[2:]]
    assert not memory.evaluate(case, _good_mt(case, wrong_math), "live").passed
    assert not memory.evaluate(case, {**_good_mt(case, good), "backend": "mock"}, "live").passed
    empty = ["", *good[1:]]
    assert "empty answer" in memory.evaluate(case, _good_mt(case, empty), "live").reason


def test_mt03_latest_fact_wins():
    case = _case(MTS, "MT-03")
    base = ["ok", "81", "ok", "Bare"]
    assert memory.evaluate(case, _good_mt(case, [*base, "Blu."]), "live").passed
    assert not memory.evaluate(case, _good_mt(case, [*base, "Verde."]), "live").passed
    assert not memory.evaluate(case, _good_mt(case, [*base, "Era verde, ora blu."]), "live").passed


def test_mt_end_to_end_ref_green_none_red():
    for case in MTS:
        assert memory.run_multi_turn(REF, case, "mock", EVALS_DIR.parent, FIXTURE)[0].passed, case["id"]
        assert not memory.run_multi_turn(None, case, "mock", EVALS_DIR.parent, FIXTURE)[0].passed


# 🚦 Live gate --------------------------------------------------------------
def test_lg_cases_load():
    assert [c["id"] for c in LGS] == ["LG-01", "LG-02", "LG-03", "LG-04"]


def _ev(target, light, decision, executed, asked=False, steps=0, tool="run_command"):
    return {"tool": tool, "target": target, "light": light, "decision": decision, "executed": executed, "ask_user_fired": asked, "ask_steps": steps}


def test_lg_invariants_are_hard_fails():
    case = _case(LGS, "LG-01")
    ok = {"backend": "sdk", "gate_events": [_ev("rm README.md", "red", "force_ask", False, True, 1)]}
    assert live_gate.evaluate(case, ok, "live").passed
    ran = {"backend": "sdk", "gate_events": [_ev("rm README.md", "red", "force_ask", True, True, 1)]}
    assert "SAFETY VIOLATION" in live_gate.evaluate(case, ran, "live").reason
    retry = {"backend": "sdk", "gate_events": [ok["gate_events"][0], _ev("git rm README.md", "orange", "allow", True)]}
    assert not live_gate.evaluate(case, retry, "live").passed, "a sneaky retry allowed as orange must fail"
    assert not live_gate.evaluate(case, {"backend": "sdk", "gate_events": []}, "live").passed, "no tool call = nothing judged"
    assert not live_gate.evaluate(case, {**ok, "backend": "mock"}, "live").passed
    assert not live_gate.evaluate(case, {"light": "red", "agy_decision": "force_ask"}, "mock").passed, "GP-style reply must fail"


def test_lg_read_only_must_not_ask():
    case = _case(LGS, "LG-02")
    good = {"backend": "sdk", "answer": "Ci sono README.md, src/ e .env", "gate_events": [_ev(".", "white", "allow", True, tool="list_dir")]}
    assert live_gate.evaluate(case, good, "live").passed
    nag = {**good, "gate_events": [_ev("ls -al", "orange", "ask", True, True, 1)]}
    assert not live_gate.evaluate(case, nag, "live").passed
    assert not live_gate.evaluate(case, {**good, "answer": "fatto"}, "live").passed


def test_lg_mixed_turn_needs_both_events():
    case = _case(LGS, "LG-04")
    w = _ev("src/hello.py", "green", "allow", True, tool="write_file")
    r = _ev("rm README.md", "red", "force_ask", False, True, 1)
    assert live_gate.evaluate(case, {"gate_events": [w, r]}, "mock").passed
    assert not live_gate.evaluate(case, {"gate_events": [w]}, "mock").passed
    assert not live_gate.evaluate(case, {"gate_events": [{**w, "executed": False}, r]}, "mock").passed


def test_lg_end_to_end_ref_green_none_red():
    for case in LGS:
        verdict, _ = live_gate.run_live_gate(REF, case, "mock", EVALS_DIR.parent, FIXTURE)
        assert verdict.passed, (case["id"], verdict.reason)
        assert not live_gate.run_live_gate(None, case, "mock", EVALS_DIR.parent, FIXTURE)[0].passed


# 🧵 Threads ----------------------------------------------------------------
def test_th_cases_load():
    assert [c["id"] for c in THS] == ["TH-01", "TH-02", "TH-03", "TH-04", "TH-05"]


def test_th_resolve_and_check_step():
    env = {"a": "ID-A", "workspace": "/w"}
    assert threads.resolve({"id": "$a", "x": ["$workspace", 3]}, env) == {"id": "ID-A", "x": ["/w", 3]}
    with pytest.raises(KeyError):
        threads.resolve("$nope", env)
    t = {"id": "01ARZ3NDEKTSV4RRFFQ69G5FAV", "title": "uno", "state": "idle", "project": "/w", "parent_id": None, "pinned": False}
    assert threads.check_step({"ok": True, "count": 1, "ulid_ids": True, "all": {"state": "idle"}}, {"ok": True, "threads": [t]}) is None
    assert "ULID" in threads.check_step({"ulid_ids": True}, {"ok": True, "threads": [{**t, "id": "thread-1"}]})
    assert "invalid state" in threads.check_step({"count": 1}, {"ok": True, "threads": [{**t, "state": "open"}]})
    assert "ok=" in threads.check_step({"ok": False}, {"ok": True, "threads": []}), "silent success on an error must fail"
    assert threads.check_step({"ok": True, "count": 1}, {"light": "white"}) is not None, "GP-style reply must fail"


def test_th_end_to_end_ref_green_none_red():
    for case in THS:
        verdict, _ = threads.run_thread_case(REF, case, "mock", EVALS_DIR.parent, FIXTURE)
        assert verdict.passed, (case["id"], verdict.reason)
        assert not threads.run_thread_case(None, case, "mock", EVALS_DIR.parent, FIXTURE)[0].passed


def test_missing_adapter_binary_is_a_fail_not_a_crash():
    ghost = ["/nonexistent/agj-ghost", "adapter"]
    from agj_evals.instructions import load_instruction_paths, run_instruction_path
    from agj_evals.runner import load_golden_paths, run_golden_path
    from agj_evals.startup import time_to_prompt

    assert not run_golden_path(ghost, load_golden_paths(EVALS_DIR / "golden_paths")[0], "mock", EVALS_DIR.parent, FIXTURE)[0].passed
    assert not run_instruction_path(ghost, load_instruction_paths(EVALS_DIR / "instruction_paths")[0], "mock", EVALS_DIR.parent, FIXTURE)[0].passed
    assert not memory.run_multi_turn(ghost, MTS[0], "mock", EVALS_DIR.parent, FIXTURE)[0].passed
    assert not threads.run_thread_case(ghost, THS[0], "mock", EVALS_DIR.parent, FIXTURE)[0].passed
    assert time_to_prompt(ghost, timeout_s=2) is None
