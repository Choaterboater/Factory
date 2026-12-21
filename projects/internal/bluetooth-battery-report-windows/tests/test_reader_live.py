"""AC4, AC5, AC9: the real WinRT reader on this PC. No device count is asserted."""

import json
import re
import subprocess
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("live Bluetooth reader needs Windows", allow_module_level=True)
try:
    import winrt.windows.devices.enumeration  # noqa: F401
except ImportError:
    pytest.skip("winrt packages are not installed", allow_module_level=True)

from btbattery.reader_winrt import WinRTReader  # noqa: E402

ADDR = re.compile(r"^[0-9a-f]{12}$")
KEYS = {"address", "name", "battery", "source", "connected"}


def check_shape(items: list[dict]) -> None:
    assert isinstance(items, list)
    seen = set()
    for item in items:
        assert set(item) == KEYS
        assert ADDR.match(item["address"])
        assert isinstance(item["battery"], int) and not isinstance(item["battery"], bool)
        assert 0 <= item["battery"] <= 100
        assert item["source"] in ("pnp", "pnp_alt")
        assert isinstance(item["connected"], bool)
        assert isinstance(item["name"], str) and item["name"]
        assert item["address"] not in seen
        seen.add(item["address"])


def test_ac9_live_reader_shape():
    check_shape([r.to_dict() for r in WinRTReader().read()])


@pytest.mark.parametrize("prefix", [["btbattery"], [sys.executable, "-W", "error::DeprecationWarning",
                                                    "-m", "btbattery"]])
def test_ac4_ac5_list_json_live(prefix):
    if prefix == ["btbattery"]:
        import shutil

        exe = shutil.which("btbattery")
        if exe is None:
            pytest.fail("btbattery console script not installed; run pip install -e .[dev]")
        prefix = [exe]
    proc = subprocess.run([*prefix, "list", "--json"], capture_output=True, text=True,
                          timeout=60, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    items = json.loads(proc.stdout)
    check_shape(items)
    assert items == sorted(items, key=lambda i: i["address"])
    assert "DeprecationWarning" not in proc.stderr
