"""🦀🐍 agj-rs worker — "Rust outside, Python inside" (respec SPEC.md).

Deliberately thin: one google-antigravity Agent behind newline-delimited JSON on stdio.
The Rust side owns the UX and the POLICY: every tool call the model proposes is forwarded to Rust
through a PreToolCallDecideHook and waits for its verdict (the harness policy is allow_all, so the
Rust Jev gate is the single judge). A crashed or malicious worker cannot widen what Rust allowed.

  -> {"op": "init", "workspace": "...", "system_instructions": "...", "model": "..."}
  <- {"event": "ready", "boot_ms": 812, "conversation_id": "..."} | {"event": "error", "message": "..."}
  -> {"op": "chat", "id": 1, "text": "..."}
  <- {"event": "tool_call", "id": 1, "call_id": "c1", "name": "run_command", "args": {...}}
  -> {"op": "verdict", "call_id": "c1", "allow": false, "message": "agj Jev gate: ..."}
  <- {"event": "tool_done", "id": 1, "call_id": "c1"}
  <- {"event": "rust_tool", "id": 1, "call_id": "t2", "name": "thread_open", "args": {...}}   (init with rust_tools)
  -> {"op": "tool_result", "call_id": "t2", "result": {...}}
  <- {"event": "token", "id": 1, "text": "..."}*  then {"event": "done", "id": 1, "conversation_id": "..."}
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import sys
import time

_pending: dict[str, asyncio.Future] = {}
_current = {"id": None}
_seq = itertools.count(1)


def emit(**msg) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


async def _rust(name: str, args: dict):
    """Forward a custom tool call to Rust (which owns the threads in state.db) and wait for the result."""
    call_id = f"t{next(_seq)}"
    fut = asyncio.get_running_loop().create_future()
    _pending[call_id] = fut
    emit(event="rust_tool", id=_current["id"], call_id=call_id, name=name, args=args)
    return (await fut).get("result")


def _thread_tools() -> list:
    async def thread_list(state: str = "") -> list:
        """List the chat threads of this project. state: idle|active|archived, or empty for all non-archived."""
        return await _rust("thread_list", {"state": state})

    async def thread_open(count: int = 1, titles: list[str] | None = None, initial_prompt: str = "") -> dict:
        """Open 1-5 new chat threads in this project, children of the current one, and return them."""
        return await _rust("thread_open", {"count": count, "titles": titles or [], "initial_prompt": initial_prompt})

    async def thread_archive(id: str = "this") -> dict:  # noqa: A002 (SPEC name)
        """Archive a thread. id="this" archives the current chat at the end of this turn."""
        return await _rust("thread_archive", {"id": id})

    async def thread_message(id: str, text: str) -> dict:  # noqa: A002
        """Send a message to another thread of this project."""
        return await _rust("thread_message", {"id": id, "text": text})

    return [thread_list, thread_open, thread_archive, thread_message]


def _hooks():
    from google.antigravity import hooks, types

    class GateHook(hooks.PreToolCallDecideHook):
        async def run(self, context, data: types.ToolCall) -> types.HookResult:
            call_id = str(data.id or f"c{next(_seq)}")
            fut = asyncio.get_running_loop().create_future()
            _pending[call_id] = fut
            name = data.name.value if hasattr(data.name, "value") else str(data.name)
            emit(event="tool_call", id=_current["id"], call_id=call_id, name=name, args=dict(data.args or {}))
            verdict = await fut
            return types.HookResult(allow=bool(verdict.get("allow")), message=str(verdict.get("message") or ""))

    class DoneHook(hooks.PostToolCallHook):
        async def run(self, context, data: types.ToolResult) -> None:
            emit(event="tool_done", id=_current["id"], call_id=str(data.id))

    return [GateHook(), DoneHook()]


async def chat(agent, rid, text: str) -> None:
    _current["id"] = rid
    try:
        response = await agent.chat(text)
        async for token in response:
            emit(event="token", id=rid, text=str(token))
        emit(event="done", id=rid, conversation_id=agent.conversation_id)
    except BaseException as e:  # noqa: BLE001
        emit(event="error", id=rid, message=f"{type(e).__name__}: {e}")


async def after(prev: asyncio.Task | None, coro) -> None:
    if prev is not None:
        await asyncio.gather(prev, return_exceptions=True)
    await coro


async def main() -> None:
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=16 * 1024 * 1024)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    agent = None
    turn: asyncio.Task | None = None
    while line := await reader.readline():
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        op = req.get("op")
        if op in ("verdict", "tool_result"):
            fut = _pending.pop(str(req.get("call_id")), None)
            if fut and not fut.done():
                fut.set_result(req)
        elif op == "init":
            t0 = time.monotonic()
            try:
                from google.antigravity import Agent, LocalAgentConfig
                from google.antigravity.hooks import policy

                kwargs = {"workspaces": [req["workspace"]], "system_instructions": req.get("system_instructions") or None,
                          "policies": [policy.allow_all()], "hooks": _hooks()}
                if req.get("rust_tools"):
                    kwargs["tools"] = _thread_tools()
                model = req.get("model") or os.environ.get("AGJ_MODEL") or os.environ.get("GEMINI_MODEL")
                if model:
                    kwargs["model"] = model
                agent = Agent(LocalAgentConfig(**kwargs))
                await agent.__aenter__()
                emit(event="ready", boot_ms=round((time.monotonic() - t0) * 1000), model=model,
                     conversation_id=agent.conversation_id)
            except BaseException as e:  # noqa: BLE001 — report, never crash silently
                emit(event="error", message=f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}")
        elif op == "chat":
            rid = req.get("id")
            if agent is None:
                emit(event="error", id=rid, message="worker not initialised")
            else:
                turn = asyncio.create_task(after(turn, chat(agent, rid, req["text"])))  # one turn at a time, never block stdin
        elif op == "quit":
            break
    os._exit(0)  # do not wait on the harness subprocess


if __name__ == "__main__":
    asyncio.run(main())
