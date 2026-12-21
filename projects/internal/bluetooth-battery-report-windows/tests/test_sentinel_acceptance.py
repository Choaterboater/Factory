"""Sentinel's independent acceptance tests (one or more per SPEC criterion).

Written from SPEC.md, not from the builder's tests. They use their own minimal MQTT double, so a
bug shared by the builder's fake and the code can't hide here. `pytest -k sentinel_ac14` runs one.
"""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import paho.mqtt.client as paho
import pytest

from btbattery import parse, reader_winrt
from btbattery.cli import main
from btbattery.ha import Topics, sanitize_node_id
from btbattery.model import DevNode, Reading
from btbattery.power import ac_line_status_is_battery
from btbattery.publisher import DryRunClient, Publisher, make_paho_client, run_loop
from btbattery.state import Tracker

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = str(ROOT / "tests" / "fixtures" / "three_devices.json")
FIX_ADDRS = ["d0491656cd69", "e99a984fde0b", "f46ad7328a72"]
ENV = os.environ.copy()
ADDR_RE = re.compile(r"^[0-9a-f]{12}$")
STATE_KEYS = {"battery", "connected", "source", "name", "last_seen"}


@pytest.fixture
def empty_cfg(tmp_path):
    p = tmp_path / "empty.toml"
    p.write_text("", encoding="utf-8")
    return str(p)


def _run(args, timeout=60, env=None):
    return subprocess.run([sys.executable, "-m", "btbattery", *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=timeout,
                          env=env or ENV, cwd=ROOT)


def _jsonl(text):
    return [json.loads(ln) for ln in text.splitlines() if ln.strip()]


# --- a tiny MQTT double, independent of tests/fakes.py ----------------------------------------


class Info:
    def wait_for_publish(self, timeout=None):
        pass


class Mini:
    def __init__(self):
        self.order: list[str] = []
        self.pubs: list[tuple[str, object, int, bool]] = []
        self.on_connect = self.on_disconnect = self.on_message = None
        self.up = False

    def will_set(self, topic, payload=None, qos=0, retain=False, properties=None):
        self.order.append("will_set")
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username, password=None):
        self.order.append("username_pw_set")

    def connect(self, host, port=1883, keepalive=60):
        self.order.append("connect")

    def loop_start(self):
        self.order.append("loop_start")

    def loop_stop(self):
        pass

    def disconnect(self, reasoncode=None, properties=None):
        self.up = False

    def subscribe(self, topic, qos=0, options=None, properties=None):
        self.sub = topic
        return (0, 1)

    def publish(self, topic, payload=None, qos=0, retain=False, properties=None):
        if self.up:
            self.pubs.append((topic, payload, qos, retain))
        return Info()

    # broker side
    def up_now(self):
        self.up = True
        self.on_connect(self, None, {}, 0, None)

    def drop(self):
        self.up = False
        self.on_disconnect(self, None, {}, 7, None)

    def msg(self, topic, payload):
        class M:
            pass

        m = M()
        m.topic, m.payload = topic, payload.encode()
        self.on_message(self, None, m)


class T:
    def __init__(self, t=0):
        self.t = t

    def __call__(self):
        return self.t


def R(addr="d0491656cd69", name="MX Master 3S", battery=50, source="pnp", connected=False):
    return Reading(addr, name, battery, source, connected)


def _pub(clock=None, **kw):
    clock = clock or T(0)
    c = Mini()
    p = Publisher(c, Topics("pc"), Tracker(clock, **kw))
    return c, p, clock


# --- AC1 / AC2 -------------------------------------------------------------------------------


def test_sentinel_ac1_ruff_and_compileall():
    r = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    r = subprocess.run([sys.executable, "-m", "compileall", "-q", "src"], cwd=ROOT,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_sentinel_ac2_no_skip_markers_without_broker_reason():
    for p in (ROOT / "tests").glob("test_*.py"):
        if p.name == Path(__file__).name:
            continue
        text = p.read_text(encoding="utf-8")
        for m in re.finditer(r"skip(?:if)?\((.*)", text):
            line = m.group(1)
            # platform guards (never fire on this PC) or a missing broker are the only reasons
            assert any(w in line for w in ("win32", "winrt", "Windows", "broker")), (p.name, line)


# --- AC3 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("cmd", [["btbattery"], [sys.executable, "-m", "btbattery"]])
def test_sentinel_ac3_help(cmd):
    import shutil

    if cmd == ["btbattery"]:
        exe = shutil.which("btbattery")
        assert exe, "console script btbattery not on PATH"
        cmd = [exe]
    r = subprocess.run([*cmd, "--help"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0
    for sub in ("list", "publish", "run"):
        assert sub in r.stdout


# --- AC4 / AC5 / AC9 (live, this PC) ---------------------------------------------------------

win_only = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows (winrt)")


def _check_shape(arr):
    assert isinstance(arr, list)
    seen = set()
    for e in arr:
        assert set(e) == {"address", "name", "battery", "source", "connected"}
        assert ADDR_RE.match(e["address"])
        assert type(e["battery"]) is int and 0 <= e["battery"] <= 100
        assert e["source"] in ("pnp", "pnp_alt")
        assert type(e["connected"]) is bool and isinstance(e["name"], str)
        assert e["address"] not in seen
        seen.add(e["address"])
    assert [e["address"] for e in arr] == sorted(seen)


@win_only
@pytest.mark.parametrize("warn", [[], ["-W", "error::DeprecationWarning"]])
def test_sentinel_ac4_ac5_live_list_json(warn):
    r = subprocess.run([sys.executable, *warn, "-m", "btbattery", "list", "--json"],
                       capture_output=True, text=True, timeout=60, cwd=ROOT, env=ENV)
    assert r.returncode == 0, r.stderr
    _check_shape(json.loads(r.stdout))


@win_only
def test_sentinel_ac9_live_reader():
    pytest.importorskip("winrt.windows.devices.enumeration", reason="winrt not importable")
    _check_shape([r.to_dict() for r in reader_winrt.WinRTReader().read()])


# --- AC6 -------------------------------------------------------------------------------------


@pytest.mark.parametrize("iid,addr", [
    (r"BTHLE\Dev_e99a984fde0b\a&1745455e&0&e99a984fde0b", "e99a984fde0b"),
    (r"BTHENUM\DEV_F05CD5394AE3\A&8FFBF6&0&BLUETOOTHDEVICE_F05CD5394AE3", "f05cd5394ae3"),
    (r"BTHENUM\{0000111E-0000-1000-8000-00805F9B34FB}_VID&0001004C_PID&200E"
     r"\A&8FFBF6&0&F05CD5394AE3_C00000000", "f05cd5394ae3"),
    (r"USB\VID_303A&PID_1001\28:84:85:78:56:E4", None),
    (r"bthle\dev_E99A984FDE0B\A&1745455E&0&E99A984FDE0B", "e99a984fde0b"),
    ("", None),
])
def test_sentinel_ac6_address_from_instance_id(iid, addr):
    assert parse.address_from_instance_id(iid) == addr


# --- AC7 -------------------------------------------------------------------------------------

X1 = r"BTHLE\Dev_f46ad7328a72\a&1745455e&0&f46ad7328a72"
X2 = r"BTHLE\Dev_f46ad7328a72\a&bbc5cff&0&f46ad7328a72"


def test_sentinel_ac7_merge_rules():
    out = parse.merge_readings([DevNode(X1, "Xbox Wireless Controller", 100),
                                DevNode(X2, "Xbox Wireless Controller", 100)])
    assert [(r.address, r.battery, r.source) for r in out] == [("f46ad7328a72", 100, "pnp")]

    out = parse.merge_readings([DevNode(X1, "a", 40), DevNode(X2, "a", 55),
                                DevNode(X2 + "x", "a", None, 90)])
    assert (out[0].battery, out[0].source) == (40, "pnp")

    out = parse.merge_readings([DevNode(X1, "a", None, 70)])
    assert (out[0].battery, out[0].source) == (70, "pnp_alt")

    out = parse.merge_readings([DevNode(X1, "a", 101), DevNode(X2, "a", None)])
    assert out == []
    out = parse.merge_readings([DevNode(X1, "a", 101), DevNode(X2, "a", 30)])
    assert out[0].battery == 30

    out = parse.merge_readings([DevNode(X1, "", 30)])
    assert out[0].name == "F4:6A:D7:32:8A:72"
    assert out[0].connected is False


# --- AC8 -------------------------------------------------------------------------------------


class _PV:
    def __init__(self, t, v):
        self.type, self._v = t, v

    def get_uint8(self):
        return self._v

    def get_double(self):
        return self._v


class _Boxed:
    def __init__(self, t, v):
        self.pv = _PV(t, v)

    def as_(self, cls):
        assert cls is _IPV
        return self.pv


class _IPV:
    pass


def test_sentinel_ac8_unbox():
    assert reader_winrt.unbox_int(_Boxed(1, 77), _IPV) == 77
    assert isinstance(reader_winrt.unbox_int(_Boxed(1, 77), _IPV), int)
    assert reader_winrt.unbox_int(None, _IPV) is None
    assert reader_winrt.unbox_int(_Boxed(14, 3.5), _IPV) is None  # double


# --- AC10 ------------------------------------------------------------------------------------


def test_sentinel_ac10_ha():
    t = Topics("desktop_o48cooh")
    a = "d0491656cd69"
    assert t.battery_config(a) == \
        "homeassistant/sensor/btbattery_desktop_o48cooh_d0491656cd69/battery/config"
    assert t.connected_config(a) == \
        "homeassistant/binary_sensor/btbattery_desktop_o48cooh_d0491656cd69/connected/config"
    p = t.battery_config_payload(a, "MX Master 3S")
    assert json.loads(json.dumps(p)) == p
    for k in ("name", "unique_id", "object_id", "state_topic", "value_template", "device_class",
              "unit_of_measurement", "state_class", "json_attributes_topic", "availability",
              "availability_mode", "device", "origin"):
        assert k in p, k
    assert p["name"] == "Battery" and p["device_class"] == "battery"
    assert p["unique_id"] == "btbattery_desktop_o48cooh_d0491656cd69_battery"
    assert p["unit_of_measurement"] == "%" and p["state_class"] == "measurement"
    assert p["value_template"] == "{{ value_json.battery }}"
    assert p["state_topic"] == p["json_attributes_topic"] == \
        "btbattery/desktop_o48cooh/d0491656cd69/state"
    assert p["availability"] == [{"topic": "btbattery/desktop_o48cooh/status"},
                                 {"topic": "btbattery/desktop_o48cooh/d0491656cd69/availability"}]
    assert p["availability_mode"] == "all"
    assert p["device"] == {"identifiers": ["btbattery_d0491656cd69"],
                           "connections": [["bluetooth", "d0:49:16:56:cd:69"]],
                           "name": "MX Master 3S", "via_device": "btbattery_desktop_o48cooh"}
    assert p["origin"] == {"name": "btbattery"}
    c = t.connected_config_payload(a, "MX Master 3S")
    assert c["device_class"] == "connectivity"
    assert c["unique_id"] == "btbattery_desktop_o48cooh_d0491656cd69_connected"
    assert c["value_template"] == "{{ 'ON' if value_json.connected else 'OFF' }}"
    assert c["device"] == p["device"] and c["availability"] == p["availability"]
    r = t.battery_config_payload(a, "Renamed")
    assert r["unique_id"] == p["unique_id"]
    assert sanitize_node_id("DESKTOP-O48COOH") == "desktop_o48cooh"


# --- AC11 ------------------------------------------------------------------------------------


def _avail(c, addr):
    vals = [p for t, p, _, _ in c.pubs if t == f"btbattery/pc/{addr}/availability"]
    return vals[-1] if vals else None


def test_sentinel_ac11_freshness():
    a = "d0491656cd69"
    c, p, clk = _pub(stale_after_s=3600)
    c.up_now()
    clk.t = 0
    p.poll([R(a, connected=False)])
    assert _avail(c, a) == "offline"  # first poll disconnected
    clk.t = 1000
    p.poll([R(a, connected=True)])
    assert _avail(c, a) == "online"
    clk.t = 4600
    p.poll([R(a, connected=False)])
    assert _avail(c, a) == "online"
    clk.t = 4601
    p.poll([R(a, connected=False)])
    assert _avail(c, a) == "offline"
    clk.t = 5000
    p.poll([R(a, battery=49, connected=False)])  # value change while disconnected
    assert _avail(c, a) == "online"
    assert p.tracker.devices[a].last_seen == 5000
    clk.t = 5001
    p.poll([])  # disappears
    assert _avail(c, a) == "offline"


# --- AC12 ------------------------------------------------------------------------------------


def _states(c, addr="d0491656cd69"):
    return [p for t, p, _, _ in c.pubs if t == f"btbattery/pc/{addr}/state"]


@pytest.mark.parametrize("field,value", [("battery", 7), ("connected", True),
                                         ("source", "pnp_alt"), ("name", "New Name")])
def test_sentinel_ac12_heartbeat_and_change(field, value):
    c, p, clk = _pub(heartbeat_s=900)
    c.up_now()
    p.poll([R()])
    assert len(_states(c)) == 1
    clk.t = 899
    p.poll([R()])
    assert len(_states(c)) == 1
    clk.t = 900
    p.poll([R()])
    assert len(_states(c)) == 2
    clk.t = 901
    p.poll([R(**{field: value})])
    assert len(_states(c)) == 3
    assert json.loads(_states(c)[-1])[field] == value


# --- AC13 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("batt,expected", [(True, 300), (False, 60)])
def test_sentinel_ac13_power_interval(batt, expected):
    slept = []
    c, p, _ = _pub()
    run_loop(p, lambda: [R()], sleep=slept.append, on_battery_power=lambda: batt, polls=3)
    assert slept == [expected, expected]
    assert [ac_line_status_is_battery(x) for x in (0, 1, 255)] == [True, False, False]


# --- AC14 ------------------------------------------------------------------------------------


def test_sentinel_ac14_publisher():
    c, p, _ = _pub()
    p.poll([R("d0491656cd69"), R("e99a984fde0b", "Keys")])
    p.start("broker", 1883, username="u", password="pw")
    assert c.order.index("will_set") < c.order.index("connect")
    assert c.will == ("btbattery/pc/status", "offline", 1, True)
    c.up_now()
    assert c.sub == "homeassistant/status"
    kinds = []
    for t, _, q, r in c.pubs:
        assert r is True and q == 1
        kinds.append("status" if t.endswith("/status") else "config" if t.endswith("/config")
                     else "avail" if t.endswith("/availability") else "state")
    assert kinds == ["status"] + ["config"] * 4 + ["avail"] * 2 + ["state"] * 2
    assert c.pubs[0][1] == "online"

    n = len(c.pubs)
    c.msg("homeassistant/status", "offline")
    assert len(c.pubs) == n
    c.msg("homeassistant/status", "online")
    new = [t for t, _, _, _ in c.pubs[n:]]
    assert sum(t.endswith("/config") for t in new) == 4

    c.drop()
    n = len(c.pubs)
    c.up_now()
    assert sum(t.endswith("/config") for t, _, _, _ in c.pubs[n:]) == 4


# --- AC15 ------------------------------------------------------------------------------------


def _methods(cls):
    return {n for n, v in vars(cls).items() if callable(v) and not n.startswith("_")}


@pytest.mark.parametrize("cls", [DryRunClient])
def test_sentinel_ac15_dryrun_client_drift(cls):
    for name in _methods(cls):
        assert hasattr(paho.Client, name), name
        ours = set(inspect.signature(getattr(cls, name)).parameters)
        theirs = set(inspect.signature(getattr(paho.Client, name)).parameters)
        assert ours <= theirs, (name, ours - theirs)


def test_sentinel_ac15_builder_fake_drift_and_factory():
    sys.path.insert(0, str(ROOT / "tests"))
    from fakes import FakeMqttClient

    for name in _methods(FakeMqttClient):
        assert hasattr(paho.Client, name), name
    for name in ("publish", "will_set", "subscribe", "connect", "username_pw_set"):
        ours = set(inspect.signature(getattr(FakeMqttClient, name)).parameters)
        assert ours <= set(inspect.signature(getattr(paho.Client, name)).parameters), name
    client = make_paho_client("sentinel-test")
    assert isinstance(client, paho.Client)
    assert client._callback_api_version == paho.CallbackAPIVersion.VERSION2


# --- AC16 is the Hypothesis machine in test_model_based.py (run as part of the suite) --------


def test_sentinel_ac16_machine_settings():
    from test_model_based import AgentMachine

    s = AgentMachine.TestCase.settings
    assert s.max_examples >= 200 and s.stateful_step_count >= 30


# --- AC17 / AC18 -----------------------------------------------------------------------------


def test_sentinel_ac17_publish_dry_run(empty_cfg):
    r = _run(["publish", "--dry-run", "--fake-devices", FIXTURE, "--node-id", "testpc",
              "--config", empty_cfg])
    assert r.returncode == 0, r.stderr
    lines = _jsonl(r.stdout)
    assert all(set(ln) == {"topic", "payload", "retain", "qos"} for ln in lines)
    assert all(ln["retain"] is True for ln in lines)
    assert {"topic": "btbattery/testpc/status", "payload": "online", "retain": True,
            "qos": 1} in lines
    topics = [ln["topic"] for ln in lines]
    for a in FIX_ADDRS:
        st = topics.index(f"btbattery/testpc/{a}/state")
        assert topics.index(f"homeassistant/sensor/btbattery_testpc_{a}/battery/config") < st
        assert topics.index(
            f"homeassistant/binary_sensor/btbattery_testpc_{a}/connected/config") < st
        assert f"btbattery/testpc/{a}/availability" in topics
        assert set(json.loads(lines[st]["payload"])) == STATE_KEYS


def test_sentinel_ac18_run_dry_run(empty_cfg):
    t0 = time.monotonic()
    r = _run(["run", "--dry-run", "--fake-devices", FIXTURE, "--polls", "3", "--poll-s", "1",
              "--config", empty_cfg, "--node-id", "testpc"], timeout=30)
    assert time.monotonic() - t0 < 10
    assert r.returncode == 0, r.stderr
    states = [ln for ln in _jsonl(r.stdout) if ln["topic"].endswith("/state")]
    assert len(states) == len(FIX_ADDRS)  # first poll only


# --- AC19 ------------------------------------------------------------------------------------


@pytest.mark.parametrize("toml,needle", [
    ('[mqtt]\npassword = "x"\n', "BTBATTERY_MQTT_PASSWORD"),
    ('password = "x"\n', "BTBATTERY_MQTT_PASSWORD"),
    ("[agent]\nfoo = 1\n", "foo"),
    ("[mqtt]\nfoo = 1\n", "foo"),
    ("[agent]\npoll_s = 0\n", "poll_s"),
    ("[agent]\nheartbeat_s = 0\n", "heartbeat_s"),
    ("[agent]\nstale_after_s = 1.5\n", "stale_after_s"),
])
def test_sentinel_ac19_config_errors(tmp_path, capsys, toml, needle):
    p = tmp_path / "c.toml"
    p.write_text(toml, encoding="utf-8")
    assert main(["publish", "--dry-run", "--config", str(p), "--fake-devices", FIXTURE]) == 2
    assert needle in capsys.readouterr().err


def test_sentinel_ac19_cli_host_overrides_and_host_required(tmp_path, capsys, monkeypatch):
    from btbattery.config import apply_overrides, load_config

    p = tmp_path / "c.toml"
    p.write_text('[mqtt]\nhost = "from-file"\nport = 1884\n', encoding="utf-8")
    cfg = apply_overrides(load_config(p, env={}), host="from-cli")
    assert cfg.mqtt.host == "from-cli" and cfg.mqtt.port == 1884
    monkeypatch.setenv("APPDATA", str(tmp_path / "none"))
    assert main(["publish", "--fake-devices", FIXTURE]) == 2
    assert "--host is required" in capsys.readouterr().err


# --- AC20 ------------------------------------------------------------------------------------


def test_sentinel_ac20_windows_imports_isolated():
    pat = re.compile(r"\bwinrt\b|\bwindll\b")
    bad = []
    for p in (ROOT / "src" / "btbattery").glob("*.py"):
        if p.name in ("reader_winrt.py", "power.py"):
            continue
        for ln in p.read_text(encoding="utf-8").splitlines():
            code = ln.split("#", 1)[0]
            if re.match(r"\s*(import|from)\s", code) and pat.search(code):
                bad.append((p.name, ln))
            if "windll" in code:
                bad.append((p.name, ln))
    assert bad == []
    assert "windll" not in (ROOT / "src/btbattery/reader_winrt.py").read_text(encoding="utf-8")


# --- AC21 ------------------------------------------------------------------------------------


def test_sentinel_ac21_readme():
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    for needle in ("pip install", "btbattery list", "publish --once", "btbattery run",
                   "/SC ONLOGON", "homeassistant/sensor/", "/availability", "/state",
                   "below: 20", "2.4 GHz receivers (Logitech Unifying/Bolt, Razer…), see BatteryHub",
                   "GPL", "inspiration only", "pips"):
        assert needle in t, needle


# --- F1/F4 output contract with real-world device names --------------------------------------


def _uni_fixture(tmp_path):
    p = tmp_path / "uni.json"
    p.write_text(json.dumps([{"address": "aabbccddeeff", "name": "WH-1000XM5 \U0001f3a7 テスト",
                              "battery": 40, "source": "pnp", "connected": False}]),
                 encoding="utf-8")
    return str(p)


def _plain_env():
    env = dict(ENV)
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)
    return env


@pytest.mark.parametrize("args", [["list", "--json"], ["list"],
                                  ["publish", "--dry-run", "--node-id", "x"]])
def test_sentinel_f1_non_ascii_device_name_piped(tmp_path, empty_cfg, args):
    """A device named with an emoji or CJK text must not crash `list`/`--dry-run` when stdout is
    a pipe (Scheduled Task log, `| ConvertFrom-Json`). Windows pipes default to cp1252."""
    r = _run([*args, "--fake-devices", _uni_fixture(tmp_path), "--config", empty_cfg],
             env=_plain_env())
    assert r.returncode == 0, r.stderr[-600:]
    if args == ["list", "--json"]:
        assert json.loads(r.stdout)[0]["name"] == "WH-1000XM5 \U0001f3a7 テスト"
