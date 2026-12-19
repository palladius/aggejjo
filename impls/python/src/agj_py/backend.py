"""🐍🧠 agj_py.backend — who answers your messages.

* Sdk  — the official Google Antigravity Python SDK (`google-antigravity`), imported and
         connected LAZILY in a background thread AFTER the prompt is drawn (startup < 1 s).
         It runs its own asyncio loop; the REPL talks to it with run_coroutine_threadsafe.
* Mock — offline echo (--mock, tests, or when the SDK cannot start).
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Callable


class Mock:
    name = "mock"
    status = "🧸 mock backend (offline echo)"

    def failed(self) -> bool:
        return False

    def ask(self, text: str, emit: Callable[[str], None]) -> None:
        emit(f"🧸 (mock) you said: {text}\n")


class Sdk:
    name = "sdk"

    def __init__(self, workspace: str, system_instructions: str | None = None, model: str | None = None, keeper=None,
                 save_dir: str | None = None, conversation_id: str | None = None, tools: list | None = None):
        self.workspace = workspace
        self.keeper = keeper  # approval.Keeper: every live tool call goes through the Jev gate
        self.save_dir, self.conversation_id, self.tools = save_dir, conversation_id, tools
        self.system_instructions = system_instructions or None
        self.model = model or os.environ.get("AGJ_MODEL") or os.environ.get("GEMINI_MODEL")
        self.status = "⏳ booting Antigravity Python SDK in background…"
        self.boot_ms: int | None = None
        self._ready = threading.Event()
        self._error: BaseException | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._agent = None

    def boot_async(self) -> "Sdk":
        threading.Thread(target=self._run, name="agj-sdk", daemon=True).start()
        return self

    def failed(self) -> bool:
        return self._error is not None

    def _run(self) -> None:
        t0 = time.monotonic()
        try:
            import logging

            logging.getLogger("google_genai.types").setLevel(logging.ERROR)  # tool-schema chatter on the REPL
            from google.antigravity import Agent, LocalAgentConfig  # heavy import: never on the prompt path
            from google.antigravity.hooks import policy

            from agj_py import livegate
            from agj_py.approval import Keeper
            from agj_py.gate import Gate

            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            if self.keeper is None:
                self.keeper = Keeper(Gate(), None)  # non-interactive: 🟠/🔴 denied
            # harness allows everything; OUR decide hook is the single judge of every tool call
            kwargs = {"workspaces": [self.workspace], "system_instructions": self.system_instructions,
                      "policies": [policy.allow_all()], "hooks": livegate.build_hooks(self.keeper)}
            if self.tools:
                kwargs["tools"] = self.tools
            if self.save_dir:
                os.makedirs(self.save_dir, exist_ok=True)
                kwargs["save_dir"] = self.save_dir
            if self.conversation_id:
                kwargs["conversation_id"] = self.conversation_id
            if self.model:
                kwargs["model"] = self.model
            self._agent = Agent(LocalAgentConfig(**kwargs))
            self._loop.run_until_complete(self._agent.__aenter__())
            self.boot_ms = round((time.monotonic() - t0) * 1000)
            self.status = f"🟢 Antigravity Python SDK ready ({self.boot_ms} ms, in background{', ' + self.model if self.model else ''})"
        except BaseException as e:  # noqa: BLE001 — never kill the REPL
            self._error = e
            self.status = f"🔌 SDK unavailable ({type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}) -> using mock"
        finally:
            self._ready.set()
        if self._loop and not self._error:
            self._loop.run_forever()

    def ask(self, text: str, emit: Callable[[str], None], timeout: float = 180) -> None:
        self._ready.wait()  # first message waits for the boot, the prompt never does
        if self._error:
            return Mock().ask(text, emit)

        async def _chat() -> None:
            response = await self._agent.chat(text)
            async for token in response:
                emit(str(token))

        asyncio.run_coroutine_threadsafe(_chat(), self._loop).result(timeout=timeout)

    @property
    def session_id(self) -> str | None:
        self._ready.wait()
        try:
            return self._agent.conversation_id if self._agent else None
        except Exception:  # noqa: BLE001
            return None

    def ask_text(self, text: str, timeout: float = 180) -> str:
        parts: list[str] = []
        self.ask(text, parts.append, timeout)
        return "".join(parts).strip()
