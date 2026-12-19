"""🏁 The Aggejjo Grand Prix: one command, every contender, every suite, one final score.

Score (100 points):
  ⚡ startup  20 pts  time-to-first-prompt < budget on every run (DEALBREAKER: over budget = 🚫 DQ)
  🧪 mock     40 pts  Golden Paths (gate) + Instruction Paths, deterministic, no LLM
  🌍 live     40 pts  real model + real localharness: Instruction Paths live + E2E through the REPL

Every run is appended to evals/race_history.jsonl (tracked in git) so we can watch
the race evolve commit after commit (`--history`).
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
from typing import Any

from agj_evals import e2e, instructions, startup
from agj_evals.runner import load_golden_paths, run_golden_path

EVALS_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = EVALS_DIR.parent
HISTORY = EVALS_DIR / "race_history.jsonl"
FIXTURE = EVALS_DIR / "fixtures" / "sandbox"
WEIGHTS = {"startup": 20, "mock": 40, "live": 40}
TRACK = 42
NO_COLOR = bool(os.environ.get("NO_COLOR"))


@dataclass
class Lane:
    impl: str
    emoji: str
    startup: str = "skipped"  # pass | fail | no_prompt | skipped
    startup_p50_ms: float | None = None
    mock_pass: int = 0
    mock_total: int = 0
    live_pass: int = 0
    live_total: int = 0
    live_ran: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def dq(self) -> bool:
        return self.startup == "fail"

    def points(self) -> dict[str, float]:
        mock = WEIGHTS["mock"] * self.mock_pass / self.mock_total if self.mock_total else 0.0
        live = WEIGHTS["live"] * self.live_pass / self.live_total if self.live_total else 0.0
        return {"startup": WEIGHTS["startup"] if self.startup == "pass" else 0.0, "mock": mock, "live": live}

    @property
    def score(self) -> float:
        return 0.0 if self.dq else round(sum(self.points().values()), 1)


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return "?"


def run_race(live: bool, runs: int) -> list[Lane]:
    adapters = startup.load_adapters()
    budget = int(adapters.get("startup_budget_ms", 1000))
    gps = load_golden_paths(EVALS_DIR / "golden_paths")
    ips = instructions.load_instruction_paths(EVALS_DIR / "instruction_paths")
    if live:
        for key, value in (adapters.get("live_env") or {}).items():
            os.environ.setdefault(key, str(value))
        print(f"   🌍 live model: {os.environ.get('GEMINI_MODEL', '?')}")
    lanes = []
    for impl, spec in adapters["impls"].items():
        lane = Lane(impl, spec.get("emoji", "?"))
        print(f"  {lane.emoji} {impl:<7} ⚡", end="", flush=True)
        s = startup.measure(impl, spec, budget, runs=runs)
        lane.startup, lane.startup_p50_ms = s.status, s.p50_ms

        print(" 🧪", end="", flush=True)
        adapter = spec.get("adapter")
        lane.mock_total = len(gps) + len(ips)
        if adapter:
            lane.mock_pass += sum(run_golden_path(adapter, gp, "mock", REPO_ROOT, FIXTURE)[0].passed for gp in gps)
        lane.mock_pass += sum(instructions.run_instruction_path(adapter, ip, "mock", REPO_ROOT, FIXTURE)[0].passed for ip in ips)

        lane.live_total = len(ips) + len(e2e.CASES)
        if live:
            print(" 🌍", end="", flush=True)
            lane.live_ran = True
            for ip in ips:
                verdict, _ = instructions.run_instruction_path(adapter, ip, "live", REPO_ROOT, FIXTURE)
                lane.live_pass += verdict.passed
                if not verdict.passed:
                    lane.notes.append(f"{ip['id']} live: {verdict.reason[:70]}")
            for case in e2e.CASES:
                ok, why = e2e.run_case(spec.get("interactive"), case)
                lane.live_pass += ok
                if not ok:
                    lane.notes.append(f"{case['id']}: {why[:70]}")
        print(" ✔")
        lanes.append(lane)
    return lanes


def _c(code: str, text: str) -> str:
    return text if NO_COLOR else f"\033[{code}m{text}\033[0m"


def render(lanes: list[Lane], live: bool) -> str:
    # ties are broken by the faster time-to-first-prompt (the dealbreaker metric)
    ranked = sorted(lanes, key=lambda lane: (lane.dq, -lane.score, lane.startup_p50_ms or float("inf"), lane.impl))
    medals = ["🥇", "🥈", "🥉"]
    lines = [
        "",
        _c("1;33", f"🏁 AGGEJJO GRAND PRIX  ·  {dt.datetime.now():%Y-%m-%d %H:%M}  ·  {git_sha()}  ·  {'🌍 live + 🧪 mock' if live else '🧪 mock only (live skipped)'}"),
        f"   {'':<11}🚦 START{' ' * (TRACK - 13)}🏁 FINISH",
    ]
    for i, lane in enumerate(ranked):
        pos = 0 if lane.dq else round(lane.score / 100 * (TRACK - 1))
        track = ["·"] * TRACK
        track[pos] = lane.emoji
        place = "🚫" if lane.dq else (medals[i] if i < 3 and lane.score > 0 else ("🐢" if lane.score == 0 else "  "))
        lines.append(f"   {lane.emoji} {lane.impl:<7} |{''.join(track)}| {_c('1', f'{lane.score:5.1f}')} {place}")
    lines.append("")
    lines.append(f"   {'':<11}{'⚡ startup':<18}{'🧪 mock':<14}{'🌍 live':<14}{'total':>6}")
    for lane in ranked:
        p = lane.points()
        ms = f"{lane.startup_p50_ms:.0f}ms" if lane.startup_p50_ms is not None else "?"
        su = {"pass": f"✅ {ms}", "fail": f"🚫 {ms}", "no_prompt": "❌ no prompt", "skipped": "⏭️  n/a"}[lane.startup]
        live_s = f"{lane.live_pass}/{lane.live_total}" if lane.live_ran else "–"
        lines.append(
            f"   {lane.emoji} {lane.impl:<7} {su:<14}{p['startup']:>3.0f}  {lane.mock_pass:>2}/{lane.mock_total:<2}{p['mock']:>5.1f}   {live_s:>5}{p['live']:>6.1f}   {lane.score:>6.1f}"
        )
    notes = [f"   {lane.emoji} {n}" for lane in ranked for n in lane.notes[:3]]
    if notes:
        lines += ["", "   📝 why points were lost (live):", *notes]
    lines.append(f"\n   Score: ⚡ {WEIGHTS['startup']} + 🧪 {WEIGHTS['mock']} + 🌍 {WEIGHTS['live']} = 100.  🚫 = over the 1 s startup budget (disqualified).")
    return "\n".join(lines)


def append_history(lanes: list[Lane], live: bool) -> None:
    rec = {"ts": dt.datetime.now().isoformat(timespec="seconds"), "sha": git_sha(), "live": live,
           "lanes": {lane.impl: {"score": lane.score, **asdict(lane)} for lane in lanes}}
    with HISTORY.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def render_history(limit: int = 12) -> str:
    if not HISTORY.exists():
        return "No races yet. Run `just race`."
    rows = [json.loads(line) for line in HISTORY.read_text(encoding="utf-8").splitlines() if line.strip()][-limit:]
    impls = sorted({i for r in rows for i in r["lanes"]})
    bars = "▁▂▃▄▅▆▇█"
    lines = [_c("1;33", f"📈 Race history (last {len(rows)} runs)"), "   " + " ".join(f"{r['sha'][:7]:>7}" for r in rows[-6:])]
    for impl in impls:
        scores = [r["lanes"].get(impl, {}).get("score", 0.0) for r in rows]
        emoji = next((r["lanes"][impl]["emoji"] for r in rows if impl in r["lanes"]), "?")
        spark = "".join(bars[min(7, int(s / 100 * 7.999))] for s in scores)
        lines.append(f"   {emoji} {impl:<7} {spark:<{limit}}  last {scores[-1]:5.1f}  best {max(scores):5.1f}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="🏁 Aggejjo Grand Prix: race all contenders across all suites")
    ap.add_argument("--mock-only", action="store_true", help="skip live/E2E suites (no model calls)")
    ap.add_argument("--runs", type=int, default=3, help="startup runs per contender")
    ap.add_argument("--history", action="store_true", help="show the score trend over past races")
    ap.add_argument("--no-save", action="store_true", help="do not append to evals/race_history.jsonl")
    args = ap.parse_args(argv)
    if args.history:
        print(render_history())
        return 0
    live = not args.mock_only
    print("🏎️  warming up the engines…")
    lanes = run_race(live, args.runs)
    print(render(lanes, live))
    if not args.no_save:
        append_history(lanes, live)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
