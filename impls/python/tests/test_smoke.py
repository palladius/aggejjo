from agj_py.cli import LIGHT_TO_DECISION, main


def test_light_mapping_parity():
    assert LIGHT_TO_DECISION["white"] == "allow"
    assert LIGHT_TO_DECISION["green"] == "allow"
    assert LIGHT_TO_DECISION["yellow"] == "allow"
    assert LIGHT_TO_DECISION["orange"] == "ask"
    assert LIGHT_TO_DECISION["red"] == "force_ask"
    assert LIGHT_TO_DECISION["blocked"] == "deny"


def test_ai_help_exits_zero(capsys):
    assert main(["--ai-help"]) == 0
    out = capsys.readouterr().out
    assert "agj-py" in out
