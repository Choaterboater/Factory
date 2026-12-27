"""Read-only queries behind `ask`, `timeline` and `files`."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import Any

SNIPPET_MAX = 300
TITLE_MAX = 60
BASH_NOTE = "Edits made through Bash are not tracked."


class QueryError(Exception):
    """A client error with an exit code (1 = not found/ambiguous, 2 = bad query)."""

    def __init__(self, message: str, exit_code: int) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def quote_query(query: str) -> str:
    """Wrap each whitespace-separated token as an FTS5 phrase (quotes doubled), so tokens are ANDed."""
    tokens = query.split()
    if not tokens:
        raise QueryError("empty query", 2)
    return " ".join('"' + t.replace('"', '""') + '"' for t in tokens)


def cut_snippet(snippet: str, limit: int = SNIPPET_MAX) -> str:
    """Cut to at most `limit` characters, keeping the first `[match]` in view."""
    if len(snippet) <= limit:
        return snippet
    start = max(0, snippet.find("[") - limit // 3)
    piece = snippet[start:]
    if start > 0:
        piece = "…" + piece[1:]
    if len(piece) > limit:
        piece = piece[: limit - 1] + "…"
    return piece


def resume_command(cwd: str | None, session_id: str | None) -> str:
    return f'cd "{cwd or ""}" && claude --resume {session_id or ""}'


def ask(
    conn: sqlite3.Connection,
    query: str,
    *,
    role: str = "user",
    include_subagents: bool = False,
    entrypoint: str | None = None,
    project: str | None = None,
    since: str | None = None,
    exclude_sessions: Sequence[str] = (),
    limit: int = 20,
    raw: bool = False,
) -> list[dict[str, Any]]:
    match = query if raw else quote_query(query)
    where = ["messages_fts MATCH ?"]
    params: list[Any] = [match]
    if role != "all":
        where.append("m.role = ?")
        params.append(role)
    if not include_subagents:
        where.append("m.is_sidechain = 0")
    if entrypoint:
        where.append("m.entrypoint = ?")
        params.append(entrypoint)
    if project:
        where.append("instr(lower(coalesce(m.cwd, '')), lower(?)) > 0")
        params.append(project)
    if since:
        where.append("m.timestamp >= ?")
        params.append(since)
    if exclude_sessions:
        where.append(f"coalesce(m.session_id, '') NOT IN ({', '.join('?' * len(exclude_sessions))})")
        params.extend(exclude_sessions)
    sql = (
        "SELECT m.session_id, m.role, m.timestamp, m.cwd, m.git_branch, m.entrypoint,"
        " m.is_sidechain, coalesce(f.status = 'missing', 0),"
        " snippet(messages_fts, 0, '[', ']', '…', 24)"
        " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid"
        " LEFT JOIN files f ON f.path = m.file"
        f" WHERE {' AND '.join(where)}"
        " ORDER BY bm25(messages_fts), m.timestamp DESC LIMIT ?"
    )
    params.append(limit)
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError as exc:
        raise QueryError(f"invalid FTS5 query: {exc}", 2) from exc
    return [
        {
            "session_id": sid,
            "role": r,
            "timestamp": ts,
            "cwd": cwd,
            "git_branch": branch,
            "entrypoint": ep,
            "is_sidechain": bool(side),
            "source_missing": bool(missing),
            "snippet": cut_snippet(snip.replace("\r", " ").replace("\n", " ")),
            "resume": resume_command(cwd, sid),
        }
        for sid, r, ts, cwd, branch, ep, side, missing, snip in rows
    ]


def short_title(text: str) -> str:
    collapsed = " ".join(text.split())
    if len(collapsed) > TITLE_MAX:
        return collapsed[: TITLE_MAX - 1] + "…"
    return collapsed


def _titles(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for sid, kind, title in conn.execute(
        "SELECT session_id, kind, title FROM titles WHERE session_id IS NOT NULL ORDER BY id"
    ):
        out.setdefault(sid, {})[kind] = title  # later rows win
    return out


def timeline(conn: sqlite3.Connection, project: str | None = None) -> list[dict[str, Any]]:
    sessions: dict[str, dict[str, Any]] = {}
    first_prompt: dict[str, str] = {}
    rows = conn.execute(
        "SELECT session_id, role, timestamp, cwd, git_branch, is_sidechain, text FROM messages"
        " WHERE session_id IS NOT NULL ORDER BY timestamp IS NULL, timestamp, id"
    )
    for sid, role, ts, cwd, branch, side, text in rows:
        s = sessions.setdefault(
            sid,
            {"session_id": sid, "cwd": None, "start": None, "end": None, "title": None,
             "git_branch": None, "prompts": 0, "subagent_messages": 0},
        )
        if side:
            s["subagent_messages"] += 1
            continue
        if ts is not None:
            s["start"] = ts if s["start"] is None else min(s["start"], ts)
            s["end"] = ts if s["end"] is None else max(s["end"], ts)
        s["cwd"], s["git_branch"] = cwd, branch  # rows are in time order: last one is latest
        if role == "user":
            s["prompts"] += 1
            first_prompt.setdefault(sid, text)
    titles = _titles(conn)
    result = []
    for sid, s in sessions.items():
        if project and project.lower() not in (s["cwd"] or "").lower():
            continue
        t = titles.get(sid, {})
        s["title"] = (
            t.get("custom-title")
            or t.get("ai-title")
            or (short_title(first_prompt[sid]) if sid in first_prompt else None)
        )
        result.append(s)
    result.sort(key=lambda s: (s["start"] is None, s["start"] or "", s["session_id"]))
    return result


def resolve_session(conn: sqlite3.Connection, prefix: str) -> str:
    """Full id or unique prefix -> full id. Raises QueryError(exit 1) if none or ambiguous."""
    if not prefix:
        raise QueryError("session id must not be empty", 2)
    ids = sorted(
        row[0]
        for row in conn.execute(
            "SELECT session_id FROM messages WHERE substr(session_id, 1, ?) = ?"
            " UNION SELECT session_id FROM edits WHERE substr(session_id, 1, ?) = ?"
            " UNION SELECT session_id FROM bash_calls WHERE substr(session_id, 1, ?) = ?",
            (len(prefix), prefix) * 3,
        )
    )
    if prefix in ids:
        return prefix
    if not ids:
        raise QueryError(f"no session matches {prefix!r}", 1)
    if len(ids) > 1:
        raise QueryError(f"{prefix!r} matches {len(ids)} sessions:\n" + "\n".join(ids), 1)
    return ids[0]


def files(conn: sqlite3.Connection, session: str) -> dict[str, Any]:
    sid = resolve_session(conn, session)
    by_path: dict[str, dict[str, Any]] = {}
    for path, tool, ts in conn.execute(
        "SELECT path, tool, timestamp FROM edits WHERE session_id = ?"
        " ORDER BY timestamp IS NULL, timestamp, id",
        (sid,),
    ):
        entry = by_path.setdefault(path, {"path": path, "tools": set(), "count": 0, "first_seen": ts})
        entry["tools"].add(tool)
        entry["count"] += 1
    file_list = [{**e, "tools": sorted(e["tools"])} for e in by_path.values()]
    bash = conn.execute(
        "SELECT coalesce(SUM(count), 0) FROM bash_calls WHERE session_id = ?", (sid,)
    ).fetchone()[0]
    return {"session_id": sid, "files": file_list, "bash_calls": bash, "note": BASH_NOTE}
