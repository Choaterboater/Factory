"""Finding model, severities and the table of stable check IDs."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

SEVERITIES = ("clean", "incomplete", "suspicious", "error", "malicious")
_RANK = {name: i for i, name in enumerate(SEVERITIES)}

# Stable check IDs -> severity. Tests and SARIF rule IDs rely on these names.
CHECKS: dict[str, str] = {
    "gguf.malformed": "error",
    "gguf.unsupported_version": "incomplete",
    "gguf.unknown_tensor_type": "incomplete",
    "gguf.truncated": "error",
    "gguf.overlap": "error",
    "gguf.gap": "suspicious",
    "gguf.nonzero_padding": "suspicious",
    "gguf.trailing_data": "malicious",
    "safetensors.malformed": "error",
    "safetensors.unknown_dtype": "incomplete",
    "safetensors.size_mismatch": "error",
    "safetensors.overlap": "error",
    "safetensors.gap": "suspicious",
    "safetensors.truncated": "error",
    "safetensors.trailing_data": "malicious",
    "pickle.refused": "suspicious",
    "template.ssti": "malicious",
    "template.command": "malicious",
    "template.trigger": "suspicious",
    "template.obfuscation": "suspicious",
    "template.hidden_chars": "suspicious",
    "template.base64": "suspicious",
    "template.url": "suspicious",
    "template.agent_instruction": "suspicious",
    "template.oversize": "suspicious",
    "sidecar.malformed": "error",
    "file.unreadable": "error",
    "file.symlink": "incomplete",
    "lock.changed": "error",
    "lock.missing": "error",
    "lock.extra": "error",
}

IGNORABLE = frozenset({"incomplete", "suspicious"})


@dataclass
class Finding:
    check: str
    message: str
    file: str = ""
    source: str | None = None
    offset: int | None = None
    evidence: str | None = None
    ignored: bool = False
    ignore_reason: str | None = None

    @property
    def severity(self) -> str:
        return CHECKS[self.check]

    def sort_key(self) -> tuple:
        return (
            self.file,
            -1 if self.offset is None else self.offset,
            self.check,
            self.source or "",
            self.message,
        )

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "check": self.check,
            "severity": self.severity,
            "source": self.source,
            "offset": self.offset,
            "message": self.message,
            "evidence": self.evidence,
            "ignored": self.ignored,
            "ignore_reason": self.ignore_reason,
        }


def rank(severity: str) -> int:
    return _RANK[severity]


def worst(severities: Iterable[str]) -> str:
    result = "clean"
    for sev in severities:
        if _RANK[sev] > _RANK[result]:
            result = sev
    return result


def verdict_of(findings: Iterable[Finding]) -> str:
    return worst(f.severity for f in findings if not f.ignored)


def hex_evidence(count: int, head: bytes) -> str:
    """Evidence for unexpected bytes: count, first 16 bytes in hex and a format hint."""
    text = f"{count} bytes, starting {head[:16].hex(' ')}"
    if head.startswith(b"MZ"):
        text += " MZ (Windows executable)"
    elif head.startswith(b"PK"):
        text += " PK (zip)"
    return text
