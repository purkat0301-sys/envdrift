from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path

from .parser import Entry, Problem, parse

PLACEHOLDER = re.compile(r"(?i)^(<.*>|your[_-].*|changeme|change[_-]me|todo|xxx+|replace[_-]?me|\*+)$")


def load(path: Path | str, text: str | None = None) -> tuple[list[Entry], list[Problem]]:
    if text is None:
        text = Path(path).read_text(encoding="utf-8")
    return parse(text)


def keymap(entries: list[Entry]) -> dict[str, Entry]:
    out: dict[str, Entry] = {}
    for e in entries:
        out.setdefault(e.key, e)
    return out


def load_ignore(root: Path, extra: list[str] | None = None) -> list[str]:
    pats = list(extra or [])
    f = Path(root) / ".envdriftignore"
    if f.is_file():
        pats += [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    return pats


def ignored(key: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(key, p) for p in patterns)


def lint(entries: list[Entry], problems: list[Problem]) -> list[Problem]:
    out = list(problems)
    seen: dict[str, int] = {}
    for e in entries:
        if e.key in seen:
            out.append(Problem(e.line, "duplicate-key", f"{e.key} already set on line {seen[e.key]}"))
        seen.setdefault(e.key, e.line)
        if e.key != e.key.upper():
            out.append(Problem(e.line, "lowercase-key", f"{e.key} is not UPPER_CASE"))
        if e.raw != e.raw.rstrip():
            out.append(Problem(e.line, "trailing-whitespace", f"trailing whitespace after {e.key}"))
    return sorted(out, key=lambda p: p.line)


@dataclass
class Drift:
    missing: list[str] = field(default_factory=list)      # in example, not in env
    extra: list[str] = field(default_factory=list)        # in env, not in example
    empty: list[str] = field(default_factory=list)        # in env but empty / placeholder
    undocumented: list[str] = field(default_factory=list)  # used in code, not in example
    unused: list[str] = field(default_factory=list)       # in example, never used in code

    def has_errors(self) -> bool:
        return bool(self.missing or self.empty or self.undocumented)


def compare(example: list[Entry], env: list[Entry], ignore: list[str] = ()) -> Drift:
    ex, en = keymap(example), keymap(env)
    d = Drift()
    d.missing = [k for k in ex if k not in en and not ignored(k, ignore)]
    d.extra = [k for k in en if k not in ex and not ignored(k, ignore)]
    d.empty = [k for k, e in en.items() if k in ex and not ignored(k, ignore)
               and (e.value == "" or PLACEHOLDER.match(e.value))]
    return d


# --- code scanning ---------------------------------------------------------

CODE_PATTERNS = [
    re.compile(r"""os\.environ\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]"""),
    re.compile(r"""os\.(?:environ\.get|getenv)\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""),
    re.compile(r"""process\.env\.([A-Za-z_][A-Za-z0-9_]*)"""),
    re.compile(r"""process\.env\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]"""),
    re.compile(r"""import\.meta\.env\.([A-Za-z_][A-Za-z0-9_]*)"""),
    re.compile(r"""Deno\.env\.get\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""),
    re.compile(r"""os\.(?:Getenv|LookupEnv)\(\s*"([A-Za-z_][A-Za-z0-9_]*)\""""),
    re.compile(r"""ENV\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]"""),
    re.compile(r"""ENV\.fetch\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""),
    re.compile(r"""(?:std::)?env::var\(\s*"([A-Za-z_][A-Za-z0-9_]*)\""""),
    re.compile(r"""getenv\(\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]"""),
    re.compile(r"""\$_ENV\[\s*['"]([A-Za-z_][A-Za-z0-9_]*)['"]\s*\]"""),
    re.compile(r"""System\.getenv\(\s*"([A-Za-z_][A-Za-z0-9_]*)\""""),
]
CODE_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte", ".go", ".rb", ".rs",
                 ".php", ".java", ".kt"}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".next", "target", "vendor"}
BUILTIN = {"NODE_ENV", "PATH", "HOME", "PWD", "USER", "SHELL", "TERM", "CI", "LANG", "TMPDIR", "PORT_INDEX",
           "MODE", "DEV", "PROD", "SSR", "BASE_URL"}


def scan_code(root: Path) -> dict[str, list[str]]:
    """Return {VAR: ["file:line", ...]} for env vars referenced in source code."""
    found: dict[str, list[str]] = {}
    root = Path(root)
    for p in sorted(root.rglob("*")):
        if p.suffix not in CODE_SUFFIXES or any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for pat in CODE_PATTERNS:
                for m in pat.finditer(line):
                    var = m.group(1)
                    if var in BUILTIN:
                        continue
                    loc = f"{p.relative_to(root)}:{n}"
                    if loc not in found.setdefault(var, []):
                        found[var].append(loc)
    return found


def code_drift(example: list[Entry], used: dict[str, list[str]], ignore: list[str] = ()) -> Drift:
    ex = keymap(example)
    d = Drift()
    d.undocumented = sorted(k for k in used if k not in ex and not ignored(k, ignore))
    d.unused = [k for k in ex if k not in used and not ignored(k, ignore)]
    return d


def sync_text(example: list[Entry], env_text: str, ignore: list[str] = ()) -> tuple[str, list[str]]:
    """Append keys missing from .env (with the example's value). Never removes or edits lines."""
    env_entries, _ = parse(env_text)
    have = {e.key for e in env_entries}
    added = []
    lines = []
    for e in example:
        if e.key in have or ignored(e.key, ignore) or e.key in added:
            continue
        val = e.value
        if e.quote or any(c in val for c in " #'\"") or "\n" in val:
            val = '"' + val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'
        lines.append(f"{e.key}={val}")
        added.append(e.key)
    if not added:
        return env_text, []
    out = env_text
    if out and not out.endswith("\n"):
        out += "\n"
    out += "\n# added by envdrift sync from the example file\n" + "\n".join(lines) + "\n"
    return out, added


def shell_quote(v: str) -> str:
    return "'" + v.replace("'", "'\"'\"'") + "'"


def export(entries: list[Entry], fmt: str) -> str:
    import json
    km = keymap(entries)
    if fmt == "json":
        return json.dumps({k: e.value for k, e in km.items()}, indent=2)
    if fmt == "shell":
        return "\n".join(f"export {k}={shell_quote(e.value)}" for k, e in km.items())
    if fmt == "docker":
        bad = [k for k, e in km.items() if "\n" in e.value]
        if bad:
            raise ValueError(f"docker --env-file cannot hold multi-line values: {', '.join(bad)}")
        return "\n".join(f"{k}={e.value}" for k, e in km.items())
    if fmt == "github":
        # format for appending to $GITHUB_ENV, safe for multi-line values
        out = []
        for k, e in km.items():
            if "\n" in e.value:
                out.append(f"{k}<<ENVDRIFT_EOF\n{e.value}\nENVDRIFT_EOF")
            else:
                out.append(f"{k}={e.value}")
        return "\n".join(out)
    raise ValueError(f"unknown format {fmt}")


SECRETISH = re.compile(r"(?i)(secret|token|password|passwd|api[_-]?key|private|credential|dsn|auth)")


def make_example(env_text: str, keep_safe_values: bool = True) -> str:
    """Build a .env.example from a real .env: keeps comments and order, blanks values.
    Non-secret values that look like defaults (true/false, numbers, localhost URLs) are kept."""
    out = []
    for raw in env_text.lstrip("\ufeff").splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or "=" not in s:
            out.append(raw)
            continue
        entries, _ = parse(raw)
        if not entries:
            out.append(raw)
            continue
        e = entries[0]
        keep = keep_safe_values and not SECRETISH.search(e.key) and re.match(
            r"^(true|false|yes|no|on|off|\d{1,6}|debug|info|warn|error|development|production|test|"
            r"https?://(localhost|127\.0\.0\.1)(:\d+)?(/\S*)?)$", e.value, re.I) is not None
        prefix = "export " if e.exported else ""
        out.append(f"{prefix}{e.key}={e.value if keep else ''}")
    return "\n".join(out) + "\n"
