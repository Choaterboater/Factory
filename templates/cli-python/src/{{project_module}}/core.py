"""Pure logic, kept separate from argument parsing so it is easy to test and reuse."""

from __future__ import annotations

from pathlib import Path


def greet(name: str, shout: bool = False) -> str:
    message = f"Hello, {name}!"
    return message.upper() if shout else message


def file_report(path: Path, pattern: str = "*") -> dict[str, int]:
    files = [path] if path.is_file() else [p for p in path.rglob(pattern) if p.is_file()]
    return {
        "files": len(files),
        "bytes": sum(p.stat().st_size for p in files),
    }
