"""Markdown awareness: blank out text that is not prose, and read slop-check directives.

Every function here keeps offsets stable: masked characters become spaces, line breaks
(`\\n` and `\\r`) are kept, so line and column numbers in the masked text are the original ones.
"""

from __future__ import annotations

import re

_FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
_PARA_BREAK = re.compile(r"\n[ \t\r]*\n")

_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_LINK_DEST = re.compile(r"(?<=\])\((?:[^()\n]|\([^()\n]*\))*\)")
_REF_DEF = re.compile(r"^ {0,3}\[(?!\^)[^\]\n]+\]:([^\n]*)", re.MULTILINE)
_AUTOLINK = re.compile(r"<(?:[a-zA-Z][a-zA-Z0-9+.-]{1,31}:[^<>\s]*|[^<>\s@]+@[^<>\s]+)>")
_BARE_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'`]+", re.IGNORECASE)

_DIRECTIVE = re.compile(
    r"<!--\s*slop-check\s*:\s*(ignore-next-line|ignore-line|off|on)\s*-->", re.IGNORECASE
)


def _blank(chars: list[str], start: int, end: int) -> None:
    for i in range(start, end):
        if chars[i] not in "\r\n":
            chars[i] = " "


def _mask_blocks(text: str, chars: list[str]) -> None:
    """Front matter, fenced code and indented code (line-based)."""
    lines = text.split("\n")
    offsets = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += len(line) + 1

    def span(i: int) -> tuple[int, int]:
        return offsets[i], offsets[i] + len(lines[i])

    first = 0
    head = lines[0].lstrip("\ufeff").rstrip() if lines else ""
    if head in ("---", "+++"):
        closers = {head, "..."} if head == "---" else {head}
        for j in range(1, len(lines)):
            if lines[j].rstrip() in closers:
                _blank(chars, offsets[0], span(j)[1])
                first = j + 1
                break

    fence: tuple[str, int] | None = None
    prev = "blank"  # kind of the previous line: blank, code or text
    in_list = False
    for i in range(first, len(lines)):
        line = lines[i].rstrip("\r")
        start, end = span(i)
        if fence is not None:
            _blank(chars, start, end)
            m = _FENCE_CLOSE.match(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1]:
                fence = None
                prev = "code"
            continue
        if not line.strip():
            prev = "blank"
            continue
        indented = line.startswith("    ") or line.startswith("\t")
        if indented and prev in ("blank", "code") and not in_list:
            _blank(chars, start, end)
            prev = "code"
            continue
        m = _FENCE_OPEN.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            _blank(chars, start, end)
            fence = (m.group(1)[0], len(m.group(1)))
            continue
        if _LIST_ITEM.match(line):
            in_list = True
        elif not line[0].isspace() and prev == "blank":
            in_list = False
        prev = "text"


def _mask_inline_code(text: str, chars: list[str]) -> None:
    """Code spans: a backtick run closed by the next run of the same length in the paragraph."""
    runs = [(m.start(), m.end()) for m in re.finditer(r"`+", text)]
    i = 0
    while i < len(runs):
        start, end = runs[i]
        width = end - start
        for j in range(i + 1, len(runs)):
            s2, e2 = runs[j]
            if _PARA_BREAK.search(text, end, s2):
                break
            if e2 - s2 == width:
                _blank(chars, start, e2)
                i = j
                break
        i += 1


def _mask_code(text: str) -> str:
    chars = list(text)
    _mask_blocks(text, chars)
    staged = "".join(chars)
    _mask_inline_code(staged, chars)
    return "".join(chars)


def _mask_rest(text: str) -> str:
    """HTML comments, link destinations, reference definitions, autolinks and bare URLs."""
    chars = list(text)
    for m in _COMMENT.finditer(text):
        _blank(chars, m.start(), m.end())
    for m in _LINK_DEST.finditer(text):
        _blank(chars, m.start(), m.end())
    for m in _REF_DEF.finditer(text):
        _blank(chars, m.start(1), m.end(1))
    for m in _AUTOLINK.finditer(text):
        _blank(chars, m.start(), m.end())
    for m in _BARE_URL.finditer(text):
        _blank(chars, m.start(), m.end())
    return "".join(chars)


def mask_markdown(text: str) -> str:
    """Return `text` with everything out of scope replaced by spaces (same length, same breaks)."""
    return _mask_rest(_mask_code(text))


def _ignored_lines(code_masked: str) -> set[int]:
    """1-based line numbers silenced by `<!-- slop-check: ... -->` directives."""
    ignored: set[int] = set()
    off_from: int | None = None
    for m in _DIRECTIVE.finditer(code_masked):
        line = code_masked.count("\n", 0, m.start()) + 1
        kind = m.group(1).lower()
        if kind == "ignore-line":
            ignored.add(line)
        elif kind == "ignore-next-line":
            ignored.add(line + 1)
        elif kind == "off":
            if off_from is None:
                off_from = line
        elif off_from is not None:  # "on"
            ignored.update(range(off_from, line + 1))
            off_from = None
    if off_from is not None:
        ignored.update(range(off_from, code_masked.count("\n") + 2))
    return ignored


def prepare(text: str) -> tuple[str, set[int]]:
    """Mask `text` and collect directive-ignored lines.

    Directives are read after code is masked (so a directive quoted in a code sample does
    nothing) but before HTML comments are masked (directives are comments).
    """
    code_masked = _mask_code(text)
    return _mask_rest(code_masked), _ignored_lines(code_masked)
