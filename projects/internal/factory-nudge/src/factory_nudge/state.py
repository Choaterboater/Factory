"""F4: the JSON state file that stops repeat alerts. Written atomically."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = 1
DEFAULT_STATE = Path.home() / ".factory-nudge" / "state.json"


def load(path: str | Path) -> dict[str, dict]:
    """Return the alerts map. Missing file = empty; unreadable/invalid = empty plus one stderr line."""
    p = Path(path)
    if not p.exists():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        alerts = data["alerts"]
        if data.get("version") != VERSION or not isinstance(alerts, dict):
            raise ValueError("unexpected layout")
        if not all(isinstance(v, dict) for v in alerts.values()):
            raise ValueError("unexpected entry")
        return alerts
    except (OSError, ValueError, KeyError, TypeError) as ex:
        print(f"factory-nudge: ignoring unreadable state file {p}: {ex}", file=sys.stderr)
        return {}


def save(path: str | Path, alerts: dict[str, dict]) -> None:
    """Write via a temp file in the same folder, then os.replace, so a crash never truncates it."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"version": VERSION, "alerts": alerts}, indent=2, sort_keys=True) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
