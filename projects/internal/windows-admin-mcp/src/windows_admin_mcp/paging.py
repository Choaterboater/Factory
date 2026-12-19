"""Offset/limit paging with ``next_call`` and a per-result character budget (SPEC F6)."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any, TypeVar

from windows_admin_mcp.models import NextCall, ReadResult

DEFAULT_MAX_CHARS = 20000

R = TypeVar("R", bound=ReadResult)


def max_chars() -> int:
    raw = os.environ.get("WINDOWS_ADMIN_MCP_MAX_CHARS", "")
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MAX_CHARS
    return value if value > 0 else DEFAULT_MAX_CHARS


def page(
    items: list[Any], offset: int, limit: int, tool: str, args: dict[str, Any]
) -> tuple[list[Any], str, NextCall | None]:
    """Slice ``items[offset:offset+limit]``; ``truncated`` plus ``next_call`` when more follow."""
    kept = items[offset : offset + limit]
    return kept, *_status_for(len(items), offset, len(kept), tool, args)


def _status_for(
    available: int, offset: int, kept: int, tool: str, args: dict[str, Any]
) -> tuple[str, NextCall | None]:
    if offset + kept < available:
        return "truncated", NextCall(tool=tool, arguments={**args, "offset": offset + kept})
    return "ok", None


def paged_result(
    build: Callable[..., R],
    items: list[Any],
    offset: int,
    limit: int,
    tool: str,
    args: dict[str, Any],
    budget: int | None = None,
    **fields: Any,
) -> R:
    """Page ``items`` and build the result, dropping trailing items while it exceeds the budget.

    ``items`` holds everything available from ``offset`` onwards (and before it); ``build`` is the
    result model class. At least one item is always kept when any are on the page.
    """
    limit_chars = max_chars() if budget is None else budget
    kept, status, next_call = page(items, offset, limit, tool, args)
    result = build(items=kept, status=status, next_call=next_call, **fields)
    while len(result.model_dump_json()) > limit_chars and len(kept) > 1:
        kept = kept[:-1]
        status, next_call = _status_for(len(items), offset, len(kept), tool, args)
        result = build(items=kept, status=status, next_call=next_call, **fields)
    return result
