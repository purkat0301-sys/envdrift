# Changelog

## Unreleased

## 0.2.0 - 2026-11-30

### Added
- `lint --fix`: rewrites spaces around `=`, trailing whitespace and unquoted values containing spaces (double-quoted, with `\` and `"` escaped). Key names and multi-line values are never changed.
- Duplicate keys are removed only with a choice: `--dedupe first|last`, or an interactive prompt that shows line numbers, never values. Without a choice they are reported and kept.
- `lint --dry-run`: lists the fixes without writing; exits 1 if any fix is pending.
- `lint --fix -` reads stdin and prints the fixed text.
- `.pre-commit-hooks.yaml` with `envdrift-lint` and `envdrift-lint-fix` (both skip `.env.example`).
- 11 new tests (26 in total).

### Changed
- CI: GitHub Actions are pinned to commit SHAs, and third-party Python packages are installed with `constraints-ci.txt` (exact versions, regenerated with `uv pip compile`). No code change.

## 0.1.0 - 2026-11-29

### Added
- `check` (default): MISSING / EMPTY / EXTRA against `.env.example`, multiple env files, `--strict`, `--json`.
- Code scan for 9 languages with UNDOCUMENTED / UNUSED reports (`check --code`, `scan`).
- `sync`, `init`, `lint` (stdin), `export` (json, shell, docker, github).
- Glob ignore lists and `.envdriftignore`.
- Example app and 15 tests.
