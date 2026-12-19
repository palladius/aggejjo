# Changelog

All notable changes to **Aggejjo (`agj`)** are documented in this file.

## [Unreleased]

### Added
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
