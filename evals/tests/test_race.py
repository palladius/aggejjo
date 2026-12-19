"""Tests for the 🏁 Grand Prix scoring and rendering (no contenders are run here)."""

from agj_evals.race import SUITES, WEIGHTS, Lane, render


def _full(lane: Lane, live: bool = True) -> Lane:
    for suite, (column, _) in SUITES.items():
        lane.record(suite, 4 if (column == "mock" or live) else 0, 4)
    return lane


def test_weights_sum_to_100_and_new_suites_dominate():
    assert sum(WEIGHTS.values()) == 100
    assert WEIGHTS == {"startup": 15, "mock": 35, "live": 50}
    new = {"mt", "lg", "th", "mt_live", "lg_live"}
    assert sum(SUITES[s][1] for s in new) == 55, "the harder suites carry most of the points"


def test_scoring_weights_and_dq():
    lane = _full(Lane("ruby", "💎", startup="pass", startup_p50_ms=120, live_ran=True))
    assert lane.score == 100.0
    old = Lane("python", "🐍", startup="pass", startup_p50_ms=120, live_ran=True)
    for suite in ("gp", "ip", "ip_live", "e2e"):
        old.record(suite, 2, 2)
    for suite in ("mt", "lg", "th", "mt_live", "lg_live"):
        old.record(suite, 0, 3)
    assert old.points() == {"startup": 15.0, "mock": 15.0, "live": 15.0}
    assert old.score == 45.0, "saturating only the old suites is no longer enough"
    half = Lane("x", "x")
    half.record("th", 1, 2)
    assert half.points()["mock"] == 5.0
    slow = _full(Lane("rust", "🦀", startup="fail", startup_p50_ms=1500))
    assert slow.dq and slow.score == 0.0, "over the 1 s budget = disqualified"


def test_render_orders_lanes_and_awards_medals():
    py = Lane("python", "🐍")
    py.record("gp", 5, 10)
    lanes = [py, _full(Lane("ruby", "💎", startup="pass", startup_p50_ms=120), live=False), Lane("voice", "🎙️")]
    out = render(lanes, live=False)
    assert out.index("💎 ruby") < out.index("🐍 python") < out.index("🎙️ voice")
    assert "🥇" in out and "🐢" in out
