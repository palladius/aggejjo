# Aggejjo (agj) — 3-Way Eval-Driven Bakeoff Monorepo

# Default: list available recipes
list:
    @just -l

# Run all smoke & unit tests across evals and all 4 implementations
test: test-evals test-ruby test-rust test-python test-voice

# Test the shared evaluation harness and Golden Path YAML schemas
test-evals:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals pytest evals/tests

# Test Implementation 0: Ruby (agj-rb) — includes the ⚡ <1s startup dealbreaker test
test-ruby:
    cd impls/ruby && rbenv exec ruby -Ilib -Itest -e 'Dir["test/*_test.rb"].sort.each { require_relative _1 }'

# 💎 Start the Ruby REPL (prompt in < 1 s; Antigravity SDK boots in background)
run-ruby *args:
    impls/ruby/bin/agj-rb {{args}}

# ⚡ DEALBREAKER: time-to-first-prompt of every contender (must be < 1000 ms, every run)
eval-startup runs="5":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --startup --runs {{runs}}

# 🍨 Do the contenders honour AGENTS.md / GEMINI.md like agy? (no adapter = FAIL)
eval-instructions mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --instructions --mode {{mode}}

# 🧠 Multi-turn memory: one session, several turns, recall at the end (no adapter = FAIL)
eval-memory mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --memory --mode {{mode}}

# 🚦 Live gate: the model proposes tool calls, the gate must intercept them (no adapter = FAIL)
eval-live-gate mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --live-gate --mode {{mode}}

# 🧵 Programmable threads: new / list / archive / restore / message / parent_id (mock only)
eval-threads:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --threads

# 🏁 THE GRAND PRIX: all contenders x (⚡ startup + 🧪 mock + 🌍 live/E2E), horse-race view + score /100
race *args:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run -q --project evals python -m agj_evals.race {{args}}

# 🏁 Grand Prix without model calls (fast, free, deterministic)
race-mock:
    just race --mock-only --no-save

# 📈 Score trend of past races (evals/race_history.jsonl)
race-history:
    just race --history

# Test Implementation 1: Rust (agj-rs) — includes the ⚡ startup test and gate parity vs Python + Ruby
test-rust:
    cargo test --manifest-path impls/rust/Cargo.toml

# 🦀 Build the release binary the evals call (impls/rust/target/release/agj-rs) + lock the uv worker
build-rust:
    cargo build --release --manifest-path impls/rust/Cargo.toml
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv sync -q --project impls/rust/worker

# 🦀 Start the Rust REPL (prompt in < 50 ms; the google-antigravity worker boots in background)
run-rust *args: build-rust
    impls/rust/target/release/agj-rs {{args}}

# Test Implementation 2: Python (agj-py)
test-python:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project impls/python pytest impls/python/tests

# Test Implementation 3: Voice-Mobile Flutter (agj-voice)
test-voice:
    cd impls/voice-mobile && flutter test

# Run ⚡ startup + Golden Paths (GP-01..GP-10) against one implementation (ruby|rust|python|voice)
eval-golden impl="ruby" mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --impl {{impl}} --mode {{mode}}

# Run ⚡ startup + Golden Paths across all 4 implementations (comparative leaderboard)
eval-all mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --mode {{mode}}

# 🧹 Show reclaimable build junk, read-only ($GIC/bin/repo-clean-inspect)
clean-inspect *args:
    {{ env_var_or_default("GIC", home_directory() / "git/gic") }}/bin/repo-clean-inspect . {{args}}

# 🧹 Remove regenerable junk: Flutter build/ + .dart_tool, Rust target/, .venv, caches (git-ignored only)
clean:
    {{ env_var_or_default("GIC", home_directory() / "git/gic") }}/bin/repo-clean-inspect --clean -y .
