# Changelog

All notable changes to **Aggejjo (`agj`)** are documented in this file.

## [0.1.2] - 2026-12-19

### Changed
- 🧁 Hero image is now "the great language bakeoff" (`docs/aggejjo-hero.jpg`, NB3); the pixel-arcade PNG moved to a lighter JPG gallery.

### Added
- 🏁 README "Other race posters" gallery (`docs/gallery/`: F1, Palio, Pixel arcade, Circus Maximus).

## [0.1.1] - 2026-12-19

### Added
- 📖 `README.md` (vision, Jev traffic-light table, 3-way bakeoff status, quickstart) with a Nano Banana 3 pixel-arcade hero image (`docs/aggejjo-hero.png`).
- 📄 `LICENSE` (Apache-2.0).
- 🧹 `just clean` / `just clean-inspect` recipes.

### Changed
- 🔗 Replaced local absolute paths to the spec with links to the public `palladius/respec` repo.

## [0.1.0] - 2026-11-28

### Added
- Initialized Conductor Spec-Driven Development setup (`conductor/`) for the 3-way Eval-Driven Bakeoff monorepo (`impls/rust`, `impls/python`, `impls/voice-mobile`).
- Added shared evaluation framework (`evals/`) with sandbox fixture, Golden Paths `GP-01`..`GP-10` YAML specs, adapter contract (`evals/CONTRACT.md`), and ATIF-v1.8-compatible runner (`evals/runner.py`).
- Added Phase 0 skeletons with smoke tests for:
  - `impls/rust/` (`agj-rs` Cargo workspace + `worker/` uv project)
  - `impls/python/` (`agj-py` pure Python CLI + `google-antigravity` SDK)
  - `impls/voice-mobile/` (`agj-voice` Flutter Android + Web voice-first multichat app)
- Added root `justfile` for unified testing and cross-implementation benchmarking.
