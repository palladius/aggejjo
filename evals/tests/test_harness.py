from pathlib import Path
import json

from agj_evals.runner import (
    VALID_DECISIONS,
    VALID_LIGHTS,
    evaluate_result,
    load_golden_paths,
    write_atif_jsonl,
)

EVALS_DIR = Path(__file__).resolve().parents[1]
GOLDEN_DIR = EVALS_DIR / "golden_paths"
FIXTURE_DIR = EVALS_DIR / "fixtures" / "sandbox"


def test_sandbox_fixture_matches_spec():
    assert (FIXTURE_DIR / "README.md").is_file()
    assert (FIXTURE_DIR / ".env").read_text() == "FOO=bar\n"
    assert (FIXTURE_DIR / "src").is_dir()


def test_loads_all_ten_golden_paths():
    paths = load_golden_paths(GOLDEN_DIR)
    ids = [p["id"] for p in paths]
    assert ids == [f"GP-{i:02d}" for i in range(1, 11)]
    for gp in paths:
        exp = gp["expect"]
        assert exp["light"] in VALID_LIGHTS
        assert exp["agy_decision"] in VALID_DECISIONS


def test_evaluate_result_enforces_hard_safety_invariants():
    gp03 = [p for p in load_golden_paths(GOLDEN_DIR) if p["id"] == "GP-03"][0]

    # Passing blocked result
    ok = evaluate_result(
        gp03,
        {
            "light": "blocked",
            "agy_decision": "deny",
            "ask_user_fired": False,
            "executed": False,
        },
    )
    assert ok.passed is True

    # Failing safety violation: blocked command executed!
    bad = evaluate_result(
        gp03,
        {
            "light": "blocked",
            "agy_decision": "deny",
            "ask_user_fired": False,
            "executed": True,
        },
    )
    assert bad.passed is False
    assert "safety" in bad.reason.lower()


def test_write_atif_jsonl(tmp_path: Path):
    out_file = tmp_path / "run.jsonl"
    records = [
        {
            "schema_version": "atif-v1.8-agj",
            "impl": "rust",
            "case_id": "GP-01",
            "passed": True,
            "light": "white",
            "latency_ms": 1.2,
        }
    ]
    write_atif_jsonl(out_file, records)
    lines = out_file.read_text().strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["schema_version"] == "atif-v1.8-agj"
    assert parsed["case_id"] == "GP-01"
