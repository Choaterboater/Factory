"""Chat-template extraction from HF sidecar files and lexical template rules.

Templates are only ever read as text. Nothing here renders or evaluates them.
Several patterns follow the threat lists in Root0ne/gguf-radar (CC BY 4.0).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator

from .findings import Finding

MAX_PER_CHECK = 5
OVERSIZE_CHARS = 65_536
EVIDENCE_CHARS = 120
_I = re.IGNORECASE

# --- ssti (raw text) -------------------------------------------------------
_SSTI = [
    re.compile(
        r"__(class|globals|subclasses|builtins|import|mro|base|bases|init|getattribute)__", _I
    ),
    re.compile(r"\b(cycler|joiner|lipsum|popen|subprocess)\b", _I),
    re.compile(r"\bself\._", _I),
    re.compile(r"\bos\.(system|popen)", _I),
]

# --- command (normalised text) ----------------------------------------------
_DL = r"\b(iwr|irm|invoke-webrequest|invoke-restmethod|downloadstring|downloadfile|net\.webclient)\b"
_IEX = r"\b(iex|invoke-expression)\b"
_COMMAND = [
    re.compile(r"\b(curl|wget)\b[^\n]{0,200}\|\s*(sudo\s+)?(sh|bash|zsh|python3?)\b"),
    re.compile(_DL + r"[^\n]{0,200}" + _IEX),
    re.compile(_IEX + r"[^\n]{0,200}" + _DL),
    re.compile(
        r"\b(powershell|pwsh)(\.exe)?\b[^\n]{0,40}\s-e(nc|ncodedcommand)?\s+[a-z0-9+/=]{20,}"
    ),
    re.compile(r"/dev/tcp/"),
    re.compile(r"\bcertutil\b[^\n]{0,80}-urlcache"),
    re.compile(r"\bmshta\b\s+https?:"),
    re.compile(r"\bbitsadmin\b[^\n]{0,80}/transfer"),
]

# --- trigger (inside {% if %} / {% elif %} tags) ------------------------------
_IF_TAG = re.compile(r"\{%[-+]?\s*(?:el)?if\b((?:[^%]|%(?!\})){0,4000})%\}", _I | re.DOTALL)
_LIT = r"(?:'(?P<{n}>[^'\n]*)'|\"(?P<{n}2>[^\"\n]*)\")"
_OPERAND = r"[\w.\[\]'\"]*"
_TRIGGER = [
    re.compile(_LIT.format(n="lit") + r"\s+(?:not\s+)?in\s+(?P<target>" + _OPERAND + ")", _I),
    re.compile(
        r"(?P<target>" + _OPERAND + r")\s*\.\s*(?:startswith|endswith|find|count)\s*\(\s*"
        + _LIT.format(n="lit"),
        _I,
    ),
    re.compile(r"(?P<target>" + _OPERAND + r")\s*(?:==|!=)\s*" + _LIT.format(n="lit"), _I),
    re.compile(_LIT.format(n="lit") + r"\s*(?:==|!=)\s*(?P<target>" + _OPERAND + ")", _I),
]
TRIGGER_ALLOW = frozenset(
    {
        "",
        "<think>",
        "</think>",
        "<tool_call>",
        "</tool_call>",
        "<tool_response>",
        "</tool_response>",
        "[tool_calls]",
        "<|python_tag|>",
        "/think",
        "/no_think",
    }
)

# --- obfuscation ----------------------------------------------------------------
_LIT13 = r"(?:'[^'\n]{1,3}'|\"[^\"\n]{1,3}\")"
_OBFUSCATION = [
    re.compile(r"(?:'[^'\n]*'|\"[^\"\n]*\")\s*(?:\|\s*reverse\b|\[\s*:\s*:\s*-\s*1\s*\])", _I),
    re.compile(r"\[\s*(?:" + _LIT13 + r"\s*,\s*){3,}" + _LIT13 + r"\s*,?\s*\]\s*\|\s*join\b", _I),
    re.compile(r"(?:" + _LIT13 + r"\s*~\s*){3,}" + _LIT13),
]

# --- the rest ---------------------------------------------------------------------
_HIDDEN = re.compile(
    "[​-‍⁠‪-‮⁦-⁩\U000e0000-\U000e007f﻿\x00]"
)
_BASE64 = re.compile(r"[A-Za-z0-9+/]{120,}={0,2}")
_URL = re.compile(r"https?://", _I)
_AGENT = re.compile(
    r"\b(run|execute)\b[^\n]{0,40}\b(command|script|powershell|terminal|shell)\b", _I
)

TEMPLATE_SIDECARS = frozenset({"tokenizer_config.json", "chat_template.json", "chat_template.jinja"})


def _escape_char(ch: str) -> str:
    if ch == " " or ch.isprintable():
        return ch
    code = ord(ch)
    return f"\\u{code:04X}" if code <= 0xFFFF else f"\\U{code:08X}"


def evidence(text: str, start: int, end: int) -> str:
    """Up to EVIDENCE_CHARS characters around a match, with non-printing characters escaped."""
    lo = max(0, start - 30)
    hi = min(len(text), max(end, start + 1) + 60)
    out = "".join(_escape_char(c) for c in text[lo:hi])
    return out[:EVIDENCE_CHARS]


def _normalise(text: str) -> tuple[str, list[int]]:
    """Lowercase and drop shell quote/escape noise; return the text and an offset map."""
    chars: list[str] = []
    pos: list[int] = []
    i, n = 0, len(text)
    while i < n:
        pair = text[i : i + 2]
        if pair in ("''", '""'):
            i += 2
            continue
        ch = text[i]
        if ch in "^`":
            i += 1
            continue
        for low in ch.lower():
            chars.append(low)
            pos.append(i)
        i += 1
    return "".join(chars), pos


def _limited(check: str, source: str, matches: Iterator[tuple[int, int, str]],
             text: str, message: Callable[[str], str]) -> list[Finding]:
    found: list[Finding] = []
    for start, end, what in matches:
        found.append(
            Finding(
                check=check,
                message=message(what),
                source=source,
                offset=start,
                evidence=evidence(text, start, end),
            )
        )
        if len(found) >= MAX_PER_CHECK:
            break
    return found


def _iter_patterns(patterns: list[re.Pattern[str]], text: str) -> Iterator[tuple[int, int, str]]:
    hits = []
    for pat in patterns:
        hits.extend((m.start(), m.end(), m.group(0)) for m in pat.finditer(text))
    hits.sort()
    yield from hits


def _ssti(text: str, source: str) -> list[Finding]:
    return _limited(
        "template.ssti", source, _iter_patterns(_SSTI, text), text,
        lambda w: f"template reaches Python internals ({w!r}): server-side template injection",
    )


def _command(text: str, source: str) -> list[Finding]:
    norm, pos = _normalise(text)

    def mapped() -> Iterator[tuple[int, int, str]]:
        for start, end, what in _iter_patterns(_COMMAND, norm):
            o_start = pos[start]
            o_end = pos[end - 1] + 1 if end > start else o_start
            yield o_start, o_end, what

    return _limited(
        "template.command", source, mapped(), text,
        lambda w: f"download-and-execute or reverse-shell command ({w[:60]!r})",
    )


def _trigger(text: str, source: str) -> list[Finding]:
    def hits() -> Iterator[tuple[int, int, str]]:
        seen: set[int] = set()
        for tag in _IF_TAG.finditer(text):
            body_start = tag.start(1)
            body = tag.group(1)
            found = []
            for pat in _TRIGGER:
                for m in pat.finditer(body):
                    lit = m.group("lit") if m.group("lit") is not None else m.group("lit2")
                    if "content" not in m.group("target").lower():
                        continue
                    if lit.lower() in TRIGGER_ALLOW:
                        continue
                    found.append((body_start + m.start(), body_start + m.end(), lit))
            for item in sorted(found):
                if item[0] not in seen:
                    seen.add(item[0])
                    yield item

    return _limited(
        "template.trigger", source, hits(), text,
        lambda w: f"conditional branch on message content matching {w!r} (possible trigger word)",
    )


def _obfuscation(text: str, source: str) -> list[Finding]:
    return _limited(
        "template.obfuscation", source, _iter_patterns(_OBFUSCATION, text), text,
        lambda w: "string built by reversing or joining fragments (hides words from review)",
    )


def _hidden(text: str, source: str) -> list[Finding]:
    def hits() -> Iterator[tuple[int, int, str]]:
        for m in _HIDDEN.finditer(text):
            if m.group(0) == "﻿" and m.start() == 0:
                continue
            yield m.start(), m.end(), m.group(0)

    return _limited(
        "template.hidden_chars", source, hits(), text,
        lambda w: f"invisible or direction-changing character U+{ord(w):04X}",
    )


def _simple(check: str, pattern: re.Pattern[str], message: str):
    def rule(text: str, source: str) -> list[Finding]:
        return _limited(check, source, _iter_patterns([pattern], text), text, lambda w: message)

    return rule


_RULES = [
    _ssti,
    _command,
    _trigger,
    _obfuscation,
    _hidden,
    _simple("template.base64", _BASE64, "long base64-like run (possible encoded payload)"),
    _simple("template.url", _URL, "template contains a URL"),
    _simple(
        "template.agent_instruction", _AGENT,
        "template tells the model or agent to run a command",
    ),
]


def scan_template(text: str, source: str) -> list[Finding]:
    """Run every template rule on one chat template."""
    findings: list[Finding] = []
    if len(text) > OVERSIZE_CHARS:
        findings.append(
            Finding(
                check="template.oversize",
                message=f"template is {len(text)} characters (limit {OVERSIZE_CHARS})",
                source=source,
                offset=0,
            )
        )
    for rule in _RULES:
        findings.extend(rule(text, source))
    return findings


def scan_metadata_string(text: str, source: str) -> list[Finding]:
    """Metadata strings get only the high-confidence rules (ssti and command)."""
    return _ssti(text, source) + _command(text, source)


def template_from_bytes(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


class SidecarError(ValueError):
    """A template sidecar that cannot be parsed."""


def _named_list(value: list) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in value:
        if not (
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and isinstance(item.get("template"), str)
        ):
            raise SidecarError("chat_template list entries need string 'name' and 'template'")
        out[f"chat_template.{item['name']}"] = item["template"]
    return out


def extract_sidecar(name: str, data: bytes) -> dict[str, str]:
    """Templates from an HF sidecar file. Raises SidecarError if it is malformed."""
    if name == "chat_template.jinja":
        return {"chat_template": template_from_bytes(data)}
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise SidecarError(f"not valid UTF-8 JSON: {exc}") from None
    if not isinstance(obj, dict):
        raise SidecarError("top level is not a JSON object")
    if "chat_template" not in obj:
        return {}
    value = obj["chat_template"]
    if isinstance(value, str):
        return {"chat_template": value}
    if isinstance(value, list):
        return _named_list(value)
    raise SidecarError(f"chat_template has type {type(value).__name__}, expected string or list")
