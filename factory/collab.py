"""How agents talk: the operator's chat with each agent, agent-to-agent messages and delegation.

* Chat: you write to an agent from its page (or `factory chat`); that queues a high-priority chat task,
  the daemon wakes at once, and the agent's reply lands back in the thread. Agents can update their own
  AGENT.md / MEMORY.md / agent.toml / skills when you tell them to work differently.
* Directives: any agent reply may contain lines
      @delegate <agent|any>: <task>   -> a task queued for that agent (child of the current task)
      @message <agent>: <text>        -> a note in that agent's inbox, read on its next run
  When a delegated task finishes, its result goes back to the delegator's inbox.
* recover(): runs/tasks left "running" by a daemon restart are closed or re-queued."""
import json
import re

from . import db, state, taskq

YOU = "you"
MAX_DEPTH = 3  # delegation chain limit: a -> b -> c -> d, no further
CHAT_PRIORITY = 100
DIRECTIVE_RE = re.compile(r"^[ \t]*[-*]?[ \t]*@(delegate|message)[ \t]+([A-Za-z0-9][\w .-]{0,39}?)[ \t]*:[ \t]*(.+)$",
                          re.M | re.I)
REFLECTION_RE = re.compile(r"\n#{1,3}\s*Reflection\b.*$", re.S | re.I)


# --- messages ---------------------------------------------------------------------------------

def send(conn, sender, recipient, body, *, kind="message", task_id=None, run_id=None) -> int:
    with conn:
        cur = conn.execute("INSERT INTO messages (sender, recipient, body, kind, task_id, run_id, created_at) "
                           "VALUES (?,?,?,?,?,?,?)", (sender, recipient, str(body)[:20000], kind, task_id, run_id,
                                                      state.now()))
    return cur.lastrowid


def get(conn, mid) -> dict | None:
    r = conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
    return dict(r) if r else None


def thread(conn, slug, limit=80, after=0) -> list[dict]:
    """Everything an agent said or heard (operator chat and teammates), oldest first."""
    rows = conn.execute("SELECT * FROM messages WHERE (sender = ? OR recipient = ?) AND id > ? ORDER BY id DESC "
                        "LIMIT ?", (slug, slug, after, limit)).fetchall()
    return [dict(r) for r in reversed(rows)]


def inbox(conn, slug, kinds=None) -> list[dict]:
    """Unread messages for an agent, oldest first."""
    sql, args = "SELECT * FROM messages WHERE recipient = ? AND read_at IS NULL", [slug]
    if kinds:
        sql += f" AND kind IN ({','.join('?' * len(kinds))})"
        args += list(kinds)
    return [dict(r) for r in conn.execute(sql + " ORDER BY id", args)]


def mark_read(conn, ids):
    ids = [i for i in ids if i]
    if ids:
        with conn:
            conn.execute(f"UPDATE messages SET read_at = ? WHERE id IN ({','.join('?' * len(ids))})",
                         [state.now(), *ids])


def unread_counts(conn) -> dict:
    """Unread replies to the operator, per agent (for the sidebar badges)."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT sender, COUNT(*) FROM messages WHERE recipient = ? AND read_at IS NULL GROUP BY sender", (YOU,))}


def wake(conn):
    """Ask the daemon to tick now instead of waiting out its sleep."""
    state.put(conn, "daemon:wake", state.now())


# --- operator chat ----------------------------------------------------------------------------

def chat(conn, slug, text) -> tuple[int, int]:
    """The operator says something to an agent. Returns (message id, chat task id). Messages sent while
    a chat turn is still queued join that turn instead of queuing another."""
    text = text.strip()
    if not text:
        raise ValueError("say something")
    pending = conn.execute("SELECT id FROM tasks WHERE agent = ? AND status = 'queued' AND json_extract(meta, '$.kind')"
                           " = 'chat' ORDER BY id LIMIT 1", (slug,)).fetchone()
    tid = pending[0] if pending else taskq.add(conn, "Chat: " + " ".join(text.split())[:80], text, agent=slug,
                                                priority=CHAT_PRIORITY, source="chat", kind="chat")
    mid = send(conn, YOU, slug, text, kind="chat", task_id=tid)
    wake(conn)
    return mid, tid


def chat_brief(conn, agent, history=16) -> tuple[str, list[int]]:
    """The task text for a chat turn: how to behave, the conversation so far, the new message(s).
    Returns (text, ids of the operator messages it answers)."""
    new = inbox(conn, agent.slug, kinds=("chat",))
    new = [m for m in new if m["sender"] == YOU]
    new_ids = {m["id"] for m in new}
    past = [m for m in thread(conn, agent.slug, limit=history + len(new))
            if m["kind"] == "chat" and m["id"] not in new_ids and YOU in (m["sender"], m["recipient"])][-history:]
    p = agent.path
    lines = [
        "# Chat with your operator",
        "You are talking live with the person who runs this factory, in your chat window on the dashboard. "
        "Answer them directly and conversationally (markdown is fine), and keep it short unless they ask for detail.",
        "If they ask for work that takes more than a few minutes, start it now or queue it for yourself or a "
        f"teammate with a `@delegate <agent>: <task>` line, and tell them you did.",
        "If they tell you to change how you work (persona, focus, rules, preferences, things to remember), update "
        "your own files right away and say exactly what you changed:",
        f"- Persona, job and rules: {p / 'AGENT.md'}",
        f"- Memory: {p / 'MEMORY.md'} (put things to always remember under `## Pinned`)",
        f"- Settings (engine, model, effort, schedule, specialties, customers): {p / 'agent.toml'}",
        f"- Skills: {p / 'skills'}/<name>/SKILL.md (frontmatter: name, description)",
    ]
    if past:
        lines += ["", "## Conversation so far (oldest first)"]
        lines += [f"**{_who(m['sender'], agent)}:** {_clip(m['body'], 1500)}" for m in past]
    lines += ["", "## New message" + ("s" if len(new) > 1 else "")]
    lines += [m["body"] for m in new] or ["(no new message: say hello and summarize what you are working on)"]
    return "\n".join(lines), [m["id"] for m in new]


def reply_text(output: str) -> str:
    """What the agent said, minus the reflection block the runner asks for on regular tasks."""
    return REFLECTION_RE.sub("", (output or "").strip()).strip() or "(no reply)"


def _who(slug, agent):
    return "You" if slug == YOU else (agent.name if slug == agent.slug else slug)


def _clip(s, n):
    s = (s or "").strip()
    return s if len(s) <= n else s[:n] + " …"


# --- directives and hand-back -----------------------------------------------------------------

def directives(output: str) -> list[tuple[str, str, str]]:
    """[(verb, target, text)] for every @delegate/@message line in an agent's reply."""
    return [(v.lower(), t.strip(), x.strip()) for v, t, x in DIRECTIVE_RE.findall(output or "") if x.strip()]


def _resolve(target, roster):
    t = target.lower()
    if t in ("any", "anyone", "team"):
        return None
    for a in roster:
        if t in (a.slug, a.name.lower()):
            return a
    raise KeyError(target)


def dispatch(conn, agent, output, *, task_id=None, run_id=None, roster=None) -> dict:
    """Act on an agent's @delegate / @message lines. Returns {"delegated": [task ids], "messaged": [ids],
    "skipped": [reasons]}."""
    from . import agents as agents_mod
    out = {"delegated": [], "messaged": [], "skipped": []}
    found = directives(output)
    if not found:
        return out
    roster = roster if roster is not None else agents_mod.list_agents()
    parent = db.get_task(conn, task_id) if task_id else None
    pmeta = taskq.meta(parent) if parent else {}
    depth = int(pmeta.get("depth") or 0)
    for verb, target, text in found:
        try:
            to = _resolve(target, roster)
        except KeyError:
            out["skipped"].append(f"no agent named {target!r}")
            state.event(conn, f"{agent.name} addressed unknown agent {target!r}", kind="collab", agent=agent.slug,
                        task_id=task_id, level="warning")
            continue
        if verb == "message":
            if to is None or to.slug == agent.slug:
                out["skipped"].append(f"cannot message {target!r}")
                continue
            out["messaged"].append(send(conn, agent.slug, to.slug, text, task_id=task_id, run_id=run_id))
            state.event(conn, f"{agent.name} → {to.name}: {text[:160]}", kind="collab", agent=agent.slug,
                        task_id=task_id)
            continue
        if depth + 1 > MAX_DEPTH:
            out["skipped"].append(f"delegation chain deeper than {MAX_DEPTH}")
            state.event(conn, f"{agent.name} tried to delegate past depth {MAX_DEPTH}: {text[:120]}", kind="collab",
                        agent=agent.slug, task_id=task_id, level="warning")
            continue
        extra = {k: pmeta[k] for k in ("customer",) if pmeta.get(k)}
        title = text.split(". ")[0][:120]
        tid = taskq.add(conn, title, f"{text}\n\n(Delegated by {agent.name}"
                        + (f" from task #{task_id}" if task_id else "") + ". Your result is sent back to them.)",
                        agent=to.slug if to else None, priority=int((parent or {}).get("priority") or 0),
                        parent_id=task_id, project=(parent or {}).get("project"), source="agent",
                        from_agent=agent.slug, depth=depth + 1, **extra)
        if parent and parent.get("cwd"):
            db.update_task(conn, tid, cwd=parent["cwd"])
        send(conn, agent.slug, to.slug if to else "any", text, kind="delegate", task_id=tid, run_id=run_id)
        out["delegated"].append(tid)
        state.event(conn, f"{agent.name} delegated #{tid} to {to.name if to else 'the team'}: {title}", kind="collab",
                    agent=agent.slug, task_id=tid)
    if out["delegated"]:
        wake(conn)
    return out


def finished(conn, task_id, agent, result, run_id=None):
    """After a task's last attempt: chat turns reply to the operator; delegated tasks report back."""
    t = db.get_task(conn, task_id) if task_id else None
    if not t:
        return None
    m = taskq.meta(t)
    if m.get("kind") == "chat":
        body = reply_text(result.output) if result.ok else f"⚠️ I couldn't answer: {(result.error or 'failed')[:500]}"
        return send(conn, agent.slug, YOU, body, kind="chat", task_id=task_id, run_id=run_id)
    if m.get("from_agent"):
        status = "done" if result.ok else "failed"
        body = f"Task #{task_id} ({t['title'][:80]}) {status}:\n{_clip(reply_text(result.output or result.error), 2500)}"
        return send(conn, agent.slug, m["from_agent"], body, kind="result", task_id=task_id, run_id=run_id)
    return None


# --- restart recovery -------------------------------------------------------------------------

def recover(conn, max_retries=2) -> dict:
    """A daemon restart kills in-flight engine processes, leaving rows stuck at "running". Close those
    runs and builds; re-queue tasks and goals (up to max_retries times; a goal's line picks up at its
    first unfinished step) and fail step tasks (the goal makes new ones)."""
    now = state.now()
    with conn:
        runs = conn.execute("UPDATE runs SET status = 'failed', finished_at = ?, error = CASE WHEN error = '' THEN "
                            "'interrupted: the daemon restarted' ELSE error END WHERE status = 'running'",
                            (now,)).rowcount
        conn.execute("UPDATE builds SET status = 'error', finished_at = ?, error = 'interrupted: the daemon restarted' "
                     "WHERE status = 'running'", (now,))
    requeued, failed = [], []
    for t in [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE status = 'running' ORDER BY id")]:
        m = taskq.meta(t)
        tries = int(m.get("recovered") or 0)
        if m.get("kind") == "step" or tries >= max_retries:
            db.update_task(conn, t["id"], status="failed", meta={**m, "recovered": tries})
            failed.append(t["id"])
        else:
            db.update_task(conn, t["id"], status="queued", meta={**m, "recovered": tries + 1})
            requeued.append(t["id"])
    if runs or requeued or failed:
        state.event(conn, f"Recovered after restart: {runs} interrupted run(s); re-queued "
                    f"{', '.join(f'#{i}' for i in requeued) or 'none'}; failed {', '.join(f'#{i}' for i in failed) or 'none'}",
                    kind="daemon", level="warning")
    return {"runs": runs, "requeued": requeued, "failed": failed}


def as_json(rows):
    return json.dumps(rows, default=str)
