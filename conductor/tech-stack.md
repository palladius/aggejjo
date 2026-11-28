# Technology Stack — Aggejjo (`agj`)

## Monorepo Orchestration & Shared Eval Harness
- **Task Runner:** `just` (`justfile` at repo root, starting with `list`)
- **Evaluation Harness (`evals/`):** Python 3.12+ (`uv`), `pytest`, `pyyaml`, JSONL trajectory output (Harbor / ATIF-v1.8 compatible)
- **Versioning:** Root `VERSION` + `CHANGELOG.md` + per-implementation lifecycle metadata

## Implementation 1: `impls/rust/` (`agj-rs`)
- **Language:** Rust (Cargo workspace: `crates/agj`, `crates/gate`, `crates/store`)
- **Key Crates:** `tokio`, `clap`, `ratatui`, `crossterm`, `rusqlite`, `serde`, `serde_json`, `ulid`, `reqwest`
- **Agent Worker (`impls/rust/worker/`):** Thin Python worker managed by `uv` using `google-antigravity` SDK (`Agent`, `LocalAgentConfig`, `LiteRTAgentConfig`, `policy`, hooks, persistence) over stdio JSON-RPC
- **IPC & Storage:** Unix domain socket (`~/.agj/agj.sock`, mode `0600`) + SQLite (`~/.agj/state.db`)

## Implementation 2: `impls/python/` (`agj-py`)
- **Language & Runtime:** Python 3.12+ managed via `uv`
- **Agent Core & Tooling:** `google-antigravity` SDK + `agents-cli` (`google-agents-cli`) for evaluation/scaffolding integration
- **CLI / TUI:** `typer` (or `click`), `rich` / `textual`
- **Storage & HTTP:** `sqlite3`, `httpx`, `pydantic`

## Implementation 3: `impls/voice-mobile/` (`agj-voice`)
- **Frontend / Native App:** Flutter (Dart) targeting both native Android and Web (`localhost`)
- **Voice & Audio:** Microphone push-to-talk (native Android audio + Web/localhost with Linux PulseAudio/Gemini STT fallback)
- **Backend Bridge:** Local Aggejjo HTTP/WebSocket service exposing threads, voice transcription/chat, and Jev traffic-light approval events

## External Services & Models
- **Primary LLM:** Google Gemini via `google-antigravity` SDK (`GEMINI_API_KEY` from env/`.env`), with optional local on-device Gemma 4 via `LiteRTAgentConfig`
- **Risk Judge:** Jev System One (`jev_choice` atomic safe/unsafe probability classification, 500 ms timeout, mockable for deterministic CI evals)
