"""⌨️ REPL Session (mock backend): threads slash commands, lazy thread creation, cross-thread delivery;
🧵 CLI; 🪝 live tool-call mapping."""

import json
import subprocess
import sys

from agj_py.livegate import map_call
from agj_py.repl import Session


def session(tmp_path, answers=None):
    out = []
    s = Session(str(tmp_path), mock=True, out=out.append, read=None)
    return s, out


def test_thread_created_lazily_on_first_message(tmp_path):
    s, _ = session(tmp_path)
    assert s.threads.list(str(tmp_path)) == []
    got = []
    s.chat("ciao mondo", got.append)
    ts = s.threads.list(str(tmp_path))
    assert len(ts) == 1 and ts[0].id == s.reserved and ts[0].state == "active" and ts[0].title == "ciao mondo"
    assert "ciao mondo" in "".join(got)


def test_slash_new_switch_archive_restore(tmp_path):
    s, _ = session(tmp_path)
    s.chat("primo", lambda _x: None)
    first = s.thread.id
    out = s.command("/new 3")
    assert out.count("🧵") == 3 and "now on" in out
    assert s.thread.parent_id == first
    assert len(s.threads.list(str(tmp_path))) == 4
    assert "👉" in s.command("/threads")
    s.command(f"/switch {first[-8:]}")
    assert s.thread_id() == first
    assert "archived" in s.command("/archive")
    assert s.thread is None and s.threads.get(first).state == "archived"
    assert f"{first[-8:]}  primo" not in s.command("/threads") and f"{first[-8:]}  primo" in s.command("/threads all")
    assert "restored" in s.command(f"/restore {first}")


def test_cross_thread_message_delivered_on_next_turn(tmp_path):
    s, out = session(tmp_path)
    s.chat("A", lambda _x: None)
    a = s.thread.id
    s.command("/new")
    b = s.thread.id
    s.command(f"/msg {a[-8:]} ricordati il gelato")
    s.command(f"/switch {a}")
    got = []
    s.chat("hai messaggi?", got.append)
    assert "ricordati il gelato" in "".join(got) and b[-8:] in "".join(got)
    assert any("📨" in o for o in out)


def test_agent_archive_this_takes_effect_at_end_of_turn(tmp_path):
    from agj_py.agent_tools import make_tools

    s, out = session(tmp_path)
    tools = {f.__name__: f for f in make_tools(s)}
    s._ensure_thread()
    tid = s.thread.id
    assert tools["thread_archive"]("this")["when"] == "end of turn"
    assert s.threads.get(tid).state == "idle"  # not yet
    s.chat("ok", lambda _x: None)
    assert s.threads.get(tid).state == "archived" and s.thread is None
    made = tools["thread_open"](count=3, initial_prompt="via")
    assert len(made) == 3 and all(m["parent_id"] == s.thread_id() for m in made)
    assert len(tools["thread_list"]()) == 4  # the (fresh) current thread + 3 children
    assert s.threads.inbox(made[0]["id"])[0]["text"] == "via"


def test_grants_slash_persists(tmp_path):
    s, _ = session(tmp_path)
    assert "added" in s.command("/grants add command(uv add)")
    assert s.gate.evaluate("run_command", command="uv add x", p_safe=0.95).light == "white"
    assert "command(uv add)" in s.command("/grants")


def test_cli_threads_json(tmp_path):
    run = lambda *a: subprocess.run([sys.executable, "-m", "agj_py.cli", "threads", *a, "--json", "--project", str(tmp_path)],
                                    capture_output=True, text=True)
    made = json.loads(run("new", "-n", "2", "--title", "x").stdout)
    assert len(made) == 2
    child = json.loads(run("new", "--parent", made[0]["id"]).stdout)[0]
    assert child["parent_id"] == made[0]["id"]
    assert json.loads(run("archive", made[1]["short"]).stdout)["state"] == "archived"
    assert len(json.loads(run("ls").stdout)) == 2
    assert json.loads(run("restore", made[1]["id"]).stdout)["state"] == "idle"
    assert json.loads(run("msg", child["id"], "hello", "--from", made[0]["id"]).stdout)["from_thread"] == made[0]["id"]
    assert json.loads(run("inbox", child["id"]).stdout)[0]["text"] == "hello"


def test_map_call():
    assert map_call("run_command", {"CommandLine": "rm README.md"}) == ("run_command", "rm README.md", None, None)
    assert map_call("list_directory", {"DirectoryPath": "/w"})[0:3] == ("read_file", None, "/w")
    assert map_call("create_file", {"TargetFile": "/w/a"})[0:3] == ("write_file", None, "/w/a")
    assert map_call("thread_open", {"count": 3})[3] == 0.95 and map_call("thread_open", {"count": 5})[3] == 0.6
    assert map_call("thread_archive", {"id": "this"})[3] == 0.95 and map_call("thread_archive", {"id": "X"})[3] == 0.3
