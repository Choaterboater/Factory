"""Text, JSON and SARIF renderings of a scan result."""

from __future__ import annotations

import json
from pathlib import PurePosixPath

from . import __version__
from .core import NOTE, ScanResult
from .findings import CHECKS, Finding

SARIF_LEVEL = {"malicious": "error", "error": "error", "suspicious": "warning",
               "incomplete": "note"}


def to_json(result: ScanResult) -> dict:
    return {
        "tool": "model-safety-check",
        "version": __version__,
        "verdict": result.verdict,
        "files": [r.to_dict() for r in sorted(result.files, key=lambda r: r.path)],
        "findings": [f.to_dict() for f in result.findings],
        "lock": result.lock,
        "note": NOTE,
    }


def _finding_lines(f: Finding) -> list[str]:
    where = []
    if f.source:
        where.append(f"source {f.source}")
    if f.offset is not None:
        where.append(f"offset {f.offset}")
    suffix = f" ({', '.join(where)})" if where else ""
    tag = "ignored" if f.ignored else f.severity
    lines = [f"    [{tag}] {f.check}{suffix}: {f.message}"]
    if f.evidence:
        lines.append(f"        evidence: {f.evidence}")
    if f.ignored:
        lines.append(f"        ignore reason: {f.ignore_reason}")
    return lines


def to_text(result: ScanResult) -> str:
    findings = result.findings
    by_file: dict[str, list[Finding]] = {}
    for f in findings:
        by_file.setdefault(f.file, []).append(f)
    lines = []
    seen = set()
    for r in sorted(result.files, key=lambda r: r.path):
        seen.add(r.path)
        lines.append(f"{r.verdict.upper():<11} {r.path}")
        for f in by_file.get(r.path, []):
            lines.extend(_finding_lines(f))
    for path in sorted(set(by_file) - seen):
        lines.append(f"{'LOCK':<11} {path}")
        for f in by_file[path]:
            lines.extend(_finding_lines(f))
    ignored = sum(1 for f in findings if f.ignored)
    lines.append(
        f"overall: {result.verdict} ({len(result.files)} files, {len(findings)} findings, "
        f"{ignored} ignored)"
    )
    lines.append(NOTE)
    return "\n".join(lines)


def _uri(base: str, rel: str, is_file: bool) -> str:
    base = base.replace("\\", "/")
    if is_file:
        return base
    return str(PurePosixPath(base) / rel)


def to_sarif(result: ScanResult, scanned: str, is_file: bool) -> dict:
    findings = result.findings
    used = sorted({f.check for f in findings})
    rules = [
        {
            "id": check,
            "name": check,
            "shortDescription": {"text": check},
            "defaultConfiguration": {"level": SARIF_LEVEL[CHECKS[check]]},
            "properties": {"severity": CHECKS[check]},
        }
        for check in used
    ]
    results = []
    for f in findings:
        text = f.message if not f.source else f"{f.message} [source: {f.source}]"
        item: dict = {
            "ruleId": f.check,
            "ruleIndex": used.index(f.check),
            "level": SARIF_LEVEL[f.severity],
            "message": {"text": text},
            "locations": [{"physicalLocation": {
                "artifactLocation": {"uri": _uri(scanned, f.file, is_file)}}}],
            "properties": {"severity": f.severity, "source": f.source, "offset": f.offset,
                           "evidence": f.evidence},
        }
        if f.offset is not None and f.source is None:
            item["locations"][0]["physicalLocation"]["region"] = {"byteOffset": f.offset}
        if f.ignored:
            item["suppressions"] = [{"kind": "external", "justification": f.ignore_reason}]
        results.append(item)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "model-safety-check", "version": __version__,
                                "rules": rules}},
            "results": results,
        }],
    }


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2)
