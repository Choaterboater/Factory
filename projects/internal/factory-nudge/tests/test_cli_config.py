"""Criteria 2, 19, 21, 22: no paho import, config errors, the loop and repo hygiene."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from conftest import make_db
from factory_nudge import cli

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parents[2]


def write_toml(tmp_path, text) -> Path:
    p = tmp_path / "nudge.toml"
    p.write_text(text, encoding="utf-8")
    return p


def one_error_line(capsys) -> str:
    err = [line for line in capsys.readouterr().err.splitlines() if line]
    assert len(err) == 1
    return err[0]


def test_import_does_not_load_paho():
    code = "import factory_nudge, sys; from factory_nudge import cli; assert 'paho' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


def test_ntfy_and_dry_run_never_import_paho(tmp_path):
    db = make_db(tmp_path)
    code = (
        "import sys; from factory_nudge import cli, publish;"
        f"cli.main(['--db', r'{db}', '--once', '--dry-run', '--now', '2026-12-25T14:12:42+00:00']);"
        "publish.NtfyPublisher('http://127.0.0.1:9', 't');"
        "assert 'paho' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)


def test_mqtt_password_in_toml(tmp_path, capsys):
    write_toml(tmp_path, '[mqtt]\nhost = "h"\npassword = "x"\n')
    assert cli.main(["--once", "--dry-run"]) == 2
    assert "password" in one_error_line(capsys)


def test_ntfy_token_in_toml(tmp_path, capsys):
    write_toml(tmp_path, '[ntfy]\ntopic = "t"\ntoken = "x"\n')
    assert cli.main(["--once"]) == 2
    assert "token" in one_error_line(capsys)


def test_ntfy_without_topic(tmp_path, capsys):
    db = make_db(tmp_path)
    assert cli.main(["--db", str(db), "--once"]) == 2
    assert "topic" in one_error_line(capsys)


def test_mqtt_without_paho(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "paho", None)
    write_toml(tmp_path, '[nudge]\npublisher = "mqtt"\n[mqtt]\nhost = "h"\n')
    assert cli.main(["--once"]) == 2
    assert "paho" in one_error_line(capsys)


def test_bad_toml_and_missing_config(tmp_path, capsys):
    write_toml(tmp_path, "[nudge\n")
    assert cli.main(["--once", "--dry-run"]) == 2
    one_error_line(capsys)
    assert cli.main(["--once", "--dry-run", "--config", str(tmp_path / "absent.toml")]) == 2
    one_error_line(capsys)


def test_bad_now_and_bad_number(tmp_path, capsys):
    assert cli.main(["--once", "--dry-run", "--now", "yesterday"]) == 2
    one_error_line(capsys)
    write_toml(tmp_path, '[nudge]\nthreshold_min = "soon"\n')
    assert cli.main(["--once", "--dry-run"]) == 2
    one_error_line(capsys)


def test_ntfy_publisher_built_from_toml(tmp_path):
    write_toml(tmp_path, '[ntfy]\nserver = "http://127.0.0.1:1/"\ntopic = "abc"\n')
    cfg = cli.config_mod.build(cli.parser().parse_args([]))
    pub = cli.make_publisher(cfg, dry_run=False)
    assert pub.url == "http://127.0.0.1:1/abc"


def test_run_loop(capsys):
    calls, sleeps = [], []

    def poll():
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("db locked")

    cli.run_loop(poll, sleeps.append, max_polls=3, interval_s=5 * 60)
    assert len(calls) == 3
    assert sleeps == [300, 300]
    assert "db locked" in one_error_line(capsys)


def test_main_loop_ctrl_c_returns_0(tmp_path, capsys):
    db = make_db(tmp_path)
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        raise KeyboardInterrupt

    code = cli.main(["--db", str(db), "--dry-run", "--interval", "2",
                     "--now", "2026-12-25T14:12:42+00:00"], sleep=sleep)
    assert code == 0
    assert slept == [120]
    assert "18 builds unshipped" in capsys.readouterr().out


def test_workflow_file():
    wf = (REPO / ".github" / "workflows" / "internal-factory-nudge.yml").read_text(encoding="utf-8")
    assert wf.count('"projects/internal/factory-nudge/**"') == 2
    assert 'working-directory: "projects/internal/factory-nudge"' in wf
    assert 'python-version: "3.12"' in wf
    for cmd in ('python -m pip install -e ".[dev]"', "python -m ruff check .", "python -m pytest -q"):
        assert cmd in wf


def test_readme_documents_env_and_schtasks():
    readme = (HERE / "README.md").read_text(encoding="utf-8")
    for needle in ("NUDGE_NTFY_TOKEN", "NUDGE_MQTT_PASSWORD", "FACTORY_DB", "schtasks"):
        assert needle in readme


@pytest.mark.parametrize("name,digest", [
    ("schema.sql", "eb4fb53bc1a5de0ae7481f4a6cd6c9f7c00bebae240068d8be79926daa3a3201"),
    ("snapshot.json", "f2b907cc39b9ebd65ea3a7fc0d08a6d3e4cc516530a46ec04cc003efe2c9db48"),
])
def test_fixtures_untouched(name, digest):
    import hashlib

    assert hashlib.sha256((HERE / "tests" / "fixtures" / name).read_bytes()).hexdigest() == digest
