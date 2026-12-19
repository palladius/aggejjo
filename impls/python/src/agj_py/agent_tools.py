"""🐍🧰 agj_py.agent_tools — thread_* custom tools for the agent (SPEC "Agent tools").

"aprimi 3 chat in questo progetto" -> thread_open(count=3); "archivia questa chat" -> thread_archive("this"),
which takes effect at the END of the turn. Each tool is gated by livegate.map_call (SPEC lights).
Plain functions with docstrings + type hints: the SDK turns them into tool schemas.
"""

from __future__ import annotations

from typing import Callable


def make_tools(ctx) -> list[Callable]:
    """ctx: object with .threads (Threads), .project (str), .thread_id(), .saved_thread_id() (persists it), .pending_archive (set)."""

    def thread_list(state: str = "", limit: int = 20) -> list[dict]:
        """List the chat threads of this project (most recent first). state: active|idle|archived or empty."""
        return [t.as_dict() for t in ctx.threads.list(ctx.project, state=state or None, limit=limit)]

    def thread_open(count: int = 1, titles: list[str] | None = None, initial_prompt: str = "") -> list[dict]:
        """Open 1-5 new chat threads in this project, children of the current one. Returns them."""
        made = ctx.threads.new(ctx.project, n=max(1, min(int(count), 5)), titles=titles, parent_id=ctx.saved_thread_id())
        if initial_prompt:
            for t in made:
                ctx.threads.message(t.id, initial_prompt, from_thread=ctx.saved_thread_id())
        return [t.as_dict() for t in made]

    def thread_archive(id: str = "this") -> dict:  # noqa: A002 (SPEC name)
        """Archive a thread. id="this" archives the current chat at the end of this turn."""
        if id in ("this", "current", ""):
            ctx.pending_archive.add(ctx.thread_id())
            return {"archived": ctx.thread_id(), "when": "end of turn"}
        return ctx.threads.archive(id).as_dict()

    def thread_message(id: str, text: str) -> dict:  # noqa: A002
        """Send a message to another thread; it is delivered at the start of that thread's next turn."""
        return ctx.threads.message(id, text, from_thread=ctx.saved_thread_id())

    return [thread_list, thread_open, thread_archive, thread_message]
