"""🐍⌨️ agj_py.repl — prompt first (< 1 s, dealbreaker), heavy SDK boot in background.

A Session = one project ($PWD) with programmable threads; each thread gets its own SDK worker
(booted lazily, in background) whose every tool call goes through the Jev gate (livegate) and the
agy-style 🟠/🔴 approval prompts (approval). The current thread id is RESERVED at startup and only
written to ~/.agj/state.db on the first message (SPEC: creating a thread spawns nothing).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Callable

from agj_py import __version__, instructions
from agj_py.approval import Keeper
from agj_py.backend import Mock, Sdk
from agj_py.gate import Gate
from agj_py.grants import Grants
from agj_py.threads import ThreadError, Threads, ulid

PROMPT = "🐍 agj-py ❯ "  # evals look for "❯" on a PTY to measure time-to-first-prompt
HELP = """Slash commands:
  /threads [all]        list threads of this project (all = include archived)
  /new [n]              open n new threads (1-5) and switch to the first
  /switch <id>          switch to a thread (id, prefix or short id)
  /archive [id]         archive a thread (default: this one, then start a fresh one)
  /restore <id>         restore an archived thread
  /msg <id> <text>      cross-thread message (delivered on that thread's next turn)
  /gate <cmd> [p=0.42]  dry-run the Jev gate (light, rule, decision, latency)
  /grants [add|rm <g> [--global]]   agy "Always allow" grants (persisted under ~/.agj/config)
  /status               backend status and startup timings
  /help                 this help
  /quit                 bye (also Ctrl-D)
Anything else is sent to the agent of the current thread (multi-turn: it remembers the chat).
Tool calls go through the gate: 🟠 asks [Allow once|Always allow|Deny], 🔴 asks twice (type the target)."""


def _tracked(path: str) -> bool:
    return subprocess.run(["git", "ls-files", "--error-unmatch", path], capture_output=True).returncode == 0


class Session:
    def __init__(self, project: str, mock: bool = False, out: Callable[[str], None] = print,
                 read: Callable[[str], str] | None = input, instructions_text: str | None = None):
        self.project, self.mock, self.out = project, mock, out
        self.threads = Threads()
        self.grants = Grants(project)
        self.gate = Gate(grants=self.grants.get("allow"), hook_denies=self.grants.get("deny"),
                         asks=self.grants.get("ask"), tracked=_tracked)
        self.keeper = Keeper(self.gate, read, out, grants=self.grants)
        self.instructions = instructions_text
        self.pending_archive: set[str] = set()
        self.backends: dict[str, object] = {}
        self.reserved = ulid()  # the current thread before its first message
        self.thread = None

    # --- threads -----------------------------------------------------------------------
    def thread_id(self) -> str:
        return self.thread.id if self.thread else self.reserved

    def saved_thread_id(self) -> str:
        return self._ensure_thread().id

    def backend(self, boot: bool = True):
        tid = self.thread_id()
        if tid not in self.backends:
            if self.mock:
                self.backends[tid] = Mock()
            else:
                from agj_py.agent_tools import make_tools

                sdk = Sdk(self.project, self.instructions, keeper=self.keeper, tools=make_tools(self),
                          save_dir=str(self.threads.home / "brain" / tid))
                self.backends[tid] = sdk.boot_async() if boot else sdk
        return self.backends[tid]

    def _ensure_thread(self):
        if self.thread is None:
            self.thread = self.threads.new(self.project, ids=[self.reserved], switch=True)[0]
        return self.thread

    def switch(self, ref: str) -> str:
        t = self.threads.switch(ref, self.project)
        self.thread = t
        if not self.mock:
            self.backend()  # boot its worker in background
        return f"   ↪️  now on {t}"

    def fresh(self) -> None:
        self.thread, self.reserved = None, ulid()
        if not self.mock:
            self.backend()

    # --- chat --------------------------------------------------------------------------
    def chat(self, text: str, emit: Callable[[str], None]) -> None:
        t = self._ensure_thread()
        self.threads.activate(t.id)
        if t.title is None:
            self.thread = self.threads.rename(t.id, text[:60])
        inbox = self.threads.inbox(t.id, consume=True)
        if inbox:
            notes = "\n".join(f"[message from thread {m['from_thread'][-8:] if m['from_thread'] else 'user'}]: {m['text']}" for m in inbox)
            self.out(f"   📨 {len(inbox)} cross-thread message(s) delivered")
            text = f"{notes}\n\n{text}"
        self.backend().ask(text, emit)
        for tid in list(self.pending_archive):
            self.pending_archive.discard(tid)
            arch = self.threads.archive(tid)
            self.out(f"\n   📦 archived {arch}")
            if tid == self.thread_id():
                self.fresh()

    # --- slash commands ------------------------------------------------------------------
    def command(self, line: str) -> str:
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/threads":
            ts = self.threads.list(self.project, archived=arg == "all")
            cur = self.thread_id()
            return "\n".join(("👉 " if t.id == cur else "   ") + str(t) for t in ts) or "   (no threads yet: say something!)"
        if cmd == "/new":
            made = self.threads.new(self.project, n=int(arg or 1), parent_id=self.thread.id if self.thread else None)
            return "\n".join([f"   🧵 {t}" for t in made] + [self.switch(made[0].id)])
        if cmd == "/switch":
            return self.switch(arg)
        if cmd == "/archive":
            if not arg or arg == "this":
                if self.thread is None:
                    return "   (nothing to archive yet)"
                arch = self.threads.archive(self.thread.id)
                self.fresh()
                return f"   📦 archived {arch}; new thread started"
            return f"   📦 archived {self.threads.archive(arg)}"
        if cmd == "/restore":
            return f"   ♻️  restored {self.threads.restore(arg)}"
        if cmd == "/msg":
            to, _, text = arg.partition(" ")
            m = self.threads.message(to, text, from_thread=self._ensure_thread().id)
            return f"   📨 queued for {m['thread_id'][-8:]}"
        if cmd == "/grants":
            parts = arg.split()
            scope = "global" if "--global" in parts else "project"
            parts = [p for p in parts if p != "--global"]
            if parts and parts[0] in ("add", "rm"):
                g = " ".join(parts[1:])
                ok = self.grants.add(g, scope) if parts[0] == "add" else self.grants.remove(g, scope)
                self.gate.grants = self.grants.get("allow")
                return f"   🎟️ {'added' if parts[0] == 'add' else 'removed'} {g} ({scope})" if ok else "   (no change)"
            ls = self.grants.ls()
            lines = [f"   {sc} {k}: {', '.join(v)}" for sc in ("project", "global", "repo") for k, v in ls[sc].items() if v]
            return "\n".join(lines) or "   (no grants yet)"
        if cmd == "/gate":
            p_safe = None
            if " p=" in arg:
                arg, p = arg.rsplit(" p=", 1)
                p_safe = float(p)
            d = self.gate.evaluate("run_command", command=arg, p_safe=p_safe)
            return f"   {d}  -> {d.decision}  ({d.latency_ms} ms)"
        return f"🤷 unknown command {cmd}, try /help"


def run(t0: float, mock: bool = False) -> int:
    ins = instructions.load(os.getcwd())
    sess = Session(os.getcwd(), mock=mock, read=input if sys.stdin.isatty() else None, instructions_text=ins.text)
    ready_ms = round((time.monotonic() - t0) * 1000)
    print(f"🐍🚦 Aggejjo agj-py v{__version__}  ⚡ ready in {ready_ms} ms  (/help, /quit)")
    if ins.files:
        print(f"   📜 standing instructions: {', '.join(ins.files)}")
    sys.stdout.flush()
    sess.backend()  # boot the SDK in background AFTER the prompt line is out
    try:
        import readline  # noqa: F401  (line editing + history, cheap)
    except ImportError:
        pass
    while True:
        try:
            line = input(PROMPT).strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line in ("/quit", "/exit", "/q"):
            break
        try:
            if line == "/help":
                print(HELP)
            elif line == "/status":
                b = sess.backend()
                print(f"   ⚡ prompt ready in {ready_ms} ms (budget 1000 ms)\n   {b.status}")
                print(f"   🧵 thread {sess.thread or sess.reserved[-8:] + ' (not saved yet)'}")
                print(f"   📜 instructions: {', '.join(ins.files) or '(no AGENTS.md / GEMINI.md here)'}")
            elif line.startswith("/"):
                print(sess.command(line))
            else:
                sess.chat(line, lambda s: (sys.stdout.write(s), sys.stdout.flush()))
                print()
        except ThreadError as e:
            print(f"   🧵 {e}")
        except Exception as e:  # noqa: BLE001
            print(f"💥 {type(e).__name__}: {e}")
    print("👋 ciao!")
    return 0
