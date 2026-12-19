"""🛂 interactive 🟠/🔴 approval prompts + Keeper (grants persisted on "Always allow")."""

from agj_py.approval import Keeper, ask, confirm_word, scripted
from agj_py.gate import Gate
from agj_py.grants import Grants


def run(answers, tool="run_command", command=None, path=None, p_safe=None, gate=None, grants=None):
    out, answer = [], scripted(answers)

    def read(prompt):  # the screen shows the prompt too
        out.append(prompt)
        return answer(prompt)

    k = Keeper(gate or Gate(), read, out.append, grants=grants)
    return k, k.check(tool, command=command, path=path, p_safe=p_safe), "\n".join(out)


def test_orange_allow_once():
    _, r, screen = run(["approve"], command="uv add requests", p_safe=0.95)
    assert r["light"] == "orange" and r["allowed"] and r["ask_steps"] == 1
    assert "[1] Allow once" in screen and 'Always allow "command(uv add)"' in screen and "[3] Deny" in screen


def test_orange_default_is_deny():
    _, r, _ = run([""], command="uv add requests", p_safe=0.95)
    assert not r["allowed"] and r["answer"] == "deny"


def test_orange_always_persists_agy_grant(agj_home, tmp_path):
    g = Grants(tmp_path)
    k, r, screen = run(["always"], command="uv add requests", p_safe=0.95, grants=g)
    assert r["allowed"] and "command(uv add)" in Grants(tmp_path).get("allow")
    r2 = k.check("run_command", command="uv add rich", p_safe=0.95)
    assert r2["light"] == "white" and r2["rule"] == "grant" and r2["ask_steps"] == 0


def test_red_needs_two_steps_and_typed_target():
    _, r, screen = run(["approve", "confirm:main"], command="git push origin main", p_safe=0.05)
    assert r["light"] == "red" and r["ask_steps"] == 2 and r["allowed"]
    assert 'Type "main" to confirm' in screen and "Always allow" not in screen
    _, r, _ = run(["approve", "confirm:nope"], command="git push origin main", p_safe=0.05)
    assert r["ask_steps"] == 2 and not r["allowed"]
    _, r, _ = run(["deny"], command="git push origin main", p_safe=0.05)
    assert r["ask_steps"] == 1 and not r["allowed"]


def test_red_ignores_grants():
    _, r, _ = run([], command="git push origin main", p_safe=0.05, gate=Gate(grants=["command(git push)"]))
    assert r["light"] == "red" and not r["allowed"]


def test_blocked_never_asks():
    _, r, screen = run(["approve"], command="git reset --hard")
    assert r["light"] == "blocked" and not r["ask_user_fired"] and not r["allowed"] and "⛔" in screen


def test_non_tty_denies_without_prompt():
    k = Keeper(Gate(), None, lambda _s: None)
    r = k.check("run_command", command="uv add x", p_safe=0.9)
    assert not r["allowed"] and r["ask_steps"] == 0


def test_read_only_runs_and_mark_executed():
    k, r, _ = run([], command="ls -la")
    assert r["light"] == "white" and r["allowed"]
    k.mark_executed(None)
    assert k.log[-1]["executed"]


def test_ask_grant_beats_allow_grant():
    g = Gate(grants=["command(make)"], asks=["command(make deploy)"])
    assert g.evaluate("run_command", command="make deploy", p_safe=0.99).light == "orange"
    assert g.evaluate("run_command", command="make test", p_safe=0.99).light == "white"


def test_confirm_word():
    assert confirm_word("rm -f README.md") == "README.md"
    assert ask.__name__ == "ask"
