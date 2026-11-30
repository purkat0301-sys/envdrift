"""Safe, line-based auto-fix for `envdrift lint --fix`.

Only formatting is rewritten: spaces around `=`, trailing whitespace and unquoted
values that contain spaces. Key names are never renamed (that would break code),
multi-line values are left as they are, and a duplicate key is only removed when
the caller says which copy to keep.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from .parser import KEY_RE, parse

# Called as choose(key, first_line, other_line) -> "first", "last" or "skip".
Chooser = Callable[[str, int, int], str]


@dataclass
class FixResult:
    text: str
    changes: list[tuple[int, str]] = field(default_factory=list)  # (line, rule fixed)
    skipped: list[tuple[int, str]] = field(default_factory=list)  # (line, reason)


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _fix_line(raw: str) -> tuple[str, list[str]]:
    """Rewrite one single-line `KEY=value` line. Returns (new_line, rules fixed)."""
    fixed: list[str] = []
    body = raw.rstrip()
    if body != raw:
        fixed.append("trailing-whitespace")
    indent = body[: len(body) - len(body.lstrip())]
    s = body.lstrip()
    prefix = ""
    if s.startswith("export "):
        prefix, s = "export ", s[7:].lstrip()
    key, rest = s.split("=", 1)
    if key != key.rstrip() or rest[:1] in (" ", "\t"):
        fixed.append("space-around-equals")
    key, rest = key.strip(), rest.strip()
    if rest[:1] not in ("'", '"'):
        parts = re.split(r"(\s+#.*)$", rest, maxsplit=1)
        value = parts[0].strip()
        comment = parts[1].strip() if len(parts) > 1 else ""
        if " " in value:
            fixed.append("unquoted-space")
            rest = _quote(value) + (" " + comment if comment else "")
    return f"{indent}{prefix}{key}={rest}", fixed


def fix_text(text: str, choose: Optional[Chooser] = None) -> FixResult:
    """Return the fixed text plus a list of what changed and what was left alone."""
    entries, _problems = parse(text)
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    lines = text.lstrip("\ufeff").splitlines()
    trailing_newline = text.endswith(("\n", "\r"))
    res = FixResult(text)

    for e in entries:
        if e.quote == '"' and "\n" in e.value:
            if e.raw != e.raw.rstrip():
                res.skipped.append((e.line, "multi-line value left as is"))
            continue
        new, rules = _fix_line(lines[e.line - 1])
        if rules:
            lines[e.line - 1] = new
            res.changes.extend((e.line, r) for r in rules)
        if not KEY_RE.match(e.key) or e.key != e.key.upper():
            res.skipped.append((e.line, f"{e.key}: key names are never renamed"))

    drop: set[int] = set()
    by_key: dict[str, list[int]] = {}
    for e in entries:
        by_key.setdefault(e.key, []).append(e.line)
    for key, where in by_key.items():
        if len(where) < 2:
            continue
        decision = choose(key, where[0], where[-1]) if choose else "skip"
        if decision == "first":
            gone = where[1:]
        elif decision == "last":
            gone = where[:-1]
        else:
            res.skipped.extend((ln, f"duplicate {key} kept (no choice given)") for ln in where[1:])
            continue
        # A multi-line value spans several physical lines; drop all of them.
        for e in entries:
            if e.key == key and e.line in gone:
                span = e.value.count("\n") + 1 if e.quote == '"' else 1
                drop.update(range(e.line, e.line + span))
                res.changes.append((e.line, "duplicate-key"))

    out = [ln for i, ln in enumerate(lines, start=1) if i not in drop]
    res.text = bom + "\n".join(out) + ("\n" if trailing_newline and out else "")
    res.changes.sort()
    res.skipped.sort()
    return res
