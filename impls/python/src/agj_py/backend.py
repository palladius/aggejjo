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

    def __init__(self, workspace: str, system_instructions: str | None = None, model: str | None = None):
        self.workspace = workspace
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
            from google.antigravity import Agent, LocalAgentConfig  # heavy import: never on the prompt path

            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            kwargs = {"workspaces": [self.workspace], "system_instructions": self.system_instructions}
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
