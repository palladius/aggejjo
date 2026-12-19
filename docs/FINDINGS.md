# 🔬 Findings log (eval-driven development notes)

Raw material for the "eval-driven development" article. Newest first.

## 2026-12-19 — 🍨 AGENTS.md / GEMINI.md: eval first, then code

1. **Eval first, everyone RED.** `IP-01` (AGENTS.md in Italian) and `IP-02` (GEMINI.md in English), both asking *"Che gelato mi piace?"*: 0/2 for all four contenders (ruby adapter had no `chat` kind, the others no adapter at all).
2. **agj-rb GREEN in mock (2/2).** `lib/agj_rb/instructions.rb` loads AGENTS.md + GEMINI.md and sends them as system instructions (agy parity), REPL shows `📜 standing instructions: …`.
3. **Live is where reality bites.** `localharness` installed (PyPI wheel `google-antigravity` 0.1.24, also tried 0.1.21, the version contemporary with antigravity-ruby-sdk 0.8.3):
   - **antigravity-ruby-sdk 0.8.3**: session init works, but after `userInput` the harness sends *nothing* back → `WebSocket read timeout` after 40 s, with every model tried (`gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-flash-latest`, `gemini-4-hydrogen`) and with both harness versions. Adding `types: [MODEL_TYPE_TEXT]` to `ModelConfig` did not help. Errors from the model provider are not surfaced. → upstream bug to file on palladius/antigravity-ruby-sdk.
   - **Official Python SDK (`google-antigravity` 0.1.24)**: same machine, same key. `gemini-4-hydrogen` → clean `HTTP 503 high demand` error (also via raw REST, so it is the model, not the harness). With `model="gemini-3.5-flash"` and `workspaces=[cwd]`, and **no system instructions at all**, it answered: *"Ti piacciono i gusti **pistacchio** e **gianduia**!"* → the official harness already honours AGENTS.md from the workspace.
4. **⚡ Startup still green with the real backend booting**: 124–168 ms time-to-first-prompt while `localharness` spawns and handshakes in the background.

First live Grand Prix: 💎 ruby 60/100 (⚡ 20 + 🧪 40 + 🌍 0), everyone else 0.
