"""Filesystem helpers for notes-mcp: locate, validate, read and search Markdown notes.

Everything here is read-only and never touches anything outside ``NOTES_DIR``.
Failures the caller can act on raise :class:`NotesError` with a readable message.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath, PureWindowsPath

ENV_VAR = "NOTES_DIR"
NOTE_SUFFIXES = frozenset({".md", ".markdown"})
MAX_NOTE_BYTES = 1024 * 1024  # 1 MB
MAX_LINE_CHARS = 200
MAX_MATCHES_PER_NOTE = 3
_LINE_BREAK = re.compile(r"\r\n|\r|\n")


class NotesError(ValueError):
    """An anticipated, user-facing failure (bad path, missing config, ...)."""


@dataclass(frozen=True)
class NoteFile:
    """A note on disk: its ``/``-separated path relative to the root and its real location."""

    path: str
    file: Path


@dataclass
class LineMatch:
    line: int
    text: str


@dataclass
class SearchHit:
    path: str
    title: str
    score: int
    matches: list[LineMatch] = field(default_factory=list)


def notes_root() -> Path:
    """Return the resolved ``NOTES_DIR`` folder, or raise :class:`NotesError`."""
    raw = os.environ.get(ENV_VAR, "").strip()
    if not raw:
        raise NotesError(f"{ENV_VAR} is not set; point it at your notes folder in the MCP client config.")
    root = Path(raw).expanduser()
    if not root.is_dir():
        raise NotesError(f"{ENV_VAR} folder does not exist or is not a directory: {raw}")
    return root.resolve()


def is_note_name(name: str) -> bool:
    """True if ``name`` has a Markdown suffix (case-insensitive)."""
    return PurePosixPath(name).suffix.lower() in NOTE_SUFFIXES


def _relative_parts(rel: str, what: str) -> list[str]:
    """Split a user-supplied relative path into safe components, rejecting absolute paths."""
    if "\x00" in rel:
        raise NotesError(f"Invalid {what}: contains a NUL byte.")
    if rel.startswith(("/", "\\")) or PureWindowsPath(rel).drive or PureWindowsPath(rel).is_absolute():
        raise NotesError(f"Invalid {what} {rel!r}: absolute paths are not allowed; use a path relative to {ENV_VAR}.")
    parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
    if ".." in parts:
        raise NotesError(f"Invalid {what} {rel!r}: '..' is not allowed; paths must stay inside {ENV_VAR}.")
    return parts


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root)
    except (ValueError, OSError):
        return False
    return True


def _real_key(folder: Path) -> str:
    """Identity of a folder after resolving symlinks and NTFS junctions, for loop detection."""
    try:
        return os.path.normcase(os.path.realpath(folder))
    except (OSError, ValueError):
        return os.path.normcase(os.path.abspath(folder))


# Only ASCII whitespace is trimmed from user paths; str.strip() would also eat U+2028, NBSP, ...
_ASCII_WS = " \t\n\r\x0b\x0c"


def resolve_note(root: Path, rel: str) -> NoteFile:
    """Turn a note path (relative to ``root``) into a validated, existing Markdown file."""
    if not rel or not rel.strip(_ASCII_WS):
        raise NotesError("Note path must not be empty.")
    parts = _relative_parts(rel.strip(_ASCII_WS), "note path")
    if not parts:
        raise NotesError(f"Invalid note path {rel!r}.")
    if not is_note_name(parts[-1]):
        raise NotesError(f"Not a Markdown note: {rel!r} (only .md and .markdown files can be read).")
    hidden = NotesError(f"Hidden files and folders are not exposed: {rel!r}.")
    if any(p.startswith(".") for p in parts):
        raise hidden
    # Canonicalise before touching the file: Windows would otherwise open hidden entries through
    # aliases that do not start with "." (8.3 short names such as SECRET~1.MD, trailing dots, ADS).
    canonical = _canonical_parts(root, parts, NotesError(f"Note not found: {rel!r}."))
    if any(p.startswith(".") for p in canonical):
        raise hidden
    if not is_note_name(canonical[-1]):
        raise NotesError(f"Not a Markdown note: {rel!r} (only .md and .markdown files can be read).")
    candidate = root.joinpath(*canonical)
    if not _inside(root, candidate):
        raise NotesError(f"Refused {rel!r}: it resolves outside {ENV_VAR}.")
    if not candidate.is_file():
        raise NotesError(f"Note not found: {rel!r}.")
    return NoteFile(path="/".join(canonical), file=candidate)


def _canonical_parts(root: Path, parts: list[str], missing: NotesError) -> list[str]:
    """Spell each path component exactly as the directory listing does, or raise ``missing``.

    A part must match a listed name exactly or, failing that, exactly one name case-insensitively.
    ``os.listdir`` returns only long names, so Windows aliases (8.3 short names, trailing dots or
    spaces, ``name:stream``) are rejected instead of letting them reach hidden files.
    Uses directory listings rather than ``resolve()`` so symlinks inside root keep their own name,
    which is how :func:`iter_notes` reports them.
    """
    out: list[str] = []
    here = root
    for part in parts:
        try:
            names = os.listdir(here)
        except OSError:
            raise missing from None
        if part not in names:
            folded = part.casefold()
            matches = [n for n in names if n.casefold() == folded]
            if len(matches) != 1:
                raise missing
            part = matches[0]
        out.append(part)
        here = here / part
    return out


def resolve_folder(root: Path, subfolder: str) -> Path:
    """Validate a subfolder of ``root`` (``""`` means the root itself)."""
    parts = _relative_parts(subfolder.strip(), "subfolder")
    hidden = NotesError(f"Hidden folders are not exposed: {subfolder!r}.")
    if any(p.startswith(".") for p in parts):
        raise hidden
    canonical = _canonical_parts(root, parts, NotesError(f"Subfolder not found: {subfolder!r}."))
    if any(p.startswith(".") for p in canonical):
        raise hidden
    folder = root.joinpath(*canonical)
    if not _inside(root, folder):
        raise NotesError(f"Refused subfolder {subfolder!r}: it resolves outside {ENV_VAR}.")
    if not folder.is_dir():
        raise NotesError(f"Subfolder not found: {subfolder!r}.")
    return folder


def iter_notes(root: Path, subfolder: str = "") -> Iterator[NoteFile]:
    """Yield every visible note under ``root`` (optionally only under ``subfolder``), sorted by path.

    Hidden files/folders are skipped, and so is anything (e.g. a symlink) that resolves outside root.
    Child folders that are aliases (directory symlinks or NTFS junctions, i.e. whose real path is not
    the parent's real path plus their own name) are never entered, so an alias cannot hide or rename
    the real folder it points to, and loops are impossible. ``seen`` is a backstop so each real
    folder is entered at most once.
    """
    start = resolve_folder(root, subfolder)
    found: list[NoteFile] = []
    seen: set[str] = {_real_key(start)}
    for dirpath, dirnames, filenames in os.walk(start):
        keep: list[str] = []
        parent_key = _real_key(Path(dirpath))
        for d in dirnames:
            if d.startswith("."):
                continue
            full = Path(dirpath, d)
            key = _real_key(full)
            is_alias = key != os.path.join(parent_key, os.path.normcase(d))
            if is_alias or key in seen or not _inside(root, full):
                continue
            seen.add(key)
            keep.append(d)
        dirnames[:] = keep
        here = Path(dirpath)
        for name in filenames:
            if name.startswith(".") or not is_note_name(name):
                continue
            file = here / name
            if not file.is_file() or not _inside(root, file):
                continue
            rel = file.relative_to(root).as_posix()
            found.append(NoteFile(path=rel, file=file))
    found.sort(key=lambda n: n.path)
    yield from found


def note_title(text: str, path: str) -> str:
    """First ``# `` heading in ``text``, else the file name without its suffix."""
    for line in split_lines(text):
        title = _heading(line)
        if title:
            return title
    return PurePosixPath(path).stem


def split_lines(text: str) -> list[str]:
    """Split on CRLF, CR and LF only, the way editors number lines (not on form feeds, U+2028, ...)."""
    lines = _LINE_BREAK.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _heading(line: str) -> str:
    line = line.lstrip("﻿")
    return line[2:].strip() if line.startswith("# ") else ""


def _os_error(note: NoteFile, exc: OSError) -> NotesError:
    reason = exc.strerror or exc.__class__.__name__
    return NotesError(f"Cannot read note {note.path!r}: {reason}.")


def note_stat(note: NoteFile) -> os.stat_result:
    """``stat()`` a note, turning ``OSError`` (deleted, locked, no permission) into :class:`NotesError`."""
    try:
        return note.file.stat()
    except OSError as exc:
        raise _os_error(note, exc) from exc


def read_text(note: NoteFile, limit: int | None = MAX_NOTE_BYTES) -> str:
    """Read a note as UTF-8 (bad bytes replaced, BOM dropped), refusing files larger than ``limit``."""
    size = note_stat(note).st_size
    if limit is not None and size > limit:
        raise NotesError(f"Note {note.path!r} is {size} bytes; the limit is {limit} bytes (1 MB).")
    try:
        with note.file.open("rb") as fh:
            # Read at most limit + 1 bytes: the file may have grown since the stat above.
            data = fh.read() if limit is None else fh.read(limit + 1)
    except OSError as exc:
        raise _os_error(note, exc) from exc
    if limit is not None and len(data) > limit:
        raise NotesError(f"Note {note.path!r} is over {limit} bytes; the limit is {limit} bytes (1 MB).")
    return data.decode("utf-8-sig", errors="replace")


def read_title(note: NoteFile) -> str:
    """Title of a note, reading only up to its first ``# `` heading (same result as :func:`note_title`)."""
    try:
        with note.file.open(encoding="utf-8-sig", errors="replace", newline=None) as fh:
            for line in fh:  # universal newlines: same CRLF / CR / LF rule as split_lines
                title = _heading(line.removesuffix("\n"))
                if title:
                    return title
    except OSError as exc:
        raise _os_error(note, exc) from exc
    return PurePosixPath(note.path).stem


def modified_iso(file: Path | float) -> str:
    """Modification time (a path, or an ``st_mtime`` value) as ISO 8601 in UTC."""
    mtime = file if isinstance(file, (int, float)) else file.stat().st_mtime
    return mtime_iso(mtime)


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def mtime_iso(mtime: float) -> str:
    """``st_mtime`` as ISO 8601 in UTC, for *any* value: never raises.

    ``datetime.fromtimestamp`` fails on Windows for pre-1970 times (``OSError: Errno 22``) and on every OS for
    times past year 9999, so one note with a zeroed or garbage timestamp would break the whole listing.
    Epoch + timedelta works for negative values everywhere; out-of-range values clamp to the min/max
    datetime, and a non-number (NaN) falls back to the epoch.
    """
    try:
        return (_EPOCH + timedelta(seconds=mtime)).isoformat()
    except OverflowError:
        if mtime > 0:
            return datetime.max.replace(tzinfo=UTC).isoformat()
        return datetime.min.replace(tzinfo=UTC).isoformat()
    except (ValueError, TypeError, OSError):
        return _EPOCH.isoformat()


def search(
    root: Path,
    query: str,
    max_results: int = 20,
    case_sensitive: bool = False,
) -> tuple[list[SearchHit], int]:
    """Plain-substring AND search over all notes.

    Returns ``(hits, total_matches)``: hits sorted by score desc then path, cut to ``max_results``;
    ``total_matches`` counts matching notes before the cut. Notes over the size limit are skipped.
    """
    terms = query.split()
    if not terms:
        raise NotesError("Query must not be empty.")
    if isinstance(max_results, bool) or not isinstance(max_results, int) or not 1 <= max_results <= 100:
        raise NotesError(f"max_results must be between 1 and 100, got {max_results}.")
    if not case_sensitive:
        terms = [t.casefold() for t in terms]

    hits: list[SearchHit] = []
    for note in iter_notes(root):
        try:
            text = read_text(note)
        except (NotesError, OSError):
            continue
        haystack = text if case_sensitive else text.casefold()
        counts = [haystack.count(t) for t in terms]
        if not all(counts):
            continue
        hit = SearchHit(path=note.path, title=note_title(text, note.path), score=sum(counts))
        for number, line in enumerate(split_lines(text), start=1):
            cmp = line if case_sensitive else line.casefold()
            if any(t in cmp for t in terms):
                hit.matches.append(LineMatch(line=number, text=line.strip()[:MAX_LINE_CHARS]))
                if len(hit.matches) >= MAX_MATCHES_PER_NOTE:
                    break
        hits.append(hit)

    hits.sort(key=lambda h: (-h.score, h.path))
    return hits[:max_results], len(hits)
