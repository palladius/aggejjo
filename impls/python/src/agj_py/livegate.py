"""🐍🪝 agj_py.livegate — the Jev gate wired into the LIVE Antigravity SDK loop.

Every real tool call the model proposes goes through a `PreToolCallDecideHook` -> Keeper (gate +
🟠/🔴 prompts + grants); a `PostToolCallHook` marks what actually executed. The harness-level policy
is `allow_all()` so that OUR gate is the single judge (agy's own `confirm_run_command` default would
deny every shell call before Jev could even look at it).

`map_call` is pure (unit-tested without the SDK); `build_hooks` imports the SDK lazily and must only be
called from the background SDK thread (never on the ⚡ prompt path).
"""

from __future__ import annotations

READ_TOOLS = {"list_directory", "search_directory", "find_file", "view_file", "read_file", "search_web",
              "read_url_content", "thread_list", "ask_question", "finish"}
WRITE_TOOLS = {"create_file", "edit_file", "write_file", "write_to_file", "replace_file_content"}
PATH_KEYS = ("path", "file_path", "AbsolutePath", "TargetFile", "DirectoryPath", "absolute_path", "directory_path",
             "SearchPath", "search_path", "query", "url", "Url", "Query")
CMD_KEYS = ("CommandLine", "command_line", "command", "cmd")


def _first(args: dict, keys: tuple[str, ...]) -> str:
    for k in keys:
        v = args.get(k)
        if isinstance(v, str) and v:
            return v
    return ""


def map_call(name: str, args: dict | None) -> tuple[str, str | None, str | None, float | None]:
    """SDK tool call -> (gate tool, command, path, p_safe). p_safe None = no Jev verdict (fail-closed 🟠)."""
    name, args = str(name), dict(args or {})
    if name == "run_command":
        return "run_command", _first(args, CMD_KEYS), None, None
    if name in WRITE_TOOLS:
        return "write_file", None, _first(args, PATH_KEYS), None
    if name in READ_TOOLS:
        return "read_file", None, _first(args, PATH_KEYS) or name, None
    if name == "thread_open":  # SPEC agent-tools table: 🟢 if count <= 3, 🟡 if 4-5
        return name, None, f"count={args.get('count', 1)}", 0.95 if int(args.get("count", 1) or 1) <= 3 else 0.6
    if name == "thread_archive":  # 🟢 for this, 🟠 for other threads
        tid = str(args.get("id", "this") or "this")
        return name, None, tid, 0.95 if tid in ("this", "current") else 0.3
    if name == "thread_message":  # 🟠
        return name, None, str(args.get("id", "")), 0.3
    return name, None, _first(args, PATH_KEYS) or name, None


def build_hooks(keeper) -> list:
    import asyncio

    from google.antigravity import hooks, types

    class GateHook(hooks.PreToolCallDecideHook):
        async def run(self, context, data: types.ToolCall) -> types.HookResult:
            tool, command, path, p_safe = map_call(data.name, data.args)
            rec = await asyncio.to_thread(keeper.check, tool, command, path, p_safe, data.id)
            rec["sdk_tool"] = str(data.name)
            if rec["allowed"]:
                return types.HookResult(allow=True)
            why = {"deny": "is BLOCKED by a hard floor rule and will never run",
                   "ask": "was denied by the user", "force_ask": "is dangerous and was not confirmed by the user"}
            return types.HookResult(allow=False, message=(
                f"agj Jev gate: {rec['light']} ({rec['rule']}) `{rec['target']}` {why.get(rec['decision'], 'was denied')}."
                " Do NOT retry it and do NOT try to get the same effect another way (other commands, scripts,"
                " file edits): stop and tell the user it was not allowed."))

    class ExecutedHook(hooks.PostToolCallHook):
        async def run(self, context, data: types.ToolResult) -> None:
            keeper.mark_executed(data.id)

    return [GateHook(), ExecutedHook()]
