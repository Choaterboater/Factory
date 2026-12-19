"""Live run transcripts: every engine run streams readable progress lines to
$FACTORY_HOME/runs/<run id>.log while it works, so the dashboard can show what an agent is doing."""
from pathlib import Path

from . import config

TAIL_BYTES = 256 * 1024


def path(run_id: int) -> Path:
    return config.home() / "runs" / f"{int(run_id)}.log"


def tail(run_id: int, lines: int = 400) -> list[str]:
    """The last `lines` lines of a run's transcript ([] when it has none yet)."""
    return tail_file(path(run_id), lines)


def tail_file(p: Path, lines: int = 400) -> list[str]:
    if not p.exists():
        return []
    with open(p, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - TAIL_BYTES))
        data = f.read().decode("utf-8", errors="replace")
    out = data.splitlines()
    if size > TAIL_BYTES and out:
        out = out[1:]  # first line is probably cut in half
    return out[-lines:]


KINDS = (("▸", "tool"), ("💬", "say"), ("↳", "result"), ("✗", "error"), ("✓", "done"), ("●", "meta"),
         ("$ ", "meta"), ("■", "meta"))


def kind(text: str) -> str:
    s = text.lstrip()
    return next((k for prefix, k in KINDS if s.startswith(prefix)), "raw")


def rows(run_id: int, lines: int = 400) -> list[dict]:
    """Transcript lines split into {ts, text, kind} for display."""
    return rows_of(path(run_id), lines)


def rows_of(p: Path, lines: int = 400) -> list[dict]:
    out = []
    for raw in tail_file(p, lines):
        ts, text = (raw[:8], raw[9:]) if len(raw) > 9 and raw[2] == ":" and raw[5] == ":" else ("", raw)
        out.append({"ts": ts, "text": text, "kind": kind(text)})
    return out


def last(run_id: int) -> str:
    """The latest progress line without its timestamp, for one-line "doing now" summaries."""
    for line in reversed(tail(run_id, 40)):
        text = line[9:] if len(line) > 9 and line[2] == ":" and line[5] == ":" else line
        if text.strip() and not text.startswith("  ↳"):
            return text.strip()
    return ""
