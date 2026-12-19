"""Tests for the ⚡ startup dealbreaker benchmark (evals/src/agj_evals/startup.py)."""

import sys

from agj_evals import startup


def _fake_repl(delay_s: float) -> list[str]:
    return [sys.executable, "-c", f"import time; time.sleep({delay_s}); print('fake ❯ ', flush=True); time.sleep(5)"]


def test_fast_repl_passes_budget():
    r = startup.measure("fast", {"interactive": _fake_repl(0.05)}, budget_ms=1000, runs=2)
    assert r.status == "pass"
    assert len(r.runs_ms) == 2 and r.max_ms < 1000


def test_slow_repl_is_a_dealbreaker():
    r = startup.measure("slow", {"interactive": _fake_repl(0.4)}, budget_ms=300, runs=1)
    assert r.status == "fail"


def test_no_prompt_and_skipped():
    no_prompt = startup.measure("mute", {"interactive": [sys.executable, "-c", "print('no marker')"]}, 1000, runs=1)
    assert no_prompt.status == "no_prompt"
    assert startup.measure("todo", {"interactive": None}, 1000).status == "skipped"


def test_adapters_yaml_declares_all_contenders():
    adapters = startup.load_adapters()
    assert adapters["startup_budget_ms"] == 1000
    assert set(adapters["impls"]) == {"ruby", "rust", "python", "voice"}
