import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from registry_audit.cli import DEFAULT_PATH, main

FIXTURES = Path(__file__).parent / "fixtures"
SNAPSHOT = FIXTURES / "registry_2026-12-25.json"
SAMPLE = FIXTURES / "registry_sample.json"
SNAPSHOT_SHA = "674a7248f3758ce0424634e393f7a42d58bb72aa3d2a38a1cfd4fc49aaebb8aa"
SAMPLE_SUMMARY = {"groups": 5, "repos": 18, "farm": 2, "transfer": 1, "rename": 1, "burst": 1, "duplicates": 2}


def run_json(capsys, *argv) -> dict:
    assert main(["check", *argv, "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_check_json_snapshot(capsys):
    r = run_json(capsys, str(SNAPSHOT))
    assert r["source"] == str(SNAPSHOT)
    assert r["summary"]["groups"] == 17
    assert r["summary"]["duplicates"] == 4


def test_check_text_snapshot(capsys):
    assert main(["check", str(SNAPSHOT)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "17 groups / 61 repos: 12 farm, 3 transfer, 1 rename, 1 burst"
    assert len(out) >= 22


def test_check_gap_option(capsys):
    assert run_json(capsys, str(SNAPSHOT), "--gap", "0")["summary"]["groups"] == 16
    assert run_json(capsys, str(SNAPSHOT), "--gap", "10")["summary"]["repos"] == 72


def test_check_is_read_only(capsys):
    st = SNAPSHOT.stat()
    run_json(capsys, str(SNAPSHOT))
    main(["check", str(SNAPSHOT)])
    capsys.readouterr()
    assert SNAPSHOT.stat().st_mtime_ns == st.st_mtime_ns
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() == SNAPSHOT_SHA


def test_default_path_is_cwd_registry(tmp_path, monkeypatch, capsys):
    shutil.copy(SAMPLE, tmp_path / DEFAULT_PATH)
    monkeypatch.chdir(tmp_path)
    r = run_json(capsys)
    assert r["summary"] == SAMPLE_SUMMARY
    assert r["source"] == DEFAULT_PATH


@pytest.mark.parametrize("content", [None, "not json", "[1, 2]"])
def test_bad_input_exits_2(tmp_path, capsys, content):
    path = tmp_path / "missing.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert main(["check", str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")


def test_negative_gap_exits_2(capsys):
    assert main(["check", str(SAMPLE), "--gap", "-1"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--gap" in captured.err


def test_unexpected_error_exits_1(monkeypatch, capsys):
    def boom(*_a, **_k):
        raise RuntimeError("kaboom")

    monkeypatch.setattr("registry_audit.cli.audit", boom)
    assert main(["check", str(SAMPLE)]) == 1
    assert "kaboom" in capsys.readouterr().err


def test_help_lists_only_check(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "{check}" in out
    assert "greet" not in out
    assert "report" not in out


def test_requires_command():
    with pytest.raises(SystemExit):
        main([])


def test_python_m_entrypoint_matches(capsys):
    assert main(["check", str(SAMPLE)]) == 0
    header = capsys.readouterr().out.splitlines()[0]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(
        [sys.executable, "-m", "registry_audit", "check", str(SAMPLE)],
        capture_output=True, text=True, encoding="utf-8", env=env, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines()[0] == header == "5 groups / 18 repos: 2 farm, 1 transfer, 1 rename, 1 burst"
