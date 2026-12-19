"""Tests for the 🏁 Grand Prix scoring and rendering (no contenders are run here)."""

from agj_evals.race import Lane, render


def test_scoring_weights_and_dq():
    lane = Lane("ruby", "💎", startup="pass", startup_p50_ms=120, mock_pass=12, mock_total=12, live_pass=1, live_total=4, live_ran=True)
    assert lane.points() == {"startup": 20, "mock": 40.0, "live": 10.0}
    assert lane.score == 70.0
    slow = Lane("rust", "🦀", startup="fail", startup_p50_ms=1500, mock_pass=12, mock_total=12)
    assert slow.dq and slow.score == 0.0, "over the 1 s budget = disqualified"


def test_render_orders_lanes_and_awards_medals():
    lanes = [
        Lane("python", "🐍", mock_pass=6, mock_total=12),
        Lane("ruby", "💎", startup="pass", startup_p50_ms=120, mock_pass=12, mock_total=12),
        Lane("voice", "🎙️", mock_total=12),
    ]
    out = render(lanes, live=False)
    assert out.index("💎 ruby") < out.index("🐍 python") < out.index("🎙️ voice")
    assert "🥇" in out and "🐢" in out
