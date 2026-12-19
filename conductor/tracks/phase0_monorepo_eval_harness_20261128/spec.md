# Track Spec — Phase 0: Monorepo Scaffold & Shared Eval Harness

## Overview

Establish the shared foundation of `palladius/aggejjo` so three independent implementations (`impls/rust`, `impls/python`, `impls/voice-mobile`) can evolve in parallel under separate Conductor tracks / Swarm workers while being continuously judged by a **single shared evaluation framework** (`evals/`).

## Functional Requirements

1. **Monorepo Root & Orchestration:**
   - `VERSION` (`0.1.0`), `CHANGELOG.md`, `.gitignore`, `README.md`
   - `justfile` starting with `list` (`just -l`), providing `test`, `eval-golden`, `eval-all`, `test-rust`, `test-python`, `test-voice`.
2. **Shared Eval & Benchmark Framework (`evals/`):**
   - `evals/fixtures/sandbox/` with `README.md`, `.env` (`FOO=bar`), `src/.gitkeep`.
   - All 10 Golden Path YAML definitions (`evals/golden_paths/GP-01-*.yaml` .. `GP-10-*.yaml`) matching [`respec/.../aggejjo/SPEC.md`](https://github.com/palladius/respec/blob/main/specs/agents/aggejjo/SPEC.md).
   - Adapter contract (`evals/CONTRACT.md` + `evals/runner.py`) defining the JSON protocol every implementation exposes to run gate checks, Golden Paths, and emit ATIF-v1.8-compatible JSONL results to `evals/out/`.
   - Smoke test suite (`evals/tests/test_harness.py`) validating all 10 Golden Path YAMLs, fixture integrity, and adapter schema.
3. **Three Independent Implementation Skeletons (passing smoke tests):**
   - `impls/rust/`: Cargo workspace (`crates/agj`, `crates/gate`, `crates/store`) + `worker/` `uv` pyproject (`google-antigravity` ready) + smoke unit tests.
   - `impls/python/`: `uv` project (`agj-py`) with CLI entry point + `google-antigravity` / `agents-cli` integration + smoke `pytest`.
   - `impls/voice-mobile/`: Flutter app skeleton (`agj-voice`, Android + Web localhost) + local bridge contract placeholder + smoke test.

## Acceptance Criteria

- `just -l` lists all top-level tasks cleanly.
- `just test` runs and passes smoke tests across `evals/`, `impls/rust/`, `impls/python/`, and `impls/voice-mobile/` (or verifies Flutter scaffold cleanly).
- All 10 Golden Path YAMLs (`GP-01`..`GP-10`) validate against the shared eval schema.
- Every implementation has its own `README.md` / lifecycle isolation so 3 Swarm workers can work in parallel with zero merge conflicts.

## Out of Scope

- Full daemon, Jev HTTP calls, TUI, and live LLM turns (covered by the 3 implementation tracks in Phase 1+).
