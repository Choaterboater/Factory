"""MCP server for notes-mcp (internal): read-only access to Markdown notes in ``NOTES_DIR``.

Run over stdio (what Claude Desktop, Copilot and Codex expect)::

    NOTES_DIR=/path/to/notes notes-mcp
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.server.mcpserver.resources.templates import ResourceSecurity
from pydantic import BaseModel, Field

from notes_mcp import notes

log = logging.getLogger(__name__)

mcp = MCPServer(
    "notes-mcp",
    instructions=(
        "Read-only access to the user's Markdown notes (folder set by NOTES_DIR). "
        "Use search_notes to find the right note, then read_note to read it; list_notes browses."
    ),
)


class NoteInfo(BaseModel):
    path: str = Field(description="Path relative to NOTES_DIR, '/'-separated; pass it to read_note.")
    title: str = Field(description="First '# ' heading, or the file name without suffix.")
    size_bytes: int
    modified: str = Field(description="Last modification time, ISO 8601 UTC.")


class NoteList(BaseModel):
    notes: list[NoteInfo]
    count: int


class Note(BaseModel):
    path: str
    title: str
    content: str
    size_bytes: int
    modified: str


class SearchMatch(BaseModel):
    line: int = Field(description="1-based line number.")
    text: str = Field(description="The matching line, trimmed and cut to 200 characters.")


class SearchResult(BaseModel):
    path: str
    title: str
    score: int = Field(description="Total number of query-term occurrences in the note.")
    matches: list[SearchMatch]


class SearchResults(BaseModel):
    query: str
    results: list[SearchResult]
    total_matches: int = Field(description="Number of matching notes before the max_results cut.")


def _root() -> Path:
    try:
        return notes.notes_root()
    except notes.NotesError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(title="List notes")
def list_notes(subfolder: str = "") -> NoteList:
    """List the Markdown notes in NOTES_DIR, sorted by path.

    Optionally pass `subfolder` (relative to NOTES_DIR, e.g. "projects") to list only that folder.
    Hidden files and folders are skipped. Each note has path, title, size_bytes and modified (UTC).
    """
    root = _root()
    try:
        found = list(notes.iter_notes(root, subfolder))
    except notes.NotesError as exc:
        raise ToolError(str(exc)) from exc
    items: list[NoteInfo] = []
    for note in found:
        # One unreadable or vanished note must not break the whole listing.
        try:
            stat = notes.note_stat(note)
        except notes.NotesError as exc:
            log.warning("Skipping note in listing: %s", exc)
            continue
        try:
            title = notes.read_title(note) if stat.st_size <= notes.MAX_NOTE_BYTES else notes.note_title("", note.path)
        except notes.NotesError as exc:
            log.warning("Using file-name title: %s", exc)
            title = notes.note_title("", note.path)
        items.append(
            NoteInfo(
                path=note.path,
                title=title,
                size_bytes=stat.st_size,
                modified=notes.modified_iso(stat.st_mtime),
            )
        )
    return NoteList(notes=items, count=len(items))


@mcp.tool(title="Read note")
def read_note(path: str) -> Note:
    """Read one Markdown note in full.

    `path` is the note path relative to NOTES_DIR as returned by list_notes or search_notes
    (e.g. "projects/alpha.md"). Notes larger than 1 MB are refused.
    """
    root = _root()
    try:
        note = notes.resolve_note(root, path)
        content = notes.read_text(note)
        stat = notes.note_stat(note)
    except notes.NotesError as exc:
        raise ToolError(str(exc)) from exc
    return Note(
        path=note.path,
        title=notes.note_title(content, note.path),
        content=content,
        size_bytes=stat.st_size,
        modified=notes.modified_iso(stat.st_mtime),
    )


@mcp.tool(title="Search notes")
def search_notes(
    query: str,
    max_results: Annotated[int, Field(ge=1, le=100, strict=True)] = 20,
    case_sensitive: bool = False,
) -> SearchResults:
    """Full-text search across all notes in NOTES_DIR.

    Every whitespace-separated term in `query` must appear in a note (AND), matched as a plain
    substring (no regex). Case-insensitive unless `case_sensitive` is true. Results are sorted by
    score (term occurrences) and include up to 3 matching lines each. `max_results` is 1-100.
    """
    root = _root()
    try:
        hits, total = notes.search(root, query, max_results=max_results, case_sensitive=case_sensitive)
    except notes.NotesError as exc:
        raise ToolError(str(exc)) from exc
    return SearchResults(
        query=query,
        results=[
            SearchResult(
                path=h.path,
                title=h.title,
                score=h.score,
                matches=[SearchMatch(line=m.line, text=m.text) for m in h.matches],
            )
            for h in hits
        ],
        total_matches=total,
    )


@mcp.resource(
    "note://{+path}",
    name="note",
    title="Markdown note",
    description="A Markdown note from NOTES_DIR, addressed by its relative path (e.g. note://projects/alpha.md).",
    mime_type="text/markdown",
    # notes.resolve_note does its own, stricter checks; keep the SDK's as a first line of defence.
    security=ResourceSecurity(),
)
def note_resource(path: str) -> str:
    """Return the text of one note."""
    try:
        root = notes.notes_root()
        return notes.read_text(notes.resolve_note(root, path))
    except notes.NotesError as exc:
        raise ResourceError(str(exc)) from exc


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")  # stderr
    mcp.run()


if __name__ == "__main__":
    main()
