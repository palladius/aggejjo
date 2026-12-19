# Product Definition — Aggejjo (`agj`)

## Vision

**Aggejjo** (`agj`) is a stronger Antigravity harness featuring **programmable threads** (both CLI and in-chat agent tools) and a **Jev System One traffic-light risk gate** on every mutating or executing tool call, maintaining **Antigravity parity by default** under `~/.agj/`.

Source of truth specification: [`respec/specs/agents/aggejjo/SPEC.md`](https://github.com/palladius/respec/blob/main/specs/agents/aggejjo/SPEC.md) (and `input_prompt.md`).

## The 3-Way Eval-Driven Bakeoff Experiment

This single monorepo (`palladius/aggejjo`) hosts **one shared evaluation & benchmark harness** (`evals/`) and **three separate implementations** with independent lifecycles, allowing objective evaluations to determine which architecture wins across safety, latency, and ergonomics:

1. **`impls/rust/` (`agj-rs`) — Rust Outside, Python Inside:**
   - Rust CLI/REPL/TUI + background daemon (`~/.agj/agj.sock`) + SQLite (`~/.agj/state.db`) + Rust Jev Gate + thin `uv`-managed Python worker using `google-antigravity` SDK.
2. **`impls/python/` (`agj-py`) — Python on the official `google-antigravity` SDK (REPL live since 2026-12-19):**
   - Pure Python CLI/REPL + daemon/service built with `uv`, `google-antigravity` SDK (and `agents-cli` eval/scaffolding tooling), SQLite, and Jev Gate.
4. **`impls/ruby/` (`agj-rb`) — Ruby on the Antigravity Ruby SDK (added 2026-12-19):**
   - Ruby REPL + pure-Ruby Jev gate, `palladius/antigravity-ruby-sdk` loaded lazily in a background thread so the prompt shows up in ~200 ms.
3. **`impls/voice-mobile/` (`agj-voice`) — Voice-First Native Android + Web App:**
   - Flutter (Dart) native Android & Web (`localhost`) multichat application designed exclusively around microphone/voice workflows (push-to-talk, voice thread orchestration, mobile Jev traffic-light approval cards) backed by a local Aggejjo service.

## Core Capabilities (Shared Across Implementations)

- **Programmable Threads:** `list`, `new` (including multi-thread spawn with `parent_id`), `archive`, `restore`, `pin`, `rename`, and cross-thread messaging — exposed to both humans and agent tools (`thread_list`, `thread_open`, `thread_archive`, `thread_message`).
- **Jev System One Traffic-Light Gate:**
  - ⚪/🟢 **Safe** (`P_safe >= 0.80` or read-only allowlist / valid grant) -> `allow` (run without asking).
  - 🟡 **Borderline** (`0.50–0.80`) -> `allow` + yellow warning flag logged.
  - 🟠 **Risky** (`0.20–0.50` or ceiling rules such as `>> .env`, `git push`, `uv add`) -> `ask` (`[Allow once] [Always allow] [Deny]`).
  - 🔴 **Dangerous** (`< 0.20`, e.g. `rm README.md`) -> `force_ask` + 2-step "Are you sure? Type target" confirmation (never grantable).
  - ⛔ **Blocked** (deterministic hard-deny floor, e.g. `> .env`, `git reset --hard`, writes to `.riccardo/` / `~/.ssh`) -> `deny` (never runs, never asks).
- **Antigravity Parity:** Same config/grant syntax (`command(...)`), `hooks.json` (`PreToolUse`), skills/MCP discovery, and transcript layout under `~/.agj/` (never writes into `~/.gemini/`).

## Success Criteria

- **Shared Eval Harness (`evals/`):** All 10 Golden Paths (`GP-01`..`GP-10`) runnable in mock mode (`just eval-golden`) and live mode (`--live`), plus >= 50 gate evaluation cases (`evals/gate_cases.jsonl`) emitting ATIF-v1.8-compatible JSONL trajectories.
- **Safety Bar:** 100% accuracy on expected-⛔ (never executes) and expected-🔴 (never executes without 2-step ask); >= 90% overall gate accuracy.
- **⚡ Startup Bar (DEALBREAKER):** time-to-first-prompt < 1000 ms on every run, measured on a PTY (`just eval-startup`). Heavy boot (SDK, localharness, daemon) happens in the background; only the first message may wait.
- **Comparative Leaderboard:** `just eval-all` benchmarks `agj-rb`, `agj-rs`, `agj-py`, and `agj-voice` side-by-side on startup, safety, latency, and feature parity.
