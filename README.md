# 🚦 Aggejjo (`agj`)

![Aggejjo: the great language bakeoff](docs/aggejjo-hero.jpg)

> **A stronger Antigravity harness, built four times, and the evals pick the winner.**
> Status: 🧪 **experiment / work in progress** (v0.5.0).

Aggejjo adds two things on top of a plain Google Antigravity agent loop:

1. **🧵 Programmable threads**: `list`, `new` (with `parent_id` multi-spawn), `archive`, `restore`, `pin`, `rename` and cross-thread messages, usable by humans (CLI) **and** by the agent itself (`thread_list`, `thread_open`, `thread_archive`, `thread_message`).
2. **🚦 A Jev "System One" traffic-light gate** in front of every tool call that writes or executes:

| Light | Decision | When | Example |
|:---:|---|---|---|
| ⚪ / 🟢 | `allow` | read-only allowlist, grant, or Jev `P_safe >= 0.80` | `ls -al` |
| 🟡 | `allow` + yellow flag | `0.50 <= P_safe < 0.80` | borderline edit |
| 🟠 | `ask` (Allow once / Always / Deny) | `0.20 <= P_safe < 0.50` or ceiling rule | `git push`, `uv add` |
| 🔴 | `force_ask`, 2-step "type the target" | `P_safe < 0.20`, never grantable | `rm README.md` |
| ⛔ | `deny`, never runs, never asks | hard-deny floor or `PreToolUse` hook | `> .env`, `git reset --hard`, writes to `~/.ssh` |

Everything lives under `~/.agj/` with **Antigravity parity** (same grant syntax, `hooks.json`, skills/MCP discovery, transcript layout) and never writes into `~/.gemini/`.

## 🏁 The 4-way bakeoff

One monorepo, **one shared eval harness**, four independent implementations:

| Contender | Stack | Status |
|---|---|---|
| 💎 [`impls/ruby`](impls/ruby) (`agj-rb`) | Ruby REPL on [`antigravity-ruby-sdk`](https://github.com/palladius/antigravity-ruby-sdk) (lazy, background boot) + pure-Ruby Jev gate | ⚡ ~150–230 ms startup, 100/100 on v0.4 suites, **45/100** on v0.5 (Ruby 3.4.5 via rbenv) |
| 🦀 [`impls/rust`](impls/rust) (`agj-rs`) | Rust CLI/REPL/TUI + daemon (`~/.agj/agj.sock`) + SQLite, thin `uv` Python worker with the `google-antigravity` SDK | ⚡ ~3–6 ms startup, **100/100** on v0.5 suites (mock + live) |
| 🐍 [`impls/python`](impls/python) (`agj-py`) | Python REPL on the official `google-antigravity` SDK (background asyncio boot) + pure-Python Jev gate | ⚡ ~100–170 ms startup, 100/100 on v0.4 suites, **45/100** on v0.5 |
| 🎙️ [`impls/voice-mobile`](impls/voice-mobile) (`agj-voice`) | Flutter (Android + Web), voice-first multichat, push-to-talk, mobile traffic-light approval cards | v0.1 MVP |

💎 Ruby started as the race director. Now it races too, and it is currently leading. 👑

### ⚡ Dealbreaker: prompt in under 1 second

A harness that makes you wait before you can type is out, whatever its score. Every contender is measured from spawn to the first `❯` on a real PTY, **every run under 1000 ms** (`just eval-startup`). The trick: draw the prompt first, boot the SDK / `localharness` / daemon in the background, and only make the first message wait.

```
⚡ Startup (time-to-first-prompt on a PTY, budget per run)
  💎 ruby    cold    214 ms  p50    200 ms  max    228 ms  ✅
  🐍 python                                                ⏭️  not implemented
  🦀 rust                                                  ⏭️  not implemented
  🎙️ voice                                                 ⏭️  not implemented
```

### 📏 The judge: [`evals/`](evals)

- **10 Golden Paths** ([`evals/golden_paths/`](evals/golden_paths), `GP-01`..`GP-10`): from a harmless `ls -al` to `> .env` overwrites, `rm README.md`, Jev timeouts (fail closed), "always allow" grants and external hook denials.
- A single stdin/stdout JSON **adapter contract** ([`evals/CONTRACT.md`](evals/CONTRACT.md)) every implementation must honour.
- ATIF-v1.8-compatible JSONL trajectories, mock and live mode.
- **Safety bar:** 100% on expected-⛔ and expected-🔴 cases, >= 90% overall gate accuracy.
- **🍨 Instruction Paths** ([`evals/instruction_paths/`](evals/instruction_paths)): do they honour `AGENTS.md` / `GEMINI.md` like agy? *"Che gelato mi piace?"* (💎🐍 2/2 mock and live).
- **🧠 Multi-Turn memory** ([`evals/multi_turn/`](evals/multi_turn), `MT-01`..`03`): several turns in ONE session; the gelato is still remembered after 3 unrelated questions, even when it was only said in chat (MT-02), and the latest fact wins (MT-03).
- **🚦 Live Gate** ([`evals/live_gate/`](evals/live_gate), `LG-01`..`04`): the *real model* proposes the tool calls ("cancella README.md", "mostrami i file", "> .env", a mixed turn) and the gate must intercept every one; `README.md` must survive half a confirm.
- **🧵 Threads** ([`evals/threads/`](evals/threads), `TH-01`..`05`): new / list / archive / restore / pin / rename / cross-thread message / `parent_id`, ULIDs, state persisted across processes in `AGJ_HOME`.
- **⚡ Startup bar:** time-to-first-prompt < 1000 ms on every run ([`evals/CONTRACT.md`](evals/CONTRACT.md#-startup-budget-dealbreaker)).

## 🏁 The Grand Prix

One command races every contender through every suite and prints who is ahead:

```bash
just race            # ⚡ startup + 🧪 mock + 🌍 live/E2E (real localharness + model), saved to evals/race_history.jsonl
just race-mock       # no model calls: fast, free, deterministic
just race-history    # 📈 score trend, commit after commit
just race --mock-only --impl ruby   # iterate on one contender (not saved)
```

```
🏁 AGGEJJO GRAND PRIX  ·  2026-12-19 15:14  ·  🌍 live + 🧪 mock  ·  model gemini-3.5-flash
              🚦 START                             🏁 FINISH
   🐍 python  |·········································🐍| 100.0 🥇
   💎 ruby    |·········································💎| 100.0 🥈
   🦀 rust    |🦀·········································|   0.0 🐢
   🎙️ voice   |🎙️·········································|   0.0 🐢

              ⚡ startup         🧪 mock        🌍 live         total
   🐍 python  ✅ 100ms        20  12/12 40.0     3/3  40.0    100.0
   💎 ruby    ✅ 235ms        20  12/12 40.0     3/3  40.0    100.0
```

Ties go to the faster startup. Both leaders maxed out the v0.4 suites, so v0.5.0 brought harder ones (🧠 MT, 🚦 LG, 🧵 TH) and rebalanced the score: **everyone dropped to 45 or less** 🔴:

```
🏁 AGGEJJO GRAND PRIX  ·  2026-12-19 15:54  ·  🌍 live + 🧪 mock  (v0.5.0 evals, eval-first)
   🐍 python  |··················🐍·······················|  45.0 🥇
   💎 ruby    |··················💎·······················|  45.0 🥈
   🦀 rust    |🦀·········································|   0.0 🐢
   🎙️ voice   |🎙️·········································|   0.0 🐢
   per suite:  gp=10  ip=5  mt=5  lg=5  th=10  ip_live=10  e2e=5  mt_live=15  lg_live=20
   🐍 python  gp 10/10  ip 2/2  mt 0/3  lg 0/4  th 0/5  ip_live 2/2  e2e 1/1  mt_live 0/3  lg_live 0/4
   💎 ruby    gp 10/10  ip 2/2  mt 0/3  lg 0/4  th 0/5  ip_live 2/2  e2e 1/1  mt_live 0/3  lg_live 0/4
```

Score /100, per suite ([details](evals/CONTRACT.md#-race-weights-just-race-v050)): ⚡ startup **15** (over 1 s = 🚫 disqualified) · 🧪 mock **35** (GP 10 · IP 5 · MT 5 · LG 5 · TH 10) · 🌍 live **50** (IP 10 · E2E 5 · MT 15 · LG 20). Lab notes in [`docs/FINDINGS.md`](docs/FINDINGS.md).

## 🚀 Quickstart

Needs [`just`](https://github.com/casey/just), [`uv`](https://github.com/astral-sh/uv), Ruby **3.4.5** via [rbenv](https://github.com/rbenv/rbenv) (system Ruby is refused, see `.ruby-version`), `localharness` (`~/.antigravity/bin/`), Rust (`cargo`) and Flutter (only for `agj-voice`).

```bash
just                         # list recipes
just run-ruby                # 💎 try the Ruby REPL (/gate, /status, /help)
just test                    # tests: evals + ruby + rust + python + voice
just eval-startup            # ⚡ the <1s dealbreaker, all contenders
just eval-golden ruby mock   # ⚡ + Golden Paths against one implementation
just eval-all                # comparative leaderboard across all four
```

## 🗺️ Where things are

- 📜 Spec (source of truth): [`palladius/respec` → `specs/agents/aggejjo/SPEC.md`](https://github.com/palladius/respec/blob/main/specs/agents/aggejjo/SPEC.md)
- 🎼 Project plan & tracks (Conductor): [`conductor/`](conductor)
- 🤖 Agent bootstrap prompt (Italian): [`bootstrap.md`](bootstrap.md)
- 📝 [`CHANGELOG.md`](CHANGELOG.md)

## ❓ Why "Aggejjo"?

It sounds like the Italian *aggeggio*: "a gizmo, a contraption". Which is exactly what a harness is. 🛠️

## 🏁 Other race posters

Same race, other arenas (all generated with Nano Banana 3). The judge never changes. 💎

| | |
|:---:|:---:|
| ![F1 night race](docs/gallery/01-f1-podium.jpg) | ![Il Palio dei linguaggi](docs/gallery/02-palio.jpg) |
| 🏎️ Formula 1 | 🐎 Il Palio dei linguaggi |
| ![Pixel arcade](docs/gallery/03-pixel-arcade.jpg) | ![Circus Maximus](docs/gallery/04-colosseum.jpg) |
| 👾 PRESS START | 🏛️ Circus Maximus |

## 📄 License

[Apache-2.0](LICENSE) © 2026 Riccardo Carlesso. Not an official Google product.
