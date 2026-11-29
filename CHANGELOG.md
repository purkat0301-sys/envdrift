# Changelog

## Unreleased

### Changed
- CI: GitHub Actions are pinned to commit SHAs, and third-party Python packages are installed with `constraints-ci.txt` (exact versions, regenerated with `uv pip compile`). No code change.

## 0.1.0 - 2026-11-29

### Added
- `check` (default): MISSING / EMPTY / EXTRA against `.env.example`, multiple env files, `--strict`, `--json`.
- Code scan for 9 languages with UNDOCUMENTED / UNUSED reports (`check --code`, `scan`).
- `sync`, `init`, `lint` (stdin), `export` (json, shell, docker, github).
- Glob ignore lists and `.envdriftignore`.
- Example app and 15 tests.
