"""A small, forgiving .env parser that keeps line numbers and raw text for linting."""
from __future__ import annotations

import re
from dataclasses import dataclass

KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


@dataclass
class Entry:
    key: str
    value: str
    line: int
    raw: str
    quote: str = ""  # '', "'", '"'
    exported: bool = False


@dataclass
class Problem:
    line: int
    rule: str
    message: str


def _unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")


def parse(text: str) -> tuple[list[Entry], list[Problem]]:
    entries: list[Entry] = []
    problems: list[Problem] = []
    lines = text.lstrip("\ufeff").splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        lineno = i + 1
        i += 1
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        exported = False
        if s.startswith("export "):
            exported, s = True, s[7:].lstrip()
        if "=" not in s:
            problems.append(Problem(lineno, "no-equals", f"line has no '=': {s[:40]!r}"))
            continue
        key, rest = s.split("=", 1)
        if key != key.rstrip() or (rest and rest[0] in " \t"):
            problems.append(Problem(lineno, "space-around-equals", f"spaces around '=' for {key.strip()}"))
        key, rest = key.strip(), rest.strip()
        if not KEY_RE.match(key):
            problems.append(Problem(lineno, "invalid-key", f"invalid key name {key!r}"))
            continue
        quote = ""
        if rest[:1] in ("'", '"'):
            quote = rest[0]
            body = rest[1:]
            end = body.find(quote)
            if quote == '"':
                # find an unescaped closing quote, allowing multi-line values
                buf = body
                while True:
                    m = re.search(r'(?<!\\)"', buf)
                    if m:
                        value = _unescape(buf[:m.start()])
                        after = buf[m.end():].strip()
                        break
                    if i >= len(lines):
                        problems.append(Problem(lineno, "unclosed-quote", f"unclosed \" for {key}"))
                        value, after = _unescape(buf), ""
                        break
                    buf += "\n" + lines[i]
                    i += 1
            else:
                if end == -1:
                    problems.append(Problem(lineno, "unclosed-quote", f"unclosed ' for {key}"))
                    value, after = body, ""
                else:
                    value, after = body[:end], body[end + 1:].strip()
            if after and not after.startswith("#"):
                problems.append(Problem(lineno, "text-after-quote", f"unexpected text after closing quote for {key}"))
        else:
            value = re.split(r"\s+#", rest, maxsplit=1)[0].strip()
            if " " in value:
                problems.append(Problem(lineno, "unquoted-space", f"value of {key} contains spaces; quote it"))
        entries.append(Entry(key, value, lineno, raw, quote, exported))
    return entries, problems
