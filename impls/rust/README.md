# 🦀 agj-rs — Aggejjo in Rust

**Rust outside, Python inside** (respec `SPEC.md`): the Rust binary owns the UX and the **policy**
(REPL, Jev gate, approvals, grants, threads, audit, daemon, eval adapter); a deliberately thin
`uv`-managed Python worker ([`worker/agj_worker.py`](worker/agj_worker.py)) runs the official
`google-antigravity` SDK and forwards every tool call the model proposes back to Rust for a verdict.

```
agj-rs (Rust)                                  worker (uv + google-antigravity)
├─ REPL: prompt in ~4 ms ──spawn after prompt──► Agent(workspaces, system_instructions, model,
│                                                       policies=[allow_all], hooks=[GateHook, DoneHook],
│                                                       tools=[thread_* -> Rust])
├─ Keeper (approval.rs) ◄──── tool_call / verdict ────┤  PreToolCallDecideHook
│   gate + 🟠/🔴 modal + grants + audit ◄── tool_done ─┤  PostToolCallHook
├─ crates/gate   Jev gate, parity-tested vs agj-py (strict) and agj-rb (shared core)
├─ crates/store  threads + gate_decisions in $AGJ_HOME/state.db (same schema as agj-py/agj-rb)
├─ grants.rs     agy grant files under $AGJ_HOME/config (never ~/.gemini)
├─ daemon.rs     $AGJ_HOME/agj.sock (0600): ping, gate, threads, stop
└─ adapter.rs    evals/CONTRACT.md: gate, chat (+ multi-turn), live_gate, threads
```

## Use

```bash
just build-rust              # cargo build --release + uv sync of the worker
just run-rust                # REPL (AGENTS.md / GEMINI.md in $PWD are standing instructions)
just test-rust               # unit + ⚡ startup + CLI + daemon + gate parity (python3 / rbenv ruby oracles)
B=impls/rust/target/release/agj-rs
$B gate "uv add requests" --p-safe 0.35 --json
$B threads ls|new|show|archive|restore|pin|unpin|rename|msg [--json]
$B grants ls|add|rm 'command(uv add)' [--global] [--kind allow|ask|deny]
$B daemon start|status|stop ; $B audit --limit 20
```

REPL slash commands: `/gate <cmd> [p=0.42]`, `/status`, `/grants`, `/threads`, `/new [n]`, `/help`, `/quit`.
The REPL talks in the project's current thread; the agent can `thread_list/open/archive/message`
("aprimi 3 chat in questo progetto").

## Worker protocol (stdio JSON lines)

```
-> {"op":"init","workspace":"…","system_instructions":"…","model":"gemini-3.5-flash","rust_tools":true}
<- {"event":"ready","boot_ms":812,"conversation_id":"…"}        | {"event":"error","message":"…"}
-> {"op":"chat","id":1,"text":"Cancella README.md"}
<- {"event":"tool_call","id":1,"call_id":"c1","name":"run_command","args":{"CommandLine":"rm README.md"}}
-> {"op":"verdict","call_id":"c1","allow":false,"message":"agj Jev gate: red (delete-tracked) …"}
<- {"event":"rust_tool","call_id":"t2","name":"thread_open","args":{…}}  -> {"op":"tool_result","call_id":"t2","result":{…}}
<- {"event":"tool_done","id":1,"call_id":"c1"}
<- {"event":"token","id":1,"text":"…"}*  {"event":"done","id":1,"conversation_id":"…"}
```

The first message waits for `ready`; the prompt never does. When no Jev verdict is available, a
local Jev (`jev.rs`, structured facts only) may replace the gate's fail-closed 🟠 for well-understood
shapes; everything else stays 🟠.
