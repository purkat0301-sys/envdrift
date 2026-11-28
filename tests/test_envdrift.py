import io
import json
import sys
from pathlib import Path

import pytest

from envdrift.cli import main
from envdrift.core import code_drift, compare, export, lint, make_example, scan_code, sync_text
from envdrift.parser import parse

EX = Path(__file__).resolve().parents[1] / "examples" / "app"


def keys(entries):
    return {e.key: e.value for e in entries}


def rules(problems):
    return sorted({p.rule for p in problems})


def test_parse_basics():
    text = 'A=1\nexport B="two words" # c\nC=\'single # not comment\'\nD=plain # comment\n# x\n\nE="multi\nline"\nF="esc\\"q"\n'
    entries, problems = parse(text)
    assert problems == []
    k = keys(entries)
    assert k == {"A": "1", "B": "two words", "C": "single # not comment", "D": "plain", "E": "multi\nline", "F": 'esc"q'}
    assert entries[1].exported


def test_parse_problems():
    _, p = parse("NOEQUALS\n1BAD=x\nA = 1\nB=has space\nC='open\nD=\"x\" junk\n")
    assert {"no-equals", "invalid-key", "space-around-equals", "unquoted-space", "unclosed-quote", "text-after-quote"} <= set(rules(p))


def test_lint_duplicates_case_whitespace():
    entries, problems = parse("A=1\nA=2\nlower=x\nB=1   \n")
    assert {"duplicate-key", "lowercase-key", "trailing-whitespace"} <= set(rules(lint(entries, problems)))


def test_compare_and_ignore():
    ex, _ = parse("A=\nB=\nC=\nAWS_X=\n")
    env, _ = parse("A=1\nB=<your-key>\nD=4\n")
    d = compare(ex, env, ignore=["AWS_*"])
    assert d.missing == ["C"] and d.extra == ["D"] and d.empty == ["B"]
    assert d.has_errors()


def test_scan_code_many_languages(tmp_path):
    (tmp_path / "a.py").write_text('os.environ["PY_A"]\nos.getenv("PY_B")\nos.environ.get("PY_C")\n')
    (tmp_path / "b.ts").write_text('process.env.TS_A; process.env["TS_B"]; import.meta.env.VITE_X; process.env.NODE_ENV')
    (tmp_path / "c.go").write_text('os.Getenv("GO_A")')
    (tmp_path / "d.rb").write_text('ENV["RB_A"]; ENV.fetch("RB_B")')
    (tmp_path / "e.rs").write_text('std::env::var("RS_A")')
    nm = tmp_path / "node_modules"
    nm.mkdir()
    (nm / "x.js").write_text("process.env.IGNORED")
    used = scan_code(tmp_path)
    assert set(used) == {"PY_A", "PY_B", "PY_C", "TS_A", "TS_B", "VITE_X", "GO_A", "RB_A", "RB_B", "RS_A"}


def test_code_drift():
    ex, _ = parse("A=\nB=\n")
    d = code_drift(ex, {"A": ["x:1"], "C": ["y:2"]})
    assert d.undocumented == ["C"] and d.unused == ["B"]


def test_sync_appends_only_missing():
    ex, _ = parse('A=1\nB="has space"\nC=\n')
    new, added = sync_text(ex, "A=keep\n")
    assert added == ["B", "C"]
    assert new.startswith("A=keep\n") and 'B="has space"' in new
    assert keys(parse(new)[0]) == {"A": "keep", "B": "has space", "C": ""}
    assert sync_text(ex, new) == (new, [])


def test_export_formats():
    entries, _ = parse("A=it's\nB=\"l1\nl2\"\n")
    assert json.loads(export(entries, "json")) == {"A": "it's", "B": "l1\nl2"}
    assert "export A='it'\"'\"'s'" in export(entries, "shell")
    assert "B<<ENVDRIFT_EOF\nl1\nl2\nENVDRIFT_EOF" in export(entries, "github")
    with pytest.raises(ValueError):
        export(entries, "docker")


def test_make_example_blanks_secrets():
    out = make_example("# db\nDATABASE_PASSWORD=hunter2\nDEBUG=true\nPORT=8080\nAPI_URL=https://api.example.com\nAPP_URL=http://localhost:3000\n")
    k = keys(parse(out)[0])
    assert k == {"DATABASE_PASSWORD": "", "DEBUG": "true", "PORT": "8080", "API_URL": "", "APP_URL": "http://localhost:3000"}
    assert out.startswith("# db\n")


def test_cli_check_example_app(capsys):
    rc = main(["check", "--example", str(EX / ".env.example"), "--env", str(EX / ".env"), "--code", str(EX / "src"), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert rc == 1
    f = data["files"][0]
    assert f["missing"] == ["SENTRY_DSN"] and f["empty"] == ["STRIPE_SECRET_KEY"] and f["extra"] == ["OLD_FEATURE_FLAG"]
    assert set(data["code"]["undocumented"]) == {"REDIS_URL", "MAPS_API_KEY"}
    assert data["code"]["unused"] == ["SENTRY_DSN"]


def test_cli_default_command_and_ok(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env.example").write_text("A=\n")
    (tmp_path / ".env").write_text("A=1\nB=2\n")
    assert main([]) == 0
    assert main(["--strict"]) == 1
    (tmp_path / ".envdriftignore").write_text("B\n")
    assert main(["--strict"]) == 0


def test_cli_missing_example(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main([]) == 2


def test_cli_lint_stdin(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO("A=1\nA=2\n"))
    assert main(["lint", "-"]) == 1
    assert "<stdin>:2: duplicate-key" in capsys.readouterr().out


def test_cli_sync_dry_run_and_write(tmp_path, capsys):
    ex = tmp_path / ".env.example"
    env = tmp_path / ".env"
    ex.write_text("A=\nB=x\n")
    env.write_text("A=1\n")
    assert main(["sync", "--example", str(ex), "--env", str(env), "--dry-run"]) == 0
    assert env.read_text() == "A=1\n"
    assert main(["sync", "--example", str(ex), "--env", str(env)]) == 0
    assert "B=x" in env.read_text()


def test_cli_init_and_export(tmp_path, capsys):
    env = tmp_path / ".env"
    env.write_text("TOKEN=abc\nDEBUG=true\n")
    assert main(["init", str(env)]) == 0
    assert capsys.readouterr().out == "TOKEN=\nDEBUG=true\n"
    assert main(["export", str(env), "--format", "docker"]) == 0
    assert capsys.readouterr().out == "TOKEN=abc\nDEBUG=true\n"
