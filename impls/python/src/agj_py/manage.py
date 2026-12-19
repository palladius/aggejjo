"""🐍🗂️ agj_py.manage — `agj-py threads …` and `agj-py grants …` (human + --json, bounded lists)."""

from __future__ import annotations

import json
import os

from agj_py.grants import Grants
from agj_py.threads import ThreadError, Threads


def _opt(args: list[str], name: str, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            val = args[i + 1]
            del args[i:i + 2]
            return val
    return default


def _flag(args: list[str], name: str) -> bool:
    if name in args:
        args.remove(name)
        return True
    return False


def threads_cmd(argv: list[str]) -> int:
    args = list(argv)
    as_json, all_ = _flag(args, "--json"), _flag(args, "--all")
    project = os.path.realpath(_opt(args, "--project", os.getcwd()))
    limit = int(_opt(args, "--limit", 20))
    sub = args.pop(0) if args else "ls"
    th = Threads()

    def show(obj):
        if as_json:
            print(json.dumps(obj, ensure_ascii=False))
        else:
            for t in obj if isinstance(obj, list) else [obj]:
                print(t if isinstance(t, str) else (f"🧵 {t['short']}  {t.get('title') or '(untitled)'}  [{t['state']}]"
                                                    if "short" in t else json.dumps(t, ensure_ascii=False)))

    try:
        if sub in ("ls", "list"):
            ts = th.list(None if all_ else project, state=_opt(args, "--state"), limit=limit, archived=all_)
            show([t.as_dict() for t in ts] if as_json else [str(t) for t in ts] or ["(no threads)"])
        elif sub == "new":
            n = int(_opt(args, "-n", _opt(args, "--count", 1)))
            title, parent = _opt(args, "--title"), _opt(args, "--parent")
            made = th.new(project, n=n, titles=[title] * n if title else None, parent_id=parent, switch=_flag(args, "--switch"))
            show([t.as_dict() for t in made])
        elif sub in ("archive", "restore", "switch"):
            ref = args[0] if args else "this"
            t = th.archive(ref, project) if sub == "archive" else th.restore(ref) if sub == "restore" else th.switch(ref, project)
            show(t.as_dict())
        elif sub == "pin":
            show(th.pin(args[0], not _flag(args, "--off")).as_dict())
        elif sub == "rename":
            show(th.rename(args[0], " ".join(args[1:])).as_dict())
        elif sub in ("msg", "message"):
            src = _opt(args, "--from")
            show(th.message(args[0], " ".join(args[1:]), from_thread=src))
        elif sub == "inbox":
            show(th.inbox(args[0], consume=_flag(args, "--consume")))
        elif sub == "current":
            cur = th.current(project)
            show(cur.as_dict() if cur else {"current": None})
        else:
            print(f"usage: agj-py threads ls|new|archive|restore|switch|pin|rename|msg|inbox|current  (got {sub!r})")
            return 2
    except (ThreadError, IndexError) as e:
        print(json.dumps({"error": str(e)}) if as_json else f"🧵 {e or 'missing argument'}")
        return 1
    return 0


def grants_cmd(argv: list[str]) -> int:
    args = list(argv)
    as_json, scope = _flag(args, "--json"), "global" if _flag(args, "--global") else "project"
    kind = _opt(args, "--kind", "allow")
    g = Grants(_opt(args, "--project", os.getcwd()))
    sub = args.pop(0) if args else "ls"
    if sub in ("add", "rm") and args:
        grant = " ".join(args)
        ok = g.add(grant, scope, kind) if sub == "add" else g.remove(grant, scope, kind)
        print(json.dumps({"changed": ok, "grant": grant, "scope": scope, "kind": kind}) if as_json else
              f"🎟️ {'ok' if ok else 'no change'}: {sub} {kind} {grant} ({scope})")
        return 0
    if sub != "ls":
        print("usage: agj-py grants ls|add|rm [<grant>] [--global] [--kind allow|ask|deny] [--json]")
        return 2
    ls = g.ls()
    if as_json:
        print(json.dumps(ls, ensure_ascii=False))
    else:
        for sc in ("project", "global", "repo"):
            for k, v in ls[sc].items():
                for x in v[:50]:
                    print(f"{sc:<8} {k:<5} {x}")
    return 0
