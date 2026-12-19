"""Clean third-party text (event messages, service descriptions, update titles) before it reaches the model."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

LONG_TEXT_FIELDS = frozenset({"message", "description", "command", "title", "binary_path"})
BRIEF_MAX = 300
FULL_MAX = 4000


def clean(text: Any, max_len: int | None = None) -> str:
    """Strip ANSI sequences and control/format characters (keeping ``\\n`` and ``\\t``).

    When ``max_len`` is given and the text is longer, cut it to ``max_len`` characters ending in "…".
    """
    if text is None:
        return ""
    s = _ANSI.sub("", str(text))
    s = "".join(
        ch for ch in s if ch in "\n\t" or unicodedata.category(ch) not in ("Cc", "Cf")
    )
    if max_len is not None and len(s) > max_len:
        s = s[: max_len - 1] + "…"
    return s


def clean_item(item: dict[str, Any], detail: str) -> dict[str, Any]:
    """Clean every string value of a back-end item; cut the long-text fields by detail level."""
    max_len = FULL_MAX if detail == "full" else BRIEF_MAX
    out: dict[str, Any] = {}
    for key, value in item.items():
        if isinstance(value, str):
            out[key] = clean(value, max_len if key in LONG_TEXT_FIELDS else None)
        else:
            out[key] = value
    return out
