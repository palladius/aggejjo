# Changelog

All notable changes to **Aggejjo (`agj`)** are documented in this file.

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
