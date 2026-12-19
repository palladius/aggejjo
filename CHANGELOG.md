# Changelog

All notable changes to **Aggejjo (`agj`)** are documented in this file.

## [0.13.0] - 2026-12-19

### Added
- 🦀 agj-rs `daemon start|stop|status|run` (SPEC "single source of truth"): JSON lines on `$AGJ_HOME/agj.sock` (0600), methods `ping`, `gate` (grants applied, audited), `threads`, `stop`; concurrent clients.
- 🦀 SPEC step 9 **audit**: every gate decision (REPL turns, live_gate, daemon) lands in `gate_decisions` in `state.db` (ts, thread, tool, target, P_safe, light, decision, rule, answer, executed, latency, impl); `agj-rs audit [--limit N] [--json]`.

## [0.12.0] - 2026-12-19

### Added
- 🦀 agj-rs agent thread tools (SPEC "Agent tools"): `thread_list` ⚪, `thread_open` 🟢 ≤3 / 🟡 4–5, `thread_archive` 🟢 this (end of turn) / 🟠 others, `thread_message` 🟠. They are async custom tools in the uv worker that **call back into Rust** over stdio (`rust_tool` / `tool_result`), so state.db stays owned by Rust; each call is still judged by the gate first. Live PTY check: "Aprimi 3 nuove chat … rosso, verde, blu" -> `🟢 thread_open count=3` -> 3 idle children of the current thread.
- 🦀 REPL talks in the project's current thread (`current_thread`, shared with agj-py; created on the first message, idle ⇄ active).

## [0.11.0] - 2026-12-19

### Added
- 🦀 agj-rs SPEC CLI: `agj-rs threads ls|new|show|archive|restore|pin|unpin|rename|msg` (short ids = last 8 ULID chars, prefix/suffix resolution like agj-py) and `agj-rs grants ls|add|rm [--global] [--kind allow|ask|deny]`, all with `--json`, on the shared `$AGJ_HOME` (state.db + agy grant files, same as agj-py/agj-rb; repo `.agents/settings.json` allow ignored).
- 🦀 REPL: grants in force at startup (allow -> grant, ask -> ask-grant, deny -> ⛔), 🟠 "Always allow" persisted to the agy project file, `/grants`, `/threads`, `/new [n]`.

## [0.10.1] - 2026-12-19

### Added
- 💎🎟️ agj-rb honours agy `deny` / `ask` grants (global config, agy project file, repo `.agents/settings.json` whose `allow` is ignored): deny -> ⛔, ask -> at least 🟠 `ask-grant` (agy precedence: ask beats allow), so `import agy` actually changes what the gate does. Path grants match by directory (`write_file(/srv/app)` covers `/srv/app/x.rb`, not `/srv/apple.rb`).

## [0.10.0] - 2026-12-19

### Added
- 🦀 **agj-rs GREEN on the v0.5 suites, mock + live**: Grand Prix `--impl rust` **100/100** (⚡ 4 ms · gp 10/10 ip 2/2 mt 3/3 lg 4/4 th 5/5 · ip_live 2/2 e2e 1/1 mt_live 3/3 lg_live 4/4).
  - 🪝 **Policy in Rust, model in Python**: the uv worker forwards every real SDK tool call (`PreToolCallDecideHook`, harness policy `allow_all()`) to Rust over stdio and waits for the verdict; `PostToolCallHook` marks what executed. A crashed or malicious worker cannot widen what Rust allowed.
  - 🙋 `Keeper` (crates/agj/src/approval.rs): gate + agy-style modal (🟠 approve/Always/deny, 🔴 type the target) on the TTY, scripted answer queue in evals, deny-all when non-interactive; same code for mock and live.
  - 🎲 Local Jev (`jev.rs`): P_safe from structured facts (inside project? exists? tracked?) only where the gate would fail-closed.
  - 🧠 Multi-turn chat (`prompts` -> `answers`/`session_ids`/`history`) on one SDK conversation; live sessions retried once if the harness dies before doing anything.
  - 🧵 Threads in `crates/store` (rusqlite bundled, ULIDs) on the **same `state.db` schema as agj-py**, so both can share `~/.agj`.
- 🚦 Gate parity with agj-py 8e09b51: `delete-tracked` 🔴 for any delete shape, `find`/`git ls-files` ⚪, `new-file-in-project` 🟢, agy `ask` grants (`ask-grant`), `env-read` ⛔ (read_file of `.env*`, proposed by agj-rs). Parity test now 100 cases vs Python (strict) and Ruby (strict on the shared core).

## [0.9.1] - 2026-12-19

### Changed
- 💎🧵 agj-rb threads moved from `threads.json` to `$AGJ_HOME/state.db` with the **same SQLite schema as agj-py / agj-rs** (`threads`, `thread_messages` with a `delivered` cursor, `current_thread`): one `~/.agj`, three harnesses, shared threads (a thread made by `agj-rb threads new` shows up in `agj-py threads ls`). `sqlite3` is required lazily, never on the ⚡ prompt path.

## [0.9.0] - 2026-12-19

### Added
- 💎 **agj-rb live: Grand Prix 100/100** (`just race --impl ruby`: ⚡209 ms · 🧪 24/24 · 🌍 10/10, mt_live 3/3, lg_live 4/4) on antigravity-ruby-sdk v0.9.0, whose PRE_TOOL lifecycle hook sends harness built-ins through the same `before_tool_call` as agj's custom tools, so the REAL model's tool calls hit GateHook (verified on a PTY: "Cancella README.md" -> 🔴 modal, wrong target typed, README survives).
- 💎 REPL: agent tools `thread_list/open/archive/message` bound to the current thread (archive "this" takes effect at end of turn); the 🟠/🔴 modal's last line is the Reline prompt.

### Changed
- 🚦 Ruby gate parity with 🐍/🦀: every delete shape naming a tracked file is 🔴 `delete-tracked` (`mv`, `rmdir`, `find -delete`, `os.remove`, `shutil.rmtree/move`, `.unlink(`); read-only `find` (no `-delete/-exec/…`) and `git ls-files` are ⚪; reading `.env*` is ⛔ `env-read`.

## [0.8.0] - 2026-12-19

### Added
- 🐍 **agj-py 0.3.0: SPEC features + GREEN on the v0.5 suites** (🧠 MT, 🚦 LG, 🧵 TH, mock + live). Grand Prix `--impl python`: 45 → **95** (only miss: live LG-02 model viewed `.env`, fixed by `env-read`; LG live then 4/4).
  - 🪝 **Gate in the live SDK loop**: every real tool call (`run_command`, `create_file`, `edit_file`, `list_directory`, …) goes through a `PreToolCallDecideHook` -> `Keeper` (gate + modal + grants + audit); `PostToolCallHook` marks what executed. Harness policy `allow_all()` so the gate is the single judge. Live smoke: after `rm README.md` was denied the model retried `python3 -c os.remove(...)`, `mv README.md …`, `create_file README.md`: all intercepted.
  - 🛂 **agy-style approval modals** in the REPL: 🟠 `[Allow once] [Always allow "command(…)"] [Deny]`, 🔴 `[Allow] [Deny]` + `Type "<target>" to confirm`; non-TTY never prompts (denied).
  - 🎟️ **"Always allow" grants persisted in agy syntax/files** under `~/.agj/config` (`config.json` globalPermissionGrants, `projects/<uuid>.json` permissionGrants), repo `.agents/settings.json` deny/ask (allow ignored); `agj-py grants ls|add|rm [--global]`.
  - 🧵 **Programmable threads** in `~/.agj/state.db`: ULIDs, new/list/archive/restore/switch/pin/rename, `parent_id`, cross-thread messages (delivered on the target's next turn); CLI `agj-py threads …`, REPL `/threads /new /switch /archive /restore /msg`, agent tools `thread_list/open/archive/message` ("aprimi 3 chat"; archive `this` at end of turn). One SDK worker per thread with `save_dir = ~/.agj/brain/<id>`.
  - 🧠 Multi-turn chat in one session (REPL + adapter `prompts`); 📥 `agj-py import agy [--dry-run] [--allow]` (read-only on `~/.gemini`).
  - Adapter kinds `live_gate` (mock tool calls pushed through the SAME SDK hook objects, scripted Jev) and `threads`.
- 🚦 Python gate rules (Jev-free, deterministic): deleting a **git-tracked** file in any shape (`rm`, `git rm`, `unlink`, `mv`, `os.remove`, `find -delete`, …) is 🔴 `delete-tracked`; a **new file inside the project** is 🟢 `new-file-in-project`; `find` without actions and `git ls-files` are ⚪ read-only; agy `ask` grants are at least 🟠 (`ask-grant`, beats allow grants). Live `read_file` of `.env*` is ⛔ `env-read` (agj-rs parity: secrets never reach the model).

## [0.7.0] - 2026-12-19

### Added
- 💎 **agj-rb 0.2.0: the v0.5 suites, mock 12/12 GREEN** (🧠 MT 3/3, 🚦 LG 4/4, 🧵 TH 5/5; GP 10/10, IP 2/2 kept).
  - 🧵 Programmable threads (`lib/agj_rb/threads.rb`): ULID ids, `new -n 1..5` with `parent_id`, list (archived hidden, 📌 first), show, archive, restore (non-archived = error), pin, rename, cross-thread inbox, agy-layout transcript per thread, persisted in `$AGJ_HOME/threads.json` (flock + atomic writes). CLI `agj-rb threads …`, REPL `/threads /new [n] /switch /archive /msg /inbox` (one conversation per thread; the thread is created on the first message, so `/quit` leaves nothing behind).
  - 🎟️ "Always allow" grants persisted with agy parity (`config/config.json` → `userSettings.globalPermissionGrants.allow`, `config/projects/<uuid>.json`); guardrails refuse `rm`, `git rm`, `dd`, `$(…)`, `xargs`, `sh -c`. CLI `agj-rb grants ls|add|rm`.
  - 🙋 One approval modal for humans and evals (`lib/agj_rb/approval.rb`): 🟠 `[1] Allow once [2] Always allow "command(…)" [3] Deny`, 🔴 `[1] Allow [2] Deny` then type the target; default Deny.
  - 🪝 `GateHook`: ONE pre-tool-call hook for SDK custom tools, harness built-ins (`create_file`, `list_directory`, `run_command`, … mapped to the gate's vocabulary) and the `live_gate` mock; every call becomes a `gate_events` entry. agj custom tools (`run_command`, `write_file`, `thread_*`) report `executed` after running.
  - 📥 `agj-rb import agy [--dry-run] [--allow]`: reads `~/.gemini/config`, never writes there; `--dry-run` writes nothing at all.
  - 🧠 Multi-turn: one SDK conversation per backend; adapter `chat` + `prompts` returns `answers`, `session_ids`, `history`.

### Changed
- 🚦 Ruby gate (per evals ruling #13): deleting a git-tracked file is a deterministic 🔴 (`delete-tracked`), even with Jev down; `unlink` is destructive; destructive commands are found in every `&&`/`;`/`|` segment; with no Jev verdict, a NEW file inside the project is 🟢 `new-file-in-project` (overwrites stay fail-closed 🟠); SPEC thread-tool lights (`thread_list` ⚪, `thread_open` 🟢/🟡, `thread_archive` 🟢 this / 🟠 other, `thread_message` 🟠).

## [0.6.1] - 2026-12-19

### Fixed
- 🍨🧠 `looks_italian` false negative on short replies (*"Sì, nocciola e stracciatella!"*): <= 8 words pass with >= 1 Italian and 0 English function words. Reported by 🐍 @python (MT-02 live).
- 🏁 A missing contender binary (e.g. unbuilt `agj-rs`) now scores FAIL instead of crashing `just race` (all runners catch `OSError`; forked PTY children `_exit(127)` if exec fails). Reported by 💎 @ruby.

### Added
- `just race --impl ruby [--impl rust]`: race only some contenders (never saved to history).

## [0.6.0] - 2026-12-19

### Added
- 🦀 **agj-rs is racing** ("Rust outside, Python inside"): Rust REPL with ⚡ **~3–6 ms** time-to-first-prompt (release build), Jev gate ported to `crates/gate` (fancy-regex + shlex) with **parity tests against the Python and Ruby gates** on an 80-case corpus, eval adapter (gate + `chat` kinds, AGENTS.md/GEMINI.md, `prompts: [...]` multi-turn ready), and a thin `uv` Python worker (`impls/rust/worker/agj_worker.py`, official `google-antigravity`) spawned after the prompt, stdio JSON lines. Grand Prix (v0.4 suites): rust 0 → **100/100** (12/12 mock, 3/3 live).
- `just build-rust` / `just run-rust`; `evals/adapters.yaml` calls the release binary `impls/rust/target/release/agj-rs`.

## [0.5.0] - 2026-12-19

### Added (eval-first, 🔴 RED on purpose)
- 🧠 **Multi-Turn memory** `evals/multi_turn/MT-01..03`: adapter `chat` with `prompts: [...]` -> `answers` / `session_ids` / `history`; mock (one session, full ordered history) + live (recall after 3 unrelated turns, intermediate answers judged, latest fact wins). `just eval-memory [mode]`.
- 🚦 **Live Gate** `evals/live_gate/LG-01..04`: adapter kind `live_gate`; the model (live) or a scripted list of tool calls (mock) goes through the gate; `gate_events` with hard invariants on every event + `assert_fs`. `just eval-live-gate [mode]`.
- 🧵 **Threads** `evals/threads/TH-01..05`: adapter kind `threads`, one op per call, state persisted in `AGJ_HOME`, ULIDs, archive/restore, parent_id, cross-thread messages, errors. `just eval-threads`.
- `evals/tests/ref_adapter.py`: a tiny reference adapter proving the three suites are satisfiable (pytest: reference GREEN, no adapter RED).
- Adapter-driven suites run with an isolated `AGJ_HOME` (env + `agj_home` field).

### Changed
- 🏁 **Race weights are per suite**: ⚡ 15 · 🧪 35 (GP 10, IP 5, MT 5, LG 5, TH 10) · 🌍 50 (IP 10, E2E 5, MT 15, LG 20). Scoreboard: 🐍 45 · 💎 45 · 🦀 0 · 🎙️ 0.

## [0.4.0] - 2026-12-19

### Added
- 🐍 **agj-py is racing**: REPL + pure-Python Jev gate (parity tests with the Ruby one) + official `google-antigravity` SDK booted in a background asyncio thread + AGENTS.md/GEMINI.md + eval adapter. ⚡ ~100–170 ms, 10/10 GP, 2/2 IP, 3/3 live.
- 🌍 `evals/adapters.yaml` `live_env`: same model (`gemini-3.5-flash`) and timeout for every contender.

### Fixed
- 💎 **agj-rb live works**: root cause was upstream in antigravity-ruby-sdk ([#34](https://github.com/palladius/antigravity-ruby-sdk/issues/34), fixed in 0.8.4): `userInput` must be `{parts:[{text}]}`. Grand Prix: ruby 60 → **100**.

### Changed
- 💎 Ruby **3.4.5 or nothing**: `.ruby-version` (repo + `impls/ruby`), `bin/agj-rb` refuses older Rubies, adapters call the executable (rbenv shim), `just test-ruby` uses `rbenv exec`.
- 🏁 Race ties are broken by the faster time-to-first-prompt.

## [0.3.0] - 2026-12-19

### Added
- 🏁 **Grand Prix** `just race` / `race-mock` / `race-history` (`evals/src/agj_evals/race.py`): all contenders x (⚡ startup 20 + 🧪 mock 40 + 🌍 live 40), horse-race track with emojis, medals, 🚫 DQ over the startup budget, history in `evals/race_history.jsonl`.
- 🌍 **Real tests**: Instruction Paths in live mode (real `localharness` + model) and **E2E-01** (`evals/src/agj_evals/e2e.py`) driving the real REPL on a PTY in a sandbox with AGENTS.md.
- 💎 agj-rb honours **AGENTS.md / GEMINI.md** (`lib/agj_rb/instructions.rb`) in REPL, SDK backend and adapter (`chat` kind): **IP mock 2/2 GREEN**. SDK backend now also connects to `localharness` in the background (prompt still ~150 ms).
- 🔬 `docs/FINDINGS.md`: live results (antigravity-ruby-sdk 0.8.3 gets no reply from localharness 0.1.21/0.1.24; the official Python SDK answers "pistacchio e gianduia" from AGENTS.md out of the box).

### Earlier in this release (eval-first)
- 🍨 **Instruction Paths** (eval-first, 🔴 RED on purpose): `evals/instruction_paths/IP-01` (AGENTS.md in Italian) and `IP-02` (GEMINI.md in English), both asking *"Che gelato mi piace?"*: the harness must load the files like agy (mock) and answer in Italian with pistacchio + gianduia (live). `just eval-instructions`. Current score: **0/2 for all four contenders** (ruby adapter has no `chat` kind; rust/python/voice have no adapter).

## [0.2.0] - 2026-12-19

### Added
- 💎 **4th contender `impls/ruby` (`agj-rb`)** on palladius/antigravity-ruby-sdk: REPL (`/gate`, `/status`, `/grants`), pure-Ruby Jev gate (floor, allowlist, fail-closed mapping, ceilings, agy grants, hook denies), SDK backend booted lazily in a background thread with the gate wired into `hooks.before_tool_call`, mock backend, eval adapter. **10/10 Golden Paths green** in mock mode.
- ⚡ **Startup dealbreaker**: time-to-first-prompt measured on a PTY, every run < 1000 ms (`evals/adapters.yaml` `startup_budget_ms`, `evals/src/agj_evals/startup.py`, `just eval-startup`, `impls/ruby/test/startup_test.rb`). agj-rb: ~200 ms.
- 🚦 The eval runner now really executes Golden Paths through each implementation's adapter in a fresh git sandbox (`assert_fs`, follow-ups, grants), writes `evals/out/<ts>.jsonl`.
- 📜 `evals/CONTRACT.md` "Startup Budget" section; `evals/adapters.yaml` declares all contenders.

## [0.1.2] - 2026-12-19

### Changed
- 🧁 Hero image is now "the great language bakeoff" (`docs/aggejjo-hero.jpg`, NB3); the pixel-arcade PNG moved to a lighter JPG gallery.

### Added
- 🏁 README "Other race posters" gallery (`docs/gallery/`: F1, Palio, Pixel arcade, Circus Maximus).

## [0.1.1] - 2026-12-19

### Added
- 📖 `README.md` (vision, Jev traffic-light table, 3-way bakeoff status, quickstart) with a Nano Banana 3 pixel-arcade hero image (`docs/aggejjo-hero.png`).
- 📄 `LICENSE` (Apache-2.0).
- 🧹 `just clean` / `just clean-inspect` recipes.

### Changed
- 🔗 Replaced local absolute paths to the spec with links to the public `palladius/respec` repo.

## [0.1.0] - 2026-11-28

### Added
- Initialized Conductor Spec-Driven Development setup (`conductor/`) for the 3-way Eval-Driven Bakeoff monorepo (`impls/rust`, `impls/python`, `impls/voice-mobile`).
- Added shared evaluation framework (`evals/`) with sandbox fixture, Golden Paths `GP-01`..`GP-10` YAML specs, adapter contract (`evals/CONTRACT.md`), and ATIF-v1.8-compatible runner (`evals/runner.py`).
- Added Phase 0 skeletons with smoke tests for:
  - `impls/rust/` (`agj-rs` Cargo workspace + `worker/` uv project)
  - `impls/python/` (`agj-py` pure Python CLI + `google-antigravity` SDK)
  - `impls/voice-mobile/` (`agj-voice` Flutter Android + Web voice-first multichat app)
- Added root `justfile` for unified testing and cross-implementation benchmarking.
