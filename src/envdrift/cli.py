from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import (code_drift, compare, export, lint, load, load_ignore, make_example, scan_code, sync_text)

RED, YEL, GRN, DIM, RST = "\033[31m", "\033[33m", "\033[32m", "\033[2m", "\033[0m"


def _c(color, s, on):
    return f"{color}{s}{RST}" if on else s


def _read(path: str) -> tuple[str, str]:
    if path == "-":
        return "<stdin>", sys.stdin.read()
    return path, Path(path).read_text(encoding="utf-8")


def cmd_check(a) -> int:
    color = a.color
    ignore = load_ignore(Path(a.root), a.ignore)
    ex_path = Path(a.example)
    if not ex_path.is_file():
        print(f"example file not found: {ex_path} (create one with: envdrift init > {ex_path})", file=sys.stderr)
        return 2
    example, _ = load(ex_path)
    report = {"example": str(ex_path), "files": [], "code": None}
    failed = False
    for env_path in a.env:
        if not Path(env_path).is_file():
            report["files"].append({"env": env_path, "error": "not found"})
            if not a.json:
                print(_c(YEL, f"! {env_path} not found (skipped)", color))
            continue
        env, _ = load(env_path)
        d = compare(example, env, ignore)
        failed |= d.has_errors() or (a.strict and bool(d.extra))
        report["files"].append({"env": env_path, "missing": d.missing, "extra": d.extra, "empty": d.empty})
        if not a.json:
            ok = not (d.missing or d.empty or d.extra)
            print(_c(GRN if ok else (RED if d.has_errors() else YEL), f"{'✓' if ok else '✗'} {env_path} vs {ex_path}", color))
            for k in d.missing:
                print(_c(RED, f"    MISSING  {k}", color) + _c(DIM, "  (in example, not in this file)", color))
            for k in d.empty:
                print(_c(RED, f"    EMPTY    {k}", color) + _c(DIM, "  (blank or placeholder value)", color))
            for k in d.extra:
                print(_c(YEL, f"    EXTRA    {k}", color) + _c(DIM, "  (not documented in example)", color))
    if a.code:
        used = scan_code(Path(a.code))
        d = code_drift(example, used, ignore)
        failed |= bool(d.undocumented)
        report["code"] = {"root": a.code, "undocumented": {k: used[k] for k in d.undocumented}, "unused": d.unused}
        if not a.json:
            ok = not d.undocumented
            print(_c(GRN if ok else RED, f"{'✓' if ok else '✗'} code in {a.code}/ vs {ex_path}", color))
            for k in d.undocumented:
                print(_c(RED, f"    UNDOCUMENTED  {k}", color) + _c(DIM, f"  used at {', '.join(used[k][:2])}", color))
            for k in d.unused:
                print(_c(YEL, f"    UNUSED        {k}", color) + _c(DIM, "  (in example, never read by code)", color))
    if a.json:
        report["ok"] = not failed
        print(json.dumps(report, indent=2))
    return 1 if failed else 0


def cmd_lint(a) -> int:
    bad = 0
    for path in a.files:
        name, text = _read(path)
        from .parser import parse
        entries, problems = parse(text)
        for p in lint(entries, problems):
            if p.rule in a.ignore_rule:
                continue
            bad += 1
            print(f"{name}:{p.line}: {p.rule}: {p.message}")
    print(f"{bad} problem(s)", file=sys.stderr)
    return 1 if bad else 0


def cmd_scan(a) -> int:
    used = scan_code(Path(a.root))
    if a.json:
        print(json.dumps(used, indent=2))
    else:
        for k in sorted(used):
            print(f"{k:<32} {', '.join(used[k][:3])}{' ...' if len(used[k]) > 3 else ''}")
    return 0


def cmd_sync(a) -> int:
    example, _ = load(a.example)
    env_path = Path(a.env)
    text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    new, added = sync_text(example, text, load_ignore(Path(a.root), a.ignore))
    if not added:
        print(f"{env_path} already has every key from {a.example}")
        return 0
    verb = "would add" if a.dry_run else "added"
    print(f"{verb} {len(added)} key(s) to {env_path}: {', '.join(added)}")
    if not a.dry_run:
        env_path.write_text(new, encoding="utf-8")
    return 0


def cmd_export(a) -> int:
    _name, text = _read(a.file)
    entries, _ = load("-", text)
    try:
        print(export(entries, a.format))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_init(a) -> int:
    _name, text = _read(a.source)
    sys.stdout.write(make_example(text, keep_safe_values=not a.blank_all))
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    commands = {"check", "lint", "scan", "sync", "export", "init"}
    if not argv or (argv[0] not in commands and argv[0] not in ("-h", "--help", "--version")):
        argv.insert(0, "check")
    p = argparse.ArgumentParser(prog="envdrift", description="Keep .env files, .env.example and your code in sync.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="compare .env file(s) and code against the example (default)")
    c.add_argument("--example", default=".env.example")
    c.add_argument("--env", action="append", default=None, help="env file to compare (repeatable, default .env)")
    c.add_argument("--code", help="also scan this source folder for env vars used in code")
    c.add_argument("--ignore", action="append", default=[], help="key or glob to ignore, e.g. 'AWS_*' (repeatable)")
    c.add_argument("--strict", action="store_true", help="fail on EXTRA keys too")
    c.add_argument("--json", action="store_true")
    c.add_argument("--root", default=".", help="folder holding .envdriftignore")
    c.add_argument("--no-color", dest="color", action="store_false", default=sys.stdout.isatty())
    c.add_argument("--color", dest="color", action="store_true")

    l = sub.add_parser("lint", help="lint .env syntax (use - for stdin)")
    l.add_argument("files", nargs="*", default=[".env"])
    l.add_argument("--ignore-rule", action="append", default=[])

    s = sub.add_parser("scan", help="list env vars referenced in source code")
    s.add_argument("root", nargs="?", default=".")
    s.add_argument("--json", action="store_true")

    y = sub.add_parser("sync", help="append keys missing from .env, using example values")
    y.add_argument("--example", default=".env.example")
    y.add_argument("--env", default=".env")
    y.add_argument("--ignore", action="append", default=[])
    y.add_argument("--root", default=".")
    y.add_argument("--dry-run", action="store_true")

    e = sub.add_parser("export", help="print an env file as json, shell, docker or github format")
    e.add_argument("file", nargs="?", default=".env")
    e.add_argument("--format", choices=["json", "shell", "docker", "github"], default="json")

    i = sub.add_parser("init", help="print a .env.example built from a real .env (secrets blanked)")
    i.add_argument("source", nargs="?", default=".env")
    i.add_argument("--blank-all", action="store_true", help="blank every value, not only secrets")

    a = p.parse_args(argv)
    if a.cmd == "check" and not a.env:
        a.env = [".env"]
    return {"check": cmd_check, "lint": cmd_lint, "scan": cmd_scan, "sync": cmd_sync,
            "export": cmd_export, "init": cmd_init}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
