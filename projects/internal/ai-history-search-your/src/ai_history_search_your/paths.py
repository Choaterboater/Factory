"""Resolve the transcript root and the index DB path, and guard against writing inside the root."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from pathlib import Path, PurePath

ROOT_ENV = "AI_HISTORY_ROOT"
DB_ENV = "AI_HISTORY_DB"
EXCLUDE_ENV = "AI_HISTORY_EXCLUDE_SESSION"


def default_root(home: Path | None = None) -> Path:
    """`~/.claude/projects`."""
    return (home or Path.home()) / ".claude" / "projects"


def default_db_path(environ: Mapping[str, str], os_name: str, home: Path | None = None) -> Path:
    """Platform default for the index DB. Pure: depends only on its arguments."""
    home = home or Path.home()
    if os_name == "nt":
        base = environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        return Path(base) / "ai-history" / "index.db"
    base = environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    return Path(base) / "ai-history" / "index.db"


def resolve_root(flag: str | None, environ: Mapping[str, str]) -> Path:
    """Flag beats env var beats default."""
    value = flag or environ.get(ROOT_ENV)
    return Path(value).expanduser() if value else default_root()


def resolve_db(flag: str | None, environ: Mapping[str, str], os_name: str | None = None) -> Path:
    """Flag beats env var beats platform default."""
    value = flag or environ.get(DB_ENV)
    if value:
        return Path(value).expanduser()
    return default_db_path(environ, os_name or os.name)


def resolve_excludes(flags: Sequence[str] | None, environ: Mapping[str, str]) -> list[str]:
    """Session ids hidden from `ask`: the repeatable flag if given, else the comma-separated env var."""
    if flags:
        return [s.strip() for s in flags if s.strip()]
    raw = environ.get(EXCLUDE_ENV, "")
    return [s.strip() for s in raw.split(",") if s.strip()]


def is_inside(path: Path, root: Path) -> bool:
    """True when `path` resolves to `root` itself or somewhere beneath it (case-insensitive on Windows)."""
    p = PurePath(os.path.normcase(str(path.resolve())))
    r = PurePath(os.path.normcase(str(root.resolve())))
    return p == r or p.is_relative_to(r)
