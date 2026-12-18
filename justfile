# Aggejjo (agj) — 3-Way Eval-Driven Bakeoff Monorepo

# Default: list available recipes
list:
    @just -l

# Run all smoke & unit tests across evals and all 3 implementations
test: test-evals test-rust test-python test-voice

# Test the shared evaluation harness and Golden Path YAML schemas
test-evals:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals pytest evals/tests

# Test Implementation 1: Rust (agj-rs)
test-rust:
    cargo test --manifest-path impls/rust/Cargo.toml

# Test Implementation 2: Python (agj-py)
test-python:
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project impls/python pytest impls/python/tests

# Test Implementation 3: Voice-Mobile Flutter (agj-voice)
test-voice:
    cd impls/voice-mobile && flutter test

# Run Golden Paths (GP-01..GP-10) in mock mode against a target implementation (rust|python|voice)
eval-golden impl="rust" mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --impl {{impl}} --mode {{mode}}

# Run Golden Paths across all 3 implementations and print comparative leaderboard
eval-all mode="mock":
    UV_CACHE_DIR=/tmp/uv-cache UV_LINK_MODE=copy UV_INDEX_URL=https://pypi.org/simple uv run --project evals python -m agj_evals.runner --all --mode {{mode}}

# 🧹 Show reclaimable build junk, read-only ($GIC/bin/repo-clean-inspect)
clean-inspect *args:
    {{ env_var_or_default("GIC", home_directory() / "git/gic") }}/bin/repo-clean-inspect . {{args}}

# 🧹 Remove regenerable junk: Flutter build/ + .dart_tool, Rust target/, .venv, caches (git-ignored only)
clean:
    {{ env_var_or_default("GIC", home_directory() / "git/gic") }}/bin/repo-clean-inspect --clean -y .
