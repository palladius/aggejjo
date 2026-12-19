# 💎 agj-rb — Aggejjo in Ruby

The fourth contender of the bakeoff, built on [palladius/antigravity-ruby-sdk](https://github.com/palladius/antigravity-ruby-sdk).

```bash
just run-ruby                      # REPL: prompt in ~0.2 s, SDK boots in background
impls/ruby/bin/agj-rb --mock       # offline echo backend
impls/ruby/bin/agj-rb gate "git push origin main" --p-safe 0.95 --json
impls/ruby/bin/agj-rb threads new -n 3 --parent <id>   # 🧵 programmable threads (~/.agj/state.db, shared with agj-py/agj-rs)
impls/ruby/bin/agj-rb grants add 'command(uv add)'     # 🎟️ agy-syntax grants (~/.agj/config/config.json)
impls/ruby/bin/agj-rb import agy --dry-run             # 📥 read-only preview of what agy config would be imported
just test-ruby                     # unit tests + ⚡ startup dealbreaker
just eval-golden ruby              # ⚡ startup + GP-01..GP-10 through the adapter
```

## ⚡ The startup rule

`bin/agj-rb` reads the clock on its very first line, loads only `reline` + the pure-Ruby gate, draws `💎 agj-rb ❯`, and **then** boots the Antigravity SDK (`require "antigravity"`, `localharness` lookup, `Antigravity::Agent.new`) in a background thread. Only your first message waits for it. Measured on pupurabbux: **~200 ms** time-to-first-prompt on a PTY (budget 1000 ms).

No bundler at runtime, no binary auto-download behind your back (`ANTIGRAVITY_AUTO_DOWNLOAD=false`): if the SDK or `localharness` are missing, `/status` says so and the mock backend answers.

SDK lookup: `$AGJ_SDK_PATH`, then `~/git/antigravity-ruby-sdk/lib`, then the installed gem.

## 🚦 The gate (`lib/agj_rb/gate.rb`)

Pure Ruby, zero deps, < 2 ms per decision: ⛔ floor → ⚪ read-only allowlist → Jev `P_safe` mapping (fail-closed to 🟠) → ceilings (`>> .env`, delete of tracked files, push / deploy / installs) → "Always allow" grants in agy syntax (`command(uv add)`, never for `rm`, `$(…)`, `xargs`, `sh -c`) → external hook denies.

| File | What |
|---|---|
| `bin/agj-rb` | entry point: REPL, `gate`, `adapter` |
| `lib/agj_rb/gate.rb` | the Jev traffic-light gate |
| `lib/agj_rb/repl.rb` | REPL (`/gate`, `/status`, `/grants`, `/help`, `/quit`) |
| `lib/agj_rb/backend.rb` | Antigravity SDK backend (background boot) + mock |
| `lib/agj_rb/approval.rb` | 🟠 / 🔴 approval modal (REPL + scripted eval answerer, same code) |
| `lib/agj_rb/threads.rb` | 🧵 threads: new (multi-spawn, `parent_id`), list, archive, restore, pin, rename, cross-thread inbox |
| `lib/agj_rb/grants.rb` | 🎟️ "Always allow" grants with agy keys/files, guardrails refuse `rm`/`$(…)`/`xargs` |
| `lib/agj_rb/importer.rb` | 📥 `import agy [--dry-run] [--allow]`: never writes into `~/.gemini/` |
| `lib/agj_rb/cli.rb` | `threads` / `grants` / `import` subcommands |
| `lib/agj_rb/adapter.rb` | eval adapter (`evals/CONTRACT.md`), mock mode simulates installs/pushes |
