# Spec — Ruby contender (agj-rb) + ⚡ startup dealbreaker

## Why
Riccardo (2026-12-19): add a Ruby `agy` built on his Antigravity Ruby SDK, and make startup a dealbreaker:
"non voglio un harness che mi fa aspettare più di un secondo prima di aspettare il mio input".

## Requirements
1. `impls/ruby/` (`agj-rb`): REPL, Jev gate with the same pipeline as SPEC.md, SDK backend, eval adapter.
2. **Time-to-first-prompt (TTFP) < 1000 ms on every run**, measured on a PTY from spawn to the first `❯`.
   Applies to ALL contenders (`evals/adapters.yaml` `startup_budget_ms`). One slow run = disqualified.
3. SDK / `localharness` boot must not block the prompt: background thread, first message waits.
4. Never auto-download binaries behind the user's back; degrade to a mock backend with a visible `/status`.

## Notes / spec drift found
- SPEC.md acceptance #3 (Jev timeout → 🟡) and #5 (`git push` at 0.95 → 🟡) contradict the pipeline
  (fail-closed → 🟠, ceiling ≥ 🟠) and GP-06. agj-rb follows the pipeline + Golden Paths.
