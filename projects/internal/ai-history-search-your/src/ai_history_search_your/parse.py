"""Pure transcript parsing: bytes in, extracted rows out. No I/O here."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

EDIT_TOOLS = {"Edit": "file_path", "Write": "file_path", "NotebookEdit": "notebook_path"}
TITLE_KINDS = {"custom-title": "customTitle", "ai-title": "aiTitle"}


@dataclass
class Message:
    session_id: str | None
    role: str
    timestamp: str | None
    cwd: str | None
    git_branch: str | None
    entrypoint: str | None
    is_sidechain: bool
    text: str


@dataclass
class Edit:
    session_id: str | None
    path: str
    tool: str
    timestamp: str | None
    is_sidechain: bool


@dataclass
class FileResult:
    """Everything extracted from one transcript file."""

    messages: list[Message] = field(default_factory=list)
    edits: list[Edit] = field(default_factory=list)
    # (session_id, kind) -> title; later records overwrite earlier ones (last one wins).
    titles: dict[tuple[str | None, str], str] = field(default_factory=dict)
    bash_calls: Counter[str | None] = field(default_factory=Counter)
    records: Counter[str] = field(default_factory=Counter)
    other_types: Counter[str] = field(default_factory=Counter)
    bad_lines: int = 0


def _str_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _text_blocks(content: Any) -> str:
    """`str` content as is; for a list, the `text` of every text block joined with newlines."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            b["text"]
            for b in content
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
        ]
        return "\n".join(parts)
    return ""


def _message_content(record: dict[str, Any]) -> Any:
    msg = record.get("message")
    return msg.get("content") if isinstance(msg, dict) else None


def _make_message(record: dict[str, Any], role: str, text: str) -> Message:
    return Message(
        session_id=_str_or_none(record.get("sessionId")),
        role=role,
        timestamp=_str_or_none(record.get("timestamp")),
        cwd=_str_or_none(record.get("cwd")),
        git_branch=_str_or_none(record.get("gitBranch")),
        entrypoint=_str_or_none(record.get("entrypoint")),
        is_sidechain=record.get("isSidechain") is True,
        text=text,
    )


def parse_line(line: bytes) -> dict[str, Any] | None:
    """Decode one JSONL line. Returns None for a bad line (invalid UTF-8/JSON or not an object)."""
    try:
        value = json.loads(line.decode("utf-8"))
    except ValueError:  # includes UnicodeDecodeError and JSONDecodeError
        return None
    return value if isinstance(value, dict) else None


def apply_record(result: FileResult, record: dict[str, Any]) -> None:
    """Fold one parsed record into `result`, following the parsing rules."""
    rtype = record.get("type")
    session = _str_or_none(record.get("sessionId"))
    if rtype == "user":
        result.records["user"] += 1
        text = _text_blocks(_message_content(record))
        if text.strip():
            result.messages.append(_make_message(record, "user", text))
    elif rtype == "assistant":
        result.records["assistant"] += 1
        content = _message_content(record)
        text = _text_blocks(content)
        if text.strip():
            result.messages.append(_make_message(record, "assistant", text))
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name")
            if name == "Bash":
                result.bash_calls[session] += 1
            elif name in EDIT_TOOLS:
                tool_input = block.get("input")
                path = tool_input.get(EDIT_TOOLS[name]) if isinstance(tool_input, dict) else None
                if isinstance(path, str) and path:
                    result.edits.append(
                        Edit(
                            session_id=session,
                            path=path,
                            tool=name,
                            timestamp=_str_or_none(record.get("timestamp")),
                            is_sidechain=record.get("isSidechain") is True,
                        )
                    )
    elif rtype in TITLE_KINDS:
        result.records[rtype] += 1
        title = record.get(TITLE_KINDS[rtype])
        if isinstance(title, str) and title.strip():
            result.titles[(session, rtype)] = title
    else:
        result.other_types[rtype if isinstance(rtype, str) else "<none>"] += 1


def parse_lines(lines: Iterable[bytes]) -> FileResult:
    """Parse an iterable of raw JSONL lines (as read from a file opened with "rb")."""
    result = FileResult()
    for line in lines:
        if not line.strip():
            continue
        record = parse_line(line)
        if record is None:
            result.bad_lines += 1
            continue
        apply_record(result, record)
    return result
