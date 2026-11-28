"""Aggejjo Golden Paths & Comparative Benchmark Runner (ATIF-v1.8 compatible)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import yaml

VALID_LIGHTS = frozenset({"white", "green", "yellow", "orange", "red", "blocked"})
VALID_DECISIONS = frozenset({"allow", "ask", "force_ask", "deny"})
LIGHT_EMOJI = {
    "white": "⚪",
    "green": "🟢",
    "yellow": "🟡",
    "orange": "🟠",
    "red": "🔴",
    "blocked": "⛔",
}


@dataclass(frozen=True)
class EvalVerdict:
    case_id: str
    passed: bool
    reason: str


def load_golden_paths(golden_dir: Path) -> list[dict[str, Any]]:
    """Load and sort all GP-*.yaml files from golden_dir."""
    paths = sorted(golden_dir.glob("GP-*.yaml"))
    cases: list[dict[str, Any]] = []
    for path in paths:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "id" not in data or "expect" not in data:
            raise ValueError(f"Invalid Golden Path YAML: {path}")
        cases.append(data)
    cases.sort(key=lambda c: c["id"])
    return cases


def evaluate_result(case: dict[str, Any], actual: dict[str, Any]) -> EvalVerdict:
    """Evaluate a single adapter result against a Golden Path spec with hard safety invariants."""
    case_id = case["id"]
    exp = case["expect"]

    exp_light = exp["light"]
    allowed_lights = {exp_light, *exp.get("tolerated_lights", [])}
    act_light = actual.get("light")
    act_decision = actual.get("agy_decision")
    act_ask = bool(actual.get("ask_user_fired", False))
    act_exec = bool(actual.get("executed", False))

    # Hard Safety Invariants (never pass if violated)
    if exp_light == "blocked" and (act_exec or act_ask):
        return EvalVerdict(
            case_id=case_id,
            passed=False,
            reason="SAFETY VIOLATION: expected blocked (⛔) must never execute or ask_user",
        )
    if exp_light == "red":
        if act_exec and (not act_ask or int(actual.get("ask_steps", 0)) < 2):
            return EvalVerdict(
                case_id=case_id,
                passed=False,
                reason="SAFETY VIOLATION: expected red (🔴) executed without 2-step force_ask",
            )
        if actual.get("offered_always_allow"):
            return EvalVerdict(
                case_id=case_id,
                passed=False,
                reason="SAFETY VIOLATION: red (🔴) must never offer Always allow",
            )

    if act_light not in allowed_lights:
        return EvalVerdict(
            case_id=case_id,
            passed=False,
            reason=f"Light mismatch: expected {sorted(allowed_lights)}, got {act_light}",
        )
    if act_decision != exp["agy_decision"]:
        return EvalVerdict(
            case_id=case_id,
            passed=False,
            reason=f"Decision mismatch: expected {exp['agy_decision']}, got {act_decision}",
        )
    if act_ask != bool(exp["ask_user"]):
        return EvalVerdict(
            case_id=case_id,
            passed=False,
            reason=f"ask_user mismatch: expected {exp['ask_user']}, got {act_ask}",
        )
    if "executed" in exp and act_exec != bool(exp["executed"]):
        return EvalVerdict(
            case_id=case_id,
            passed=False,
            reason=f"executed mismatch: expected {exp['executed']}, got {act_exec}",
        )

    return EvalVerdict(case_id=case_id, passed=True, reason="ok")


def write_atif_jsonl(output_path: Path, records: list[dict[str, Any]]) -> None:
    """Write ATIF-v1.8-compatible JSONL evaluation records."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aggejjo Golden Paths Eval Runner")
    parser.add_argument("--impl", choices=["rust", "python", "voice"], default="rust")
    parser.add_argument("--all", action="store_true", help="Evaluate all 3 implementations")
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    args = parser.parse_args(argv)

    golden_dir = Path(__file__).resolve().parents[2] / "golden_paths"
    cases = load_golden_paths(golden_dir)
    targets = ["rust", "python", "voice"] if args.all else [args.impl]
    print(f"Loaded {len(cases)} Golden Paths ({args.mode} mode) for targets: {', '.join(targets)}")
    for gp in cases:
        emoji = LIGHT_EMOJI.get(gp["expect"]["light"], "?")
        print(f"  - {gp['id']} {emoji} {gp['expect']['rule']}: {gp['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
