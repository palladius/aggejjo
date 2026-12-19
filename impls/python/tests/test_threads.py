"""🧵 programmable threads: new/list/archive/restore/switch, parent_id, cross-thread messages, persisted."""

import pytest

from agj_py.threads import ThreadError, Threads, ulid

P = "/tmp/proj"


def test_ulid_is_26_sortable_chars():
    a, b = ulid(), ulid()
    assert len(a) == 26 and a[:10] <= b[:10]


def test_new_three_threads_first_becomes_current(agj_home):
    th = Threads()
    made = th.new(P, n=3, titles=["a", "b"])
    assert [t.title for t in made] == ["a", "b", None]
    assert all(t.state == "idle" and t.project == P for t in made)
    assert th.current(P).id == made[0].id
    assert made[0].save_dir.endswith(f"brain/{made[0].id}")
    assert len(th.list(P)) == 3
    with pytest.raises(ThreadError):
        th.new(P, n=6)


def test_persisted_across_instances(agj_home):
    t = Threads().new(P)[0]
    assert (agj_home / "state.db").is_file()
    assert Threads().get(t.short).id == t.id


def test_archive_restore_lifecycle(agj_home):
    th = Threads()
    t = th.new(P)[0]
    assert th.archive("this", P).state == "archived"
    assert th.current(P) is None
    assert th.list(P) == [] and len(th.list(P, archived=True)) == 1
    assert th.list(state="archived")[0].id == t.id
    with pytest.raises(ThreadError):
        th.switch(t.id)
    assert th.restore(t.short).state == "idle"
    with pytest.raises(ThreadError):
        th.restore(t.id)


def test_switch_and_activate(agj_home):
    th = Threads()
    a, b = th.new(P, n=2)
    th.activate(a.id)
    th.switch(b.short)
    assert th.current(P).id == b.id
    assert th.get(a.id).state == "idle"


def test_parent_id_and_cross_thread_message(agj_home):
    th = Threads()
    parent = th.new(P)[0]
    child = th.new(P, parent_id=parent.short)[0]
    assert child.parent_id == parent.id
    m = th.message(child.short, "ciao dal padre", from_thread=parent.id)
    assert m["thread_id"] == child.id and m["from_thread"] == parent.id
    assert [x["text"] for x in th.inbox(child.id, consume=True)] == ["ciao dal padre"]
    assert th.inbox(child.id) == []
    th.archive(child.id)
    with pytest.raises(ThreadError):
        th.message(child.id, "x")


def test_ambiguous_and_missing(agj_home):
    th = Threads()
    with pytest.raises(ThreadError):
        th.get("ZZZZ")
    th.new(P, n=2)
    with pytest.raises(ThreadError):
        th.get("")
