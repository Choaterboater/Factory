"""AC3, AC17, AC18, AC20 and the README check (AC21)."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from btbattery.cli import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = str(ROOT / "tests" / "fixtures" / "three_devices.json")
ADDRS = ["d0491656cd69", "e99a984fde0b", "f46ad7328a72"]
# Captured before any monkeypatching: subprocesses need the real APPDATA (user site-packages).
ENV = os.environ.copy()


def _empty_config(tmp_path) -> str:
    p = tmp_path / "empty.toml"
    p.write_text("", encoding="utf-8")
    return str(p)


@pytest.fixture(autouse=True)
def no_default_config(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))


# --- AC3 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("cmd", [["btbattery"], [sys.executable, "-m", "btbattery"]])
def test_ac3_help_lists_subcommands(cmd):
    if cmd == ["btbattery"]:
        exe = shutil.which("btbattery")
        assert exe, "console script missing: run python -m pip install -e .[dev]"
        cmd = [exe]
    proc = subprocess.run([*cmd, "--help"], capture_output=True, text=True, timeout=60, env=ENV)
    assert proc.returncode == 0
    for sub in ("list", "publish", "run"):
        assert sub in proc.stdout


# --- list with fake devices -----------------------------------------------------------------


def test_list_json_fake(capsys):
    assert main(["list", "--json", "--fake-devices", FIXTURE]) == 0
    items = json.loads(capsys.readouterr().out)
    assert [i["address"] for i in items] == ADDRS
    assert all(set(i) == {"address", "name", "battery", "source", "connected"} for i in items)


def test_list_table_and_empty(capsys, tmp_path):
    assert main(["list", "--fake-devices", FIXTURE]) == 0
    out = capsys.readouterr().out
    assert "MX Master 3S" in out and "50%" in out
    empty = tmp_path / "empty.json"
    empty.write_text("[]")
    assert main(["list", "--json", "--fake-devices", str(empty)]) == 0
    assert capsys.readouterr().out.strip() == "[]"


def test_bad_fake_file_exits_2(capsys, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{}")
    assert main(["list", "--fake-devices", str(bad)]) == 2


# --- AC17 -----------------------------------------------------------------------------------


def _lines(out: str) -> list[dict]:
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_ac17_publish_dry_run(capsys):
    rc = main(["publish", "--dry-run", "--fake-devices", FIXTURE, "--node-id", "testpc"])
    assert rc == 0
    lines = _lines(capsys.readouterr().out)
    topics = [ln["topic"] for ln in lines]
    assert {"topic": "btbattery/testpc/status", "payload": "online", "retain": True, "qos": 1} in lines
    assert all(ln["retain"] is True for ln in lines)
    for a in ADDRS:
        bat = f"homeassistant/sensor/btbattery_testpc_{a}/battery/config"
        con = f"homeassistant/binary_sensor/btbattery_testpc_{a}/connected/config"
        av = f"btbattery/testpc/{a}/availability"
        st = f"btbattery/testpc/{a}/state"
        for t in (bat, con, av, st):
            assert t in topics, t
        assert topics.index(bat) < topics.index(st) and topics.index(con) < topics.index(st)
        state = json.loads(lines[topics.index(st)]["payload"])
        assert set(state) == {"battery", "connected", "source", "name", "last_seen"}
    # --once is a clean disconnect: no offline
    assert not any(ln["payload"] == "offline" and ln["topic"].endswith("/status") for ln in lines)


def test_ac17_publish_dry_run_subprocess(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "btbattery", "publish", "--once", "--dry-run", "--fake-devices",
         FIXTURE, "--node-id", "testpc", "--config", _empty_config(tmp_path)],
        capture_output=True, text=True, timeout=60, encoding="utf-8", env=ENV)
    assert proc.returncode == 0, proc.stderr
    assert len(_lines(proc.stdout)) == 1 + 3 * 4


# --- AC18 -----------------------------------------------------------------------------------


def test_ac18_run_dry_run_three_polls(tmp_path):
    start = time.monotonic()
    proc = subprocess.run(
        [sys.executable, "-m", "btbattery", "run", "--dry-run", "--fake-devices", FIXTURE,
         "--polls", "3", "--poll-s", "1", "--node-id", "testpc",
         "--config", _empty_config(tmp_path)],
        capture_output=True, text=True, timeout=30, encoding="utf-8", env=ENV)
    elapsed = time.monotonic() - start
    assert proc.returncode == 0, proc.stderr
    assert elapsed < 10
    lines = _lines(proc.stdout)
    states = [ln for ln in lines if ln["topic"].endswith("/state")]
    assert len(states) == 3  # only the first poll publishes state
    assert lines[-1] == {"topic": "btbattery/testpc/status", "payload": "offline",
                         "retain": True, "qos": 1}


def test_run_once_dry_run(capsys):
    assert main(["run", "--once", "--dry-run", "--fake-devices", FIXTURE, "--node-id", "x"]) == 0
    assert len(_lines(capsys.readouterr().out)) == 13


# --- AC20 -----------------------------------------------------------------------------------


def test_ac20_only_reader_and_power_touch_windows():
    allowed = {"reader_winrt.py", "power.py"}
    pattern = re.compile(r"^\s*(from\s+winrt|import\s+winrt)|windll", re.MULTILINE)
    offenders = [
        p.name for p in (ROOT / "src" / "btbattery").glob("*.py")
        if p.name not in allowed and pattern.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# --- AC21 -----------------------------------------------------------------------------------


def test_ac21_readme_sections():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in (
        "pip install -e", "btbattery list", "publish --once", "btbattery run",
        "schtasks /Create /SC ONLOGON", "homeassistant/sensor/btbattery_{node}_{addr}/battery/config",
        "below: 20", "Not supported", "2.4 GHz receivers (Logitech Unifying/Bolt, Razer…), see BatteryHub",
        "GPL", "inspiration only",
    ):
        assert needle in text, needle
