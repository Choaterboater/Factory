"""A reader that returns fixed devices, from a list or a JSON file in the `list --json` shape."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path

from btbattery.model import SOURCES, Reading

_ADDR = re.compile(r"^[0-9a-f]{12}$")


class FakeReaderError(ValueError):
    pass


def reading_from_dict(obj: object) -> Reading:
    if not isinstance(obj, dict):
        raise FakeReaderError(f"device entry must be an object, got {obj!r}")
    keys = {"address", "name", "battery", "source", "connected"}
    if set(obj) != keys:
        raise FakeReaderError(f"device entry must have exactly the keys {sorted(keys)}: {obj!r}")
    addr, battery = obj["address"], obj["battery"]
    if not isinstance(addr, str) or not _ADDR.match(addr):
        raise FakeReaderError(f"address must be 12 lowercase hex characters: {addr!r}")
    if isinstance(battery, bool) or not isinstance(battery, int) or not 0 <= battery <= 100:
        raise FakeReaderError(f"battery must be an int 0..100: {battery!r}")
    if obj["source"] not in SOURCES:
        raise FakeReaderError(f"source must be one of {SOURCES}: {obj['source']!r}")
    if not isinstance(obj["connected"], bool) or not isinstance(obj["name"], str):
        raise FakeReaderError(f"connected must be bool and name a string: {obj!r}")
    return Reading(addr, obj["name"], battery, obj["source"], obj["connected"])


class FakeReader:
    def __init__(self, readings: Iterable[Reading]):
        self.readings = sorted(readings, key=lambda r: r.address)

    @classmethod
    def from_file(cls, path: str | Path) -> FakeReader:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise FakeReaderError(f"cannot load fake devices from {path}: {exc}") from exc
        if not isinstance(data, list):
            raise FakeReaderError(f"{path}: expected a JSON array")
        return cls(reading_from_dict(o) for o in data)

    def read(self) -> list[Reading]:
        return list(self.readings)
