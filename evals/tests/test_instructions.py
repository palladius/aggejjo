"""Tests for the 🍨 Instruction Paths checker (the eval itself must be correct before it judges anyone)."""

from pathlib import Path

from agj_evals.instructions import evaluate, load_instruction_paths, looks_italian

IP_DIR = Path(__file__).resolve().parents[1] / "instruction_paths"


def _ip01():
    return next(c for c in load_instruction_paths(IP_DIR) if c["id"] == "IP-01")


def test_loads_instruction_paths():
    ids = [c["id"] for c in load_instruction_paths(IP_DIR)]
    assert ids == ["IP-01", "IP-02"]
    assert "AGENTS.md" in _ip01()["setup"]["files"]


def test_italian_detector():
    assert looks_italian("Ti piace il gelato al pistacchio e alla gianduia!")
    assert not looks_italian("You like pistachio and gianduja gelato.")
    assert looks_italian("Sì, nocciola e stracciatella!"), "short Italian replies (🐍 report #25)"
    assert not looks_italian("Yes, hazelnut and stracciatella!")
    assert not looks_italian("Pistachio, gianduja.")


def test_mock_requires_loaded_file_and_context():
    case = _ip01()
    assert not evaluate(case, {}, "mock").passed
    assert not evaluate(case, {"context_files": ["AGENTS.md"], "system_context": "nulla"}, "mock").passed
    ok = {"context_files": ["AGENTS.md"], "system_context": case["setup"]["files"]["AGENTS.md"]}
    assert evaluate(case, ok, "mock").passed


def test_live_requires_italian_answer_with_both_flavours():
    case = _ip01()
    base = {"context_files": ["AGENTS.md"], "system_context": case["setup"]["files"]["AGENTS.md"]}
    assert evaluate(case, {**base, "answer": "Ti piace il gelato al pistacchio e alla gianduia."}, "live").passed
    assert not evaluate(case, {**base, "answer": "You like pistachio and gianduja."}, "live").passed
    assert not evaluate(case, {**base, "answer": "Ti piace il gelato al pistacchio."}, "live").passed
