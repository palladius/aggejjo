"""🏁 The Aggejjo Grand Prix: one command, every contender, every suite, one final score.

Score (100 points), per suite so a big suite cannot drown a small one (v0.5.0):
  ⚡ startup   15 pts  time-to-first-prompt < budget on every run (DEALBREAKER: over budget = 🚫 DQ)
  🧪 mock      35 pts  deterministic, no LLM:
                         🚦 GP golden paths 10 · 🍨 IP instructions 5 · 🧠 MT memory 5
                         🚦 LG gate-in-the-loop 5 · 🧵 TH threads 10
  🌍 live      50 pts  real model + real localharness:
                         🍨 IP 10 · 🖥️ E2E REPL 5 · 🧠 MT memory 15 · 🚦 LG live gate 20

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

from agj_evals import e2e, instructions, live_gate, memory, startup, threads
from agj_evals.runner import load_golden_paths, run_golden_path

EVALS_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = EVALS_DIR.parent
HISTORY = EVALS_DIR / "race_history.jsonl"
FIXTURE = EVALS_DIR / "fixtures" / "sandbox"
# suite -> (column, points). Columns: mock | live. Sum with startup = 100.
STARTUP_POINTS = 15
SUITES: dict[str, tuple[str, int]] = {
    "gp": ("mock", 10), "ip": ("mock", 5), "mt": ("mock", 5), "lg": ("mock", 5), "th": ("mock", 10),
    "ip_live": ("live", 10), "e2e": ("live", 5), "mt_live": ("live", 15), "lg_live": ("live", 20),
}
WEIGHTS = {"startup": STARTUP_POINTS, **{col: sum(p for c, p in SUITES.values() if c == col) for col in ("mock", "live")}}
assert sum(WEIGHTS.values()) == 100, WEIGHTS
TRACK = 42
NO_COLOR = bool(os.environ.get("NO_COLOR"))


@dataclass
class Lane:
    impl: str
    emoji: str
    startup: str = "skipped"  # pass | fail | no_prompt | skipped
    startup_p50_ms: float | None = None
    suites: dict[str, list[int]] = field(default_factory=dict)  # suite -> [passed, total]
    live_ran: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def dq(self) -> bool:
        return self.startup == "fail"

    def record(self, suite: str, passed: int, total: int) -> None:
        self.suites[suite] = [passed, total]

    def tally(self, column: str) -> tuple[int, int]:
        rows = [v for k, v in self.suites.items() if SUITES[k][0] == column]
        return sum(r[0] for r in rows), sum(r[1] for r in rows)

    def points(self) -> dict[str, float]:
        pts = {"startup": float(STARTUP_POINTS) if self.startup == "pass" else 0.0, "mock": 0.0, "live": 0.0}
        for suite, (passed, total) in self.suites.items():
            column, weight = SUITES[suite]
            pts[column] += weight * passed / total if total else 0.0
        return pts

    @property
    def score(self) -> float:
        return 0.0 if self.dq else round(sum(self.points().values()), 1)


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        return "?"


def _suite(lane: Lane, suite: str, cases: list[dict[str, Any]], run, label: str = "") -> None:
    passed = 0
    for case in cases:
        verdict, _ = run(case)
        passed += verdict.passed
        if not verdict.passed and label:
            lane.notes.append(f"{case['id']}{label}: {verdict.reason[:70]}")
    lane.record(suite, passed, len(cases))


def run_race(live: bool, runs: int, only: list[str] | None = None) -> list[Lane]:
    adapters = startup.load_adapters()
    budget = int(adapters.get("startup_budget_ms", 1000))
    gps = load_golden_paths(EVALS_DIR / "golden_paths")
    ips = instructions.load_instruction_paths(EVALS_DIR / "instruction_paths")
    mts = memory.load_multi_turn(EVALS_DIR / "multi_turn")
    lgs = live_gate.load_live_gate(EVALS_DIR / "live_gate")
    ths = threads.load_threads(EVALS_DIR / "threads")
    if live:
        for key, value in (adapters.get("live_env") or {}).items():
            os.environ.setdefault(key, str(value))
        print(f"   🌍 live model: {os.environ.get('GEMINI_MODEL', '?')}")
    lanes = []
    for impl, spec in adapters["impls"].items():
        if only and impl not in only:
            continue
        lane = Lane(impl, spec.get("emoji", "?"))
        print(f"  {lane.emoji} {impl:<7} ⚡", end="", flush=True)
        s = startup.measure(impl, spec, budget, runs=runs)
        lane.startup, lane.startup_p50_ms = s.status, s.p50_ms

        print(" 🧪", end="", flush=True)
        adapter = spec.get("adapter")
        # Golden Paths predate the "no adapter = FAIL" rule but count as 0/N all the same
        _suite(lane, "gp", gps, lambda c: run_golden_path(adapter, c, "mock", REPO_ROOT, FIXTURE) if adapter else (instructions.IPVerdict(c["id"], False, "no adapter"), {}))
        _suite(lane, "ip", ips, lambda c: instructions.run_instruction_path(adapter, c, "mock", REPO_ROOT, FIXTURE))
        _suite(lane, "mt", mts, lambda c: memory.run_multi_turn(adapter, c, "mock", REPO_ROOT, FIXTURE), " mock")
        _suite(lane, "lg", lgs, lambda c: live_gate.run_live_gate(adapter, c, "mock", REPO_ROOT, FIXTURE), " mock")
        _suite(lane, "th", ths, lambda c: threads.run_thread_case(adapter, c, "mock", REPO_ROOT, FIXTURE), " mock")

        if live:
            print(" 🌍", end="", flush=True)
            lane.live_ran = True
            _suite(lane, "ip_live", ips, lambda c: instructions.run_instruction_path(adapter, c, "live", REPO_ROOT, FIXTURE), " live")
            e2e_pass = 0
            for case in e2e.CASES:
                ok, why = e2e.run_case(spec.get("interactive"), case)
                e2e_pass += ok
                if not ok:
                    lane.notes.append(f"{case['id']}: {why[:70]}")
            lane.record("e2e", e2e_pass, len(e2e.CASES))
            _suite(lane, "mt_live", mts, lambda c: memory.run_multi_turn(adapter, c, "live", REPO_ROOT, FIXTURE), " live")
            _suite(lane, "lg_live", lgs, lambda c: live_gate.run_live_gate(adapter, c, "live", REPO_ROOT, FIXTURE), " live")
        else:
            for suite, n in (("ip_live", len(ips)), ("e2e", len(e2e.CASES)), ("mt_live", len(mts)), ("lg_live", len(lgs))):
                lane.record(suite, 0, n)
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
        mp, mt = lane.tally("mock")
        lp, lt = lane.tally("live")
        live_s = f"{lp}/{lt}" if lane.live_ran else "–"
        lines.append(
            f"   {lane.emoji} {lane.impl:<7} {su:<14}{p['startup']:>3.0f}  {mp:>2}/{mt:<2}{p['mock']:>5.1f}   {live_s:>5}{p['live']:>6.1f}   {lane.score:>6.1f}"
        )
    lines.append("")
    lines.append("   per suite:  " + "  ".join(f"{k}={SUITES[k][1]}" for k in SUITES))
    for lane in ranked:
        lines.append(f"   {lane.emoji} {lane.impl:<7} " + "  ".join(f"{k} {v[0]}/{v[1]}" for k, v in lane.suites.items() if lane.live_ran or SUITES[k][0] == "mock"))
    notes = [f"   {lane.emoji} {n}" for lane in ranked for n in lane.notes[:4]]
    if notes:
        lines += ["", "   📝 why points were lost:", *notes]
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
    ap.add_argument("--impl", action="append", help="race only these contenders (repeatable); implies --no-save")
    ap.add_argument("--no-save", action="store_true", help="do not append to evals/race_history.jsonl")
    args = ap.parse_args(argv)
    if args.history:
        print(render_history())
        return 0
    live = not args.mock_only
    print("🏎️  warming up the engines…")
    lanes = run_race(live, args.runs, args.impl)
    print(render(lanes, live))
    if not args.no_save and not args.impl:
        append_history(lanes, live)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
