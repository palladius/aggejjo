# 🐍 agj-py — Aggejjo in Python

Built on the official [Google Antigravity Python SDK](https://pypi.org/project/google-antigravity/) (`google-antigravity`).

```bash
uv run --project impls/python agj-py            # REPL: prompt in ~0.15 s, SDK boots in background
uv run --project impls/python agj-py --mock     # offline echo backend
uv run --project impls/python agj-py gate "git push origin main" --p-safe 0.95 --json
just test-python                                # unit tests + ⚡ startup dealbreaker
just eval-golden python                         # ⚡ startup + Golden Paths + Instruction Paths
```

## ⚡ Startup

`agj_py/cli.py` imports only the stdlib + the pure-Python gate, draws `🐍 agj-py ❯`, and only then
imports `google.antigravity` (pydantic, protobuf, websockets…) and connects to `localharness` in a
background thread with its own asyncio loop. Only the first message waits. Measured: ~100–170 ms.

## Pieces

| File | What |
|---|---|
| `src/agj_py/cli.py` | entry point: REPL, `gate`, `adapter` |
| `src/agj_py/gate.py` | Jev traffic-light gate, same pipeline as the Ruby one (parity tests) |
| `src/agj_py/repl.py` | REPL (`/gate`, `/status`, `/grants`, `/help`, `/quit`) |
| `src/agj_py/backend.py` | Antigravity SDK in a background asyncio thread + mock |
| `src/agj_py/instructions.py` | AGENTS.md / GEMINI.md as standing instructions (agy parity) |
| `src/agj_py/adapter.py` | eval adapter (`evals/CONTRACT.md`) |
