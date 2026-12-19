"""Discovery, classification, scanning, lock files and ignore matching.

Files are only ever read as raw bytes: nothing is unpickled, imported or rendered.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .findings import IGNORABLE, Finding, verdict_of, worst
from .gguf import check_gguf
from .safetensors import check_safetensors
from .templates import TEMPLATE_SIDECARS, SidecarError, extract_sidecar, scan_template

LOCK_NAME = "model-lock.json"
CHUNK = 1 << 20
NOTE = "Template checks are pattern-based. Pin reviewed files with `lock` and gate with `scan --lock`."
PICKLE_SUFFIXES = (".bin", ".pt", ".pth", ".ckpt", ".pkl", ".pickle", ".joblib")


class UsageError(Exception):
    """Bad input from the user: maps to exit code 2."""


# --- discovery and classification ------------------------------------------------


def classify(path: Path) -> str:
    with path.open("rb") as f:
        head = f.read(4)
    name = path.name.lower()
    if head == b"GGUF":
        return "gguf"
    if (len(head) >= 2 and head[0] == 0x80 and 2 <= head[1] <= 5) or head == b"PK\x03\x04":
        return "pickle"
    if name.endswith(".safetensors"):
        return "safetensors"
    if name.endswith(".gguf"):
        return "gguf"
    if name.endswith(PICKLE_SUFFIXES):
        return "pickle"
    if path.name in TEMPLATE_SIDECARS:
        return "template"
    return "other"


@dataclass
class Entry:
    rel: str
    path: Path
    symlink: bool = False


def discover(root: Path, skip: Path | None = None) -> list[Entry]:
    """Walk root in sorted order: skip dot-paths and `skip`; never follow symlinks."""
    skip_resolved = skip.resolve() if skip is not None else None
    out: list[Entry] = []

    def walk(directory: Path, prefix: str) -> None:
        for child in sorted(directory.iterdir(), key=lambda p: p.name):
            if child.name.startswith("."):
                continue
            rel = f"{prefix}{child.name}"
            if child.is_symlink():
                out.append(Entry(rel, child, symlink=True))
            elif child.is_dir():
                walk(child, rel + "/")
            elif child.is_file():
                if skip_resolved is not None and child.resolve() == skip_resolved:
                    continue
                out.append(Entry(rel, child))

    walk(root, "")
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- per-file scanning -----------------------------------------------------------


@dataclass
class FileResult:
    path: str
    format: str
    findings: list[Finding] = field(default_factory=list)
    templates: dict[str, str] = field(default_factory=dict)
    sha256: str | None = None

    @property
    def verdict(self) -> str:
        return verdict_of(self.findings)

    def to_dict(self) -> dict:
        return {"path": self.path, "format": self.format, "verdict": self.verdict,
                "sha256": self.sha256}


def extract_templates(path: Path, fmt: str) -> tuple[dict[str, str], list[Finding]]:
    """Templates in a file plus findings from parsing it (malformed sidecars, GGUF layout)."""
    if fmt == "gguf":
        size = path.stat().st_size
        with path.open("rb") as f:
            res = check_gguf(f, size)
        return res.templates, res.findings
    if fmt == "template":
        try:
            return extract_sidecar(path.name, path.read_bytes()), []
        except SidecarError as exc:
            return {}, [Finding(check="sidecar.malformed", message=str(exc), offset=0)]
    return {}, []


def scan_file(path: Path, rel: str) -> FileResult:
    try:
        fmt = classify(path)
        result = FileResult(rel, fmt)
        if fmt == "pickle":
            result.findings.append(Finding(
                check="pickle.refused", offset=0,
                message=("pickle/zip/torch format can run code when loaded; "
                         "convert to safetensors")))
        elif fmt == "safetensors":
            size = path.stat().st_size
            with path.open("rb") as f:
                result.findings.extend(check_safetensors(f, size))
        elif fmt in ("gguf", "template"):
            templates, findings = extract_templates(path, fmt)
            result.templates = templates
            result.findings.extend(findings)
            for name, text in templates.items():
                result.findings.extend(scan_template(text, name))
    except OSError as exc:
        result = FileResult(rel, "unreadable")
        result.findings.append(Finding(check="file.unreadable", message=f"cannot read: {exc}"))
    for finding in result.findings:
        finding.file = rel
    return result


# --- lock files --------------------------------------------------------------------


def lock_entry(path: Path, result: FileResult) -> dict:
    return {
        "sha256": result.sha256 or sha256_file(path),
        "size": path.stat().st_size,
        "format": result.format,
        "templates": {k: text_sha256(v) for k, v in sorted(result.templates.items())},
    }


def load_lock(path: Path) -> dict:
    if not path.is_file():
        raise UsageError(f"lock file {path} does not exist")
    try:
        lock = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise UsageError(f"lock file {path} is not valid JSON: {exc}") from None
    if not isinstance(lock, dict) or not isinstance(lock.get("files"), dict):
        raise UsageError(f"lock file {path} has no 'files' object")
    for rel, entry in lock["files"].items():
        if not (isinstance(entry, dict) and isinstance(entry.get("sha256"), str)
                and isinstance(entry.get("size"), int)):
            raise UsageError(f"lock file {path}: entry {rel!r} needs 'sha256' and 'size'")
    ignore = lock.setdefault("ignore", [])
    if not isinstance(ignore, list):
        raise UsageError(f"lock file {path}: 'ignore' must be a list")
    for i, item in enumerate(ignore):
        if not isinstance(item, dict):
            raise UsageError(f"lock file {path}: ignore entry {i} is not an object")
        for key in ("file", "check"):
            if not isinstance(item.get(key), str):
                raise UsageError(f"lock file {path}: ignore entry {i} needs a '{key}'")
        reason = item.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise UsageError(f"lock file {path}: ignore entry {i} needs a non-empty 'reason'")
    return lock


def require_dir(path: Path, command: str) -> None:
    if not path.exists():
        raise UsageError(f"{path} does not exist")
    if not path.is_dir():
        raise UsageError(f"{command} needs a directory, but {path} is a file")


@dataclass
class ScanResult:
    files: list[FileResult]
    lock_findings: list[Finding] = field(default_factory=list)
    lock: dict | None = None

    @property
    def findings(self) -> list[Finding]:
        out = [f for r in self.files for f in r.findings] + self.lock_findings
        return sorted(out, key=Finding.sort_key)

    @property
    def verdict(self) -> str:
        return worst([r.verdict for r in self.files] + [verdict_of(self.lock_findings)])


def _scan_entries(entries: list[Entry]) -> list[FileResult]:
    results = []
    for e in entries:
        if e.symlink:
            r = FileResult(e.rel, "symlink")
            r.findings.append(Finding(check="file.symlink", file=e.rel,
                                      message="symbolic link not followed"))
        else:
            r = scan_file(e.path, e.rel)
        results.append(r)
    return results


def verify_results(results: list[FileResult], entries: list[Entry], lock: dict,
                   lock_path: Path) -> tuple[dict, list[Finding]]:
    """Compare scanned files with the lock; fills sha256 on each result."""
    by_rel = {e.rel: e for e in entries}
    locked = lock["files"]
    current = {r.path: r for r in results if r.format != "symlink"}
    findings: list[Finding] = []
    missing = sorted(set(locked) - set(current))
    extra = sorted(set(current) - set(locked))
    changed = []
    for rel, r in current.items():
        try:
            r.sha256 = sha256_file(by_rel[rel].path)
            size = by_rel[rel].path.stat().st_size
        except OSError:
            continue
        entry = locked.get(rel)
        if entry is not None and (entry["sha256"] != r.sha256 or entry["size"] != size):
            changed.append(rel)
    for rel in missing:
        findings.append(Finding(check="lock.missing", file=rel,
                                message="file is in the lock but not present"))
    for rel in extra:
        findings.append(Finding(check="lock.extra", file=rel,
                                message="file is present but not in the lock"))
    for rel in sorted(changed):
        findings.append(Finding(check="lock.changed", file=rel,
                                message="size or sha256 differs from the lock"))
    summary = {"path": lock_path.as_posix(), "ok": not findings, "missing": missing,
               "extra": extra, "changed": sorted(changed)}
    return summary, findings


def apply_ignores(results: list[FileResult], lock: dict) -> None:
    locked = lock["files"]
    for r in results:
        entry = locked.get(r.path)
        if entry is None or r.sha256 is None or entry["sha256"] != r.sha256:
            continue
        for finding in r.findings:
            if finding.severity not in IGNORABLE:
                continue
            for item in lock["ignore"]:
                if item["file"] != r.path or item["check"] != finding.check:
                    continue
                if "source" in item and item["source"] != finding.source:
                    continue
                finding.ignored = True
                finding.ignore_reason = item["reason"]
                break


def scan(path: Path, lock_path: Path | None = None) -> ScanResult:
    """Scan a file or directory; with a lock, verify it first and apply ignore entries."""
    if not path.exists() and not path.is_symlink():
        raise UsageError(f"{path} does not exist")
    lock = None
    if lock_path is not None:
        require_dir(path, "scan --lock")
        lock = load_lock(lock_path)
    if path.is_dir():
        entries = discover(path, skip=lock_path if lock_path else path / LOCK_NAME)
    else:
        entries = [Entry(path.name, path, symlink=path.is_symlink())]
    if not entries:
        raise UsageError(f"no files to scan in {path}")
    results = _scan_entries(entries)
    out = ScanResult(results)
    if lock is not None and lock_path is not None:
        out.lock, out.lock_findings = verify_results(results, entries, lock, lock_path)
        apply_ignores(results, lock)
    return out


def verify(directory: Path, lock_path: Path) -> dict:
    require_dir(directory, "verify")
    lock = load_lock(lock_path)
    entries = [e for e in discover(directory, skip=lock_path) if not e.symlink]
    results = [FileResult(e.rel, "other") for e in entries]
    summary, _ = verify_results(results, entries, lock, lock_path)
    return summary


def build_lock(directory: Path, output: Path, source: str | None, force: bool) -> tuple[dict, str]:
    """Write a lock file for directory. Returns (lock, scan verdict)."""
    require_dir(directory, "lock")
    ignore: list = []
    if output.exists():
        if not force:
            raise UsageError(f"{output} already exists (use --force to overwrite)")
        try:
            old = json.loads(output.read_text(encoding="utf-8"))
            if isinstance(old, dict) and isinstance(old.get("ignore"), list):
                ignore = old["ignore"]
        except (OSError, UnicodeDecodeError, ValueError):
            ignore = []
    entries = [e for e in discover(directory, skip=output) if not e.symlink]
    if not entries:
        raise UsageError(f"no files to lock in {directory}")
    results = _scan_entries(entries)
    files = {}
    for e, r in zip(entries, results, strict=True):
        try:
            files[e.rel] = lock_entry(e.path, r)
        except OSError as exc:
            raise UsageError(f"cannot read {e.rel}: {exc}") from None
    lock = {
        "schema": 1,
        "tool": f"model-safety-check {__version__}",
        "source": source,
        "files": dict(sorted(files.items())),
        "ignore": ignore,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(lock, f, indent=2)
        f.write("\n")
    return lock, worst(r.verdict for r in results)


def templates_in(path: Path) -> dict[str, str]:
    """All chat templates in one file (for extract-template)."""
    if not path.is_file():
        raise UsageError(f"{path} is not a file")
    fmt = classify(path)
    templates, _ = extract_templates(path, fmt)
    return templates
