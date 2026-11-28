# Product Guidelines — Aggejjo (`agj`)

## Core Design Principles

1. **Antigravity Parity by Default:** When a behaviour is not explicitly overridden by `SPEC.md`, match Antigravity's exact semantics, JSON schemas, grant syntax (`tool(arg)`), hook protocol (`PreToolUse` stdin/stdout JSON), and transcript structure — rooted at `~/.agj/` instead of `~/.gemini/`. Never write to `~/.gemini/`.
2. **Defense in Depth & Fail-Closed Safety:**
   - Policy enforcement lives outside the agent worker loop (daemon/service boundary).
   - Hard-deny floor rules (⛔) are deterministic and can never be overridden by Jev or user grants.
   - Destructive binaries (`rm`, `git rm`, `truncate`, `dd`, `shred`) and shell expansion shapes (`$(...)`, backticks, `eval`, `xargs`, `sh -c`) are never grantable.
   - Jev timeouts or errors fail closed to 🟠 (`ask`), never 🟢/🟡.
3. **Foundry Isolation:** Never write implementation code inside `/home/riccardo/git/respec`. All code, tests, and evals live in `/home/riccardo/git/aggejjo`.
4. **Shared Eval Contract:** Every implementation (`impls/rust`, `impls/python`, `impls/voice-mobile`) MUST implement the shared eval adapter contract so `evals/` can test all three identically without per-implementation test forks.

## UX & Voice/Tone Guidelines

- **CLI (`agj-rs`, `agj-py`):**
  - Fast, scannable output with traffic-light emoji prefix per tool call (e.g., `🟢 run_command  rm -rf build/  P_safe=0.91`).
  - Machine-readable `--json` flag everywhere and `--ai-help` for agent consumers.
  - Non-TTY mode never hangs: 🟠/🔴 exit with code `4` and reason; 🟡 runs and logs warning to stderr.
- **Voice-Mobile (`agj-voice`):**
  - Designed for one-handed phone ergonomics and microphone-first interaction (large push-to-talk trigger, live transcript pill, swipeable multi-thread switcher).
  - Jev risk prompts render as unmistakable color-coded cards (🟠 3-button sheet; 🔴 2-step confirmation with explicit target verification).
  - Must run cleanly in browser on `localhost` at mobile portrait viewports (e.g., `412x915`) using deterministic `LayoutBuilder` auto-fit, with server-side Linux mic fallback (`ffmpeg` PulseAudio) when browser `getUserMedia` is unavailable on HTTP.
