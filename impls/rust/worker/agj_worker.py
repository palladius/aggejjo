"""🦀🐍 agj-rs worker — "Rust outside, Python inside" (respec SPEC.md).

Deliberately thin: one google-antigravity Agent behind newline-delimited JSON on stdio.
The Rust side owns the UX and the policy; this process only talks to the model.

  -> {"op": "init", "workspace": "...", "system_instructions": "...", "model": "..."}
  <- {"event": "ready", "boot_ms": 812}            | {"event": "error", "message": "..."}
  -> {"op": "chat", "id": 1, "text": "..."}
  <- {"event": "token", "id": 1, "text": "..."}*  then {"event": "done", "id": 1} | {"event": "error", "id": 1, ...}
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time


def emit(**msg) -> None:
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


async def main() -> None:
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader()
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    agent = None
    while line := await reader.readline():
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        op = req.get("op")
        if op == "init":
            t0 = time.monotonic()
            try:
                from google.antigravity import Agent, LocalAgentConfig

                kwargs = {"workspaces": [req["workspace"]], "system_instructions": req.get("system_instructions") or None}
                model = req.get("model") or os.environ.get("AGJ_MODEL") or os.environ.get("GEMINI_MODEL")
                if model:
                    kwargs["model"] = model
                agent = Agent(LocalAgentConfig(**kwargs))
                await agent.__aenter__()
                emit(event="ready", boot_ms=round((time.monotonic() - t0) * 1000), model=model)
            except BaseException as e:  # noqa: BLE001 — report, never crash silently
                emit(event="error", message=f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}")
        elif op == "chat":
            rid = req.get("id")
            if agent is None:
                emit(event="error", id=rid, message="worker not initialised")
                continue
            try:
                response = await agent.chat(req["text"])
                async for token in response:
                    emit(event="token", id=rid, text=str(token))
                emit(event="done", id=rid)
            except BaseException as e:  # noqa: BLE001
                emit(event="error", id=rid, message=f"{type(e).__name__}: {e}")
        elif op == "quit":
            break
    os._exit(0)  # do not wait on the harness subprocess


if __name__ == "__main__":
    asyncio.run(main())
