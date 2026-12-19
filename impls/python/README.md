# 🐍 agj-py — Aggejjo in Python

Built on the official [Google Antigravity Python SDK](https://pypi.org/project/google-antigravity/) (`google-antigravity`).

```bash
uv run --project impls/python agj-py            # REPL: prompt in ~0.15 s, SDK boots in background
uv run --project impls/python agj-py --mock     # offline echo backend
uv run --project impls/python agj-py gate "git push origin main" --p-safe 0.95 --json
uv run --project impls/python agj-py threads new -n 3 --title idea   # 🧵 programmable threads (--json everywhere)
uv run --project impls/python agj-py threads ls | archive <id> | restore <id> | msg <id> "testo" --from <id>
uv run --project impls/python agj-py grants ls | add "command(uv add)" [--global]   # 🎟️ agy-syntax grants
uv run --project impls/python agj-py import agy --dry-run          # 📥 read-only look at ~/.gemini grants/hooks/MCP/skills
just test-python                                # unit tests + ⚡ startup dealbreaker
just eval-golden python                         # ⚡ startup + Golden Paths + Instruction Paths
```

## ⚡ Startup

`agj_py/cli.py` imports only the stdlib + the pure-Python gate, draws `🐍 agj-py ❯`, and only then
imports `google.antigravity` (pydantic, protobuf, websockets…) and connects to `localharness` in a
background thread with its own asyncio loop. Only the first message waits. Measured: ~100–170 ms.

## 🚦 The gate is in the live loop

Every REAL tool call the model proposes (`run_command`, `create_file`, `edit_file`, `list_directory`, …,
plus our `thread_*` custom tools) hits a `PreToolCallDecideHook` (`livegate.py`) -> `Keeper`
(`approval.py`): Jev gate -> agy-style modal -> grants -> audit record; a `PostToolCallHook` marks what
really executed. The harness policy is `allow_all()` so the gate is the single judge (agy's default
`confirm_run_command` would deny every shell call before Jev could look at it).

- 🟠 `[1] Allow once  [2] Always allow "command(uv add)"  [3] Deny` (default Deny). *Always* persists the
  grant in agy syntax under `~/.agj/config/projects/<uuid>.json` (or `config.json` with `--global`).
- 🔴 `[1] Allow  [2] Deny`, then `⚠️ Are you sure? Type "README.md" to confirm:` (2 steps, never grantable).
- Non-TTY: never prompts, 🟠/🔴 are denied.
- No Jev service yet, so live `P_safe` is `None` -> fail-closed 🟠, except two deterministic rules:
  deleting a **git-tracked** file in any shape (`rm`, `git rm`, `unlink`, `mv`, `os.remove`, `find -delete`)
  is 🔴 `delete-tracked`; creating a **new file inside the project** is 🟢 `new-file-in-project`.

## 🧵 Threads

`~/.agj/state.db` (SQLite, `AGJ_HOME` overrides): ULID ids (short id = last 8 chars, the ULID head is a
timestamp shared by threads born together), `idle ⇄ active -> archived -> (restore) idle`, `parent_id`,
pin/rename, cross-thread messages delivered at the start of the target's next turn. REPL:
`/threads /new [n] /switch <id> /archive [id] /restore <id> /msg <id> <text> /grants`. The agent itself
can call `thread_list / thread_open / thread_archive("this") / thread_message` ("aprimi 3 chat" works);
archiving `this` takes effect at the end of the turn. The REPL reserves the thread id at startup and only
writes it on the first message (nothing is created by just opening `agj-py`).

## Pieces

| File | What |
|---|---|
| `src/agj_py/cli.py` | entry point: REPL, `gate`, `adapter` |
| `src/agj_py/gate.py` | Jev traffic-light gate, same pipeline as the Ruby one (parity tests) |
| `src/agj_py/repl.py` | REPL `Session`: threads, slash commands, one SDK worker per thread, multi-turn |
| `src/agj_py/backend.py` | Antigravity SDK in a background asyncio thread (gate hooks, save_dir, tools) + mock |
| `src/agj_py/livegate.py` | SDK tool call -> gate mapping + `PreToolCallDecideHook` / `PostToolCallHook` |
| `src/agj_py/approval.py` | 🟠/🔴 modals, scripted answerer, `Keeper` (single choke point + audit log) |
| `src/agj_py/threads.py` | threads + cross-thread messages in `~/.agj/state.db` |
| `src/agj_py/agent_tools.py` | `thread_*` custom tools for the agent |
| `src/agj_py/grants.py` | agy-syntax grants in agy files under `~/.agj/config` (+ repo `.agents/settings.json` deny/ask) |
| `src/agj_py/agy_import.py` | `import agy [--dry-run] [--allow]`, read-only on `~/.gemini` |
| `src/agj_py/manage.py` | `threads …` / `grants …` CLI |
| `src/agj_py/instructions.py` | AGENTS.md / GEMINI.md as standing instructions (agy parity) |
| `src/agj_py/adapter.py` | eval adapter (`evals/CONTRACT.md`): gate, chat (+`prompts` multi-turn), `live_gate`, `threads` |
