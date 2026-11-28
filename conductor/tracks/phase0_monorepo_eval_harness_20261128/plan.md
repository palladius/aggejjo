# Implementation Plan — Phase 0: Monorepo Scaffold & Shared Eval Harness

## Phase 1: Root Monorepo & Shared Eval Harness (TDD)
- [x] Task: Create root `VERSION`, `CHANGELOG.md`, `.gitignore`, `justfile` (starting with `list`)
- [x] Task: Create `evals/fixtures/sandbox/` and all 10 Golden Path YAML files (`GP-01`..`GP-10`)
- [x] Task: Write `evals/CONTRACT.md` and `evals/pyproject.toml`
- [x] Task: RED — Write `evals/tests/test_harness.py` validating Golden Paths schema, fixture, and ATIF-v1.8 runner output
- [x] Task: GREEN — Implement `evals/src/agj_evals/runner.py` to load Golden Paths, validate adapter output, and emit ATIF-v1.8 JSONL reports

## Phase 2: Three Independent Implementation Skeletons
- [x] Task: Scaffold `impls/rust/` Cargo workspace (`crates/agj`, `crates/gate`, `crates/store`) + `impls/rust/worker/` `uv` skeleton with smoke tests
- [x] Task: Scaffold `impls/python/` `uv` project (`agj-py`) with CLI entry point and smoke `pytest`
- [x] Task: Scaffold `impls/voice-mobile/` Flutter project (`agj-voice`, Android + Web) with smoke widget test

## Phase 3: Verification & Checkpoint
- [x] Task: Run `just test` and verify all smoke tests pass across root `evals/` and all 3 implementations
- [x] Task: Commit Phase 0 atomically and prepare the 3 parallel implementation tracks / Swarm briefs
