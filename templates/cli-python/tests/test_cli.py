import json

import pytest

from {{project_module}}.cli import main
from {{project_module}}.core import file_report, greet


def test_greet():
    assert greet("Ada") == "Hello, Ada!"
    assert greet("Ada", shout=True) == "HELLO, ADA!"


def test_cli_greet(capsys):
    assert main(["greet", "Ada"]) == 0
    assert capsys.readouterr().out.strip() == "Hello, Ada!"


def test_cli_report_json(tmp_path, capsys):
    (tmp_path / "a.txt").write_text("abc")
    (tmp_path / "b.py").write_text("print(1)\n")
    assert main(["report", str(tmp_path), "--pattern", "*.txt", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"files": 1, "bytes": 3}
    assert file_report(tmp_path)["files"] == 2


def test_cli_report_missing_path(tmp_path, capsys):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_cli_requires_command():
    with pytest.raises(SystemExit):
        main([])
