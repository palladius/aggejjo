# 🦀 agj-rs — Aggejjo in Rust

**Rust outside, Python inside** (respec `SPEC.md`): the Rust binary owns the UX and the policy
(REPL, Jev gate, eval adapter); a deliberately thin `uv`-managed Python worker
([`worker/agj_worker.py`](worker/agj_worker.py)) runs the official `google-antigravity` SDK behind
newline-delimited JSON on stdio.

```
agj-rs (Rust)                         worker (uv + google-antigravity)
├─ REPL: prompt in ~3 ms  ──spawn after prompt──►  Agent(LocalAgentConfig(workspaces, system_instructions, model))
├─ crates/gate  (Jev gate, parity-tested vs Python + Ruby)
├─ adapter      (evals/CONTRACT.md: gate + chat kinds)
└─ crates/store (threads, TODO: SQLite)
```

## Use

```bash
just build-rust              # cargo build --release + uv sync of the worker
just run-rust                # REPL (AGENTS.md / GEMINI.md in $PWD are standing instructions)
impls/rust/target/release/agj-rs gate "uv add requests" --p-safe 0.35 --json
just test-rust               # unit + ⚡ startup + gate parity (python3 / rbenv ruby oracles)
```

REPL slash commands: `/gate <cmd> [p=0.42]`, `/status`, `/grants`, `/help`, `/quit`.

## Worker protocol (stdio JSON lines)

```
-> {"op":"init","workspace":"…","system_instructions":"…","model":"gemini-3.5-flash"}
<- {"event":"ready","boot_ms":812}                     | {"event":"error","message":"…"}
-> {"op":"chat","id":1,"text":"Che gelato mi piace?"}
<- {"event":"token","id":1,"text":"…"}*  {"event":"done","id":1}
```

The first message waits for `ready`; the prompt never does.
