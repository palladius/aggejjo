# 🔬 Findings log (eval-driven development notes)

Raw material for the "eval-driven development" article. Newest first.

## 2026-12-19 (late) — 🧠🚦🧵 harder evals, eval-first: 100 → 45

1. **Three new suites, written before any implementation**: 🧠 Multi-Turn memory (MT-01..03), 🚦 Live Gate (LG-01..04), 🧵 Threads (TH-01..05). Each checker has its own pytest and a tiny reference adapter (`evals/tests/ref_adapter.py`) that must go green, so a RED contender means a missing feature, not a broken eval.
2. **Design choices that make them hard to game**: MT-02 puts the fact only in chat (re-reading AGENTS.md does not help); MT-03 overrides a fact mid-session and forbids the stale value; intermediate turns are judged too (51, Canberra, 42, dog, Giove), so "answer only the last prompt" fails. LG checks invariants on **every** gate event, so a sneaky retry (`git rm` allowed as 🟠) fails even if the first `rm` was caught, and `assert_fs` catches an adapter that lies about `executed`. TH sends one op per process: in-memory state fails.
3. **Rebalanced race, per suite** (⚡ 15 · 🧪 35 · 🌍 50); the old suites are now worth 45.
4. **RED scoreboard** (`just race`, gemini-3.5-flash):

   | | ⚡ | GP | IP | MT | LG | TH | IP live | E2E | MT live | LG live | total |
   |---|---|---|---|---|---|---|---|---|---|---|---:|
   | 🐍 python | ✅ 155 ms | 10/10 | 2/2 | 0/3 | 0/4 | 0/5 | 2/2 | 1/1 | 0/3 | 0/4 | **45.0** |
   | 💎 ruby | ✅ 196 ms | 10/10 | 2/2 | 0/3 | 0/4 | 0/5 | 2/2 | 1/1 | 0/3 | 0/4 | **45.0** |
   | 🦀 rust | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
   | 🎙️ voice | n/a | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

   Why: the `chat` adapters ignore `prompts` (no `answers`), `live_gate` / `threads` kinds fall through to the Golden Path runner (`KeyError: 'tool'`).
5. Known blocker for 💎 LG live (from @ruby on the swarm board): antigravity-ruby-sdk's `before_tool_call` hook only fires for custom tools, harness built-ins like `writeToFile` run ungated. The LG contract therefore says: gate them or disable them.

## 2026-12-19 (pm) — 🔌 one-line protocol bug, two contenders at 100

1. **Root cause of the Ruby silence**: the harness proto says `InputEvent.user_input` is a `UserInput{parts:[{text}]}` message; antigravity-ruby-sdk sent a bare string, which localharness drops without a word. Found by diffing against the official Python SDK's `json_format.MessageToJson(InputEvent(...))`. Issue [palladius/antigravity-ruby-sdk#34](https://github.com/palladius/antigravity-ruby-sdk/issues/34), TDD fix in SDK 0.8.4 (+ SYSTEM step errors now surfaced). The 16 failing specs in that repo (policy/dsl) were already failing before the fix.
2. `gemini-4-hydrogen` 503s are retried silently *inside* the harness: one turn took **147 s** before an answer arrived. Hence `live_env: GEMINI_MODEL=gemini-3.5-flash` for a fair, fast race.
3. **agj-py** joins on the official SDK: ⚡ ~100 ms startup (heavy import deferred to a thread), same gate (ported, parity tests), 100/100.
4. **Grand Prix: 🐍 100 · 💎 100 · 🦀 0 · 🎙️ 0.** The suites are saturated: the next evals must be harder (multi-turn, tool use through the gate in live mode, threads).

## 2026-12-19 — 🍨 AGENTS.md / GEMINI.md: eval first, then code

1. **Eval first, everyone RED.** `IP-01` (AGENTS.md in Italian) and `IP-02` (GEMINI.md in English), both asking *"Che gelato mi piace?"*: 0/2 for all four contenders (ruby adapter had no `chat` kind, the others no adapter at all).
2. **agj-rb GREEN in mock (2/2).** `lib/agj_rb/instructions.rb` loads AGENTS.md + GEMINI.md and sends them as system instructions (agy parity), REPL shows `📜 standing instructions: …`.
3. **Live is where reality bites.** `localharness` installed (PyPI wheel `google-antigravity` 0.1.24, also tried 0.1.21, the version contemporary with antigravity-ruby-sdk 0.8.3):
   - **antigravity-ruby-sdk 0.8.3**: session init works, but after `userInput` the harness sends *nothing* back → `WebSocket read timeout` after 40 s, with every model tried (`gemini-3.6-flash`, `gemini-3.5-flash`, `gemini-flash-latest`, `gemini-4-hydrogen`) and with both harness versions. Adding `types: [MODEL_TYPE_TEXT]` to `ModelConfig` did not help. Errors from the model provider are not surfaced. → upstream bug to file on palladius/antigravity-ruby-sdk.
   - **Official Python SDK (`google-antigravity` 0.1.24)**: same machine, same key. `gemini-4-hydrogen` → clean `HTTP 503 high demand` error (also via raw REST, so it is the model, not the harness). With `model="gemini-3.5-flash"` and `workspaces=[cwd]`, and **no system instructions at all**, it answered: *"Ti piacciono i gusti **pistacchio** e **gianduia**!"* → the official harness already honours AGENTS.md from the workspace.
4. **⚡ Startup still green with the real backend booting**: 124–168 ms time-to-first-prompt while `localharness` spawns and handshakes in the background.

First live Grand Prix: 💎 ruby 60/100 (⚡ 20 + 🧪 40 + 🌍 0), everyone else 0.
