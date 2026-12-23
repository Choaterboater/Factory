"""Pure scanning logic: find rule matches in markdown text and expand paths into files."""

from __future__ import annotations

import os
import sys
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .markdown import prepare
from .rules import Rule, active_rules, compile_rule

MARKDOWN_SUFFIXES = (".md", ".markdown")
SKIP_DIRS = {"node_modules"}
STDIN = "-"
STDIN_NAME = "<stdin>"


@dataclass(frozen=True)
class Finding:
    line: int
    col: int
    rule: str
    category: str
    match: str
    suggestion: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def check_text(
    text: str, rules: Iterable[Rule] | None = None, ignore: Iterable[str] = ()
) -> list[Finding]:
    """Return findings for `text`, sorted by (line, col, rule). Columns are 1-based characters.

    `ignore` holds rule ids or matched phrases (case- and whitespace-insensitive) to drop.
    """
    if text.startswith("\ufeff"):
        text = text[1:]
    rules = active_rules() if rules is None else list(rules)
    drop = {_norm(x) for x in ignore}
    masked, ignored_lines = prepare(text)
    line_starts = [0] + [i + 1 for i, ch in enumerate(text) if ch == "\n"]

    findings: list[Finding] = []
    for rule in rules:
        if rule.id.lower() in drop:
            continue
        for m in compile_rule(rule).finditer(masked):
            if m.start() == m.end():
                continue
            line = bisect_right(line_starts, m.start())
            if line in ignored_lines:
                continue
            phrase = " ".join(text[m.start() : m.end()].split())
            if _norm(phrase) in drop:
                continue
            col = m.start() - line_starts[line - 1] + 1
            findings.append(Finding(line, col, rule.id, rule.category, phrase, rule.suggestion))
    findings.sort(key=lambda f: (f.line, f.col, f.rule))
    return findings


def _walk_markdown(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
        for name in filenames:
            if name.lower().endswith(MARKDOWN_SUFFIXES):
                found.append(Path(dirpath, name))
    return found


def expand_paths(paths: Sequence[str]) -> tuple[list[str], list[tuple[str, str]]]:
    """Turn CLI arguments into a sorted, de-duplicated list of files to scan.

    Returns `(files, errors)`; `files` holds POSIX-style paths (or "-" for stdin, first),
    `errors` holds `(argument, reason)` for paths that do not exist.
    """
    files: set[str] = set()
    errors: list[tuple[str, str]] = []
    use_stdin = False
    for arg in paths:
        if arg == STDIN:
            use_stdin = True
            continue
        p = Path(arg)
        if p.is_dir():
            files.update(f.as_posix() for f in _walk_markdown(p))
        elif p.exists():
            files.add(p.as_posix())
        else:
            errors.append((arg, "no such file or directory"))
    ordered = sorted(files)
    if use_stdin:
        ordered.insert(0, STDIN)
    return ordered, errors


def read_text(path: str) -> str:
    """Read a file (or stdin for "-") as UTF-8, replacing bad bytes and dropping a BOM."""
    if path == STDIN:
        text = sys.stdin.read()
    else:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    return text[1:] if text.startswith("\ufeff") else text


def check_paths(
    paths: Sequence[str], rules: Iterable[Rule] | None = None, ignore: Iterable[str] = ()
) -> tuple[list[tuple[str, list[Finding]]], list[tuple[str, str]]]:
    """Scan every file the arguments name. Returns `(results, errors)`.

    `results` is `[(display_path, findings), ...]` in output order; `errors` is
    `[(path, reason), ...]` for missing or unreadable paths. Other paths are still scanned.
    """
    rules = active_rules() if rules is None else list(rules)
    ignore = list(ignore)
    files, errors = expand_paths(paths)
    results: list[tuple[str, list[Finding]]] = []
    for path in files:
        try:
            text = read_text(path)
        except OSError as exc:
            errors.append((path, exc.strerror or str(exc)))
            continue
        name = STDIN_NAME if path == STDIN else path
        results.append((name, check_text(text, rules, ignore)))
    return results, errors
