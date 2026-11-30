# Roadmap

One improvement ships every week.

- **Week 1:** ✅ shipped in 0.2.0 (2026-11-30): `lint --fix` (spaces around `=`, quoting, duplicates with confirmation) and a `.pre-commit-hooks.yaml`.
- **Week 2:** typed examples: `# type: url|int|bool|email` comments in `.env.example` validated against real values.
- **Week 3:** monorepo mode: check every `apps/*/.env.example` in one run; Markdown summary for pull requests.
- **Week 4:** variable expansion (`${A}`, `${A:-default}`), `docker-compose.yml` env scan, PyPI release.
