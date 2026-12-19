# Implementation Plan — Ruby contender + startup dealbreaker

## Phase 1: Ruby contender (TDD)
- [x] Task: Pure-Ruby gate `lib/agj_rb/gate.rb` + `test/gate_test.rb` (floor, allowlist, mapping, ceilings, grants, hooks)
- [x] Task: Eval adapter `lib/agj_rb/adapter.rb` + `test/adapter_test.rb` (GP-03/04/05/07 end-to-end)
- [x] Task: REPL + SDK backend booted in background (`lib/agj_rb/repl.rb`, `lib/agj_rb/backend.rb`, `bin/agj-rb`)

## Phase 2: ⚡ Startup dealbreaker
- [x] Task: `test/startup_test.rb` (PTY, real backend, every run < 1000 ms)
- [x] Task: `evals/adapters.yaml` + `evals/src/agj_evals/startup.py` + `evals/tests/test_startup.py`, `just eval-startup`
- [x] Task: Runner executes Golden Paths through adapters in a git sandbox; ruby 10/10 green

## Phase 3: Docs & checkpoint
- [x] Task: CONTRACT.md "Startup Budget", READMEs, CHANGELOG 0.2.0, `just test` green
