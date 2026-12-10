"""How agents grow smarter.

After every run: the agent's `## Reflection` bullets are deduplicated and appended to its MEMORY.md
(Lessons); when Lessons grows past MAX_LESSONS the oldest are folded into a bounded `## Summary`, so
memory never grows without limit. Every lesson also lands in the lessons table; once the same lesson
(by content words) has come out of SUCCESSFUL runs PROMOTE_AT times it is promoted to a shared skill
under $FACTORY_HOME/skills/<name>/SKILL.md, which every agent loads. Each run's outcome feeds a
per-agent scorecard (success rate, gate pass rate, fix rounds, duration, cost) and route() sends new work
to the best-scoring specialist."""
import json
import re

from . import agents as agents_mod, db, state

MAX_LESSONS = 40      # bullets kept verbatim under ## Lessons
KEEP_LESSONS = 25     # after compaction
MAX_SUMMARY = 30      # bullets in ## Summary
PROMOTE_AT = 3        # successful repeats before a lesson becomes a shared skill
SIMILAR = 0.6         # Jaccard over content words that counts as "the same lesson"
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)")
DATED = re.compile(r"^-\s*\d{4}-\d{2}-\d{2}:\s*")


def parse_reflection(text: str, limit=3) -> list[str]:
    """Bullets under the last `## Reflection` (or `Reflection:`) heading of an agent's reply."""
    if not text:
        return []
    m = list(re.finditer(r"^\s*(?:#+\s*reflection\b.*|\*\*reflection\*\*:?|reflection:)\s*$", text, re.I | re.M))
    if not m:
        return []
    out = []
    for line in text[m[-1].end():].splitlines():
        if re.match(r"^\s*#", line):
            break
        b = BULLET.match(line)
        if b:
            lesson = " ".join(b.group(1).replace("**", "").split())[:300]
            if len(lesson) > 8:
                out.append(lesson)
    return out[:limit]


def words(text: str) -> set:
    return agents_mod._words(DATED.sub("", text))


def similar(a: str | set, b: str | set) -> float:
    a, b = (words(x) if isinstance(x, str) else x for x in (a, b))
    return len(a & b) / len(a | b) if a and b else 0.0


def _sections(text: str) -> tuple[list[str], dict[str, list[str]], list[str]]:
    head, secs, order, cur = [], {}, [], None
    for line in text.splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            secs.setdefault(cur, []); order.append(cur)
        elif cur is None:
            head.append(line)
        else:
            secs[cur].append(line)
    return head, secs, order


def _write_sections(path, head, secs, order):
    out = [*head]
    for name in dict.fromkeys(order):
        while out and not out[-1].strip():
            out.pop()
        out += ["", f"## {name}", *[l for l in secs[name] if l.strip()]]
    path.write_text("\n".join(out).strip() + "\n", encoding="utf-8")


def remember(agent, lessons, compact_with=None) -> list[str]:
    """Append new (non-duplicate) lessons to MEMORY.md and compact. Returns the lessons actually added."""
    existing = [l for l in agent.memory.splitlines() if l.lstrip().startswith("-")]
    added = []
    for lesson in lessons:
        if any(similar(lesson, e) >= 0.8 for e in existing + added):
            continue
        agents_mod.append_memory(agent, lesson)
        added.append(lesson)
    compact(agent, summarize=compact_with)
    return added


def compact(agent, max_lessons=MAX_LESSONS, keep=KEEP_LESSONS, max_summary=MAX_SUMMARY, summarize=None) -> bool:
    """Fold the oldest Lessons into ## Summary once there are more than max_lessons.

    `summarize(list[str]) -> list[str]` may compress them with an LLM; the default keeps one short bullet
    per distinct lesson (merging near-duplicates) and drops the oldest summary bullets past max_summary."""
    path = agent.path / "MEMORY.md"
    if not path.exists():
        return False
    head, secs, order = _sections(path.read_text(encoding="utf-8"))
    lessons = [l for l in secs.get("Lessons", []) if l.lstrip().startswith("-")]
    if len(lessons) <= max_lessons:
        return False
    old, secs["Lessons"] = lessons[:len(lessons) - keep], lessons[len(lessons) - keep:]
    texts = [DATED.sub("", l).lstrip("- ").strip() for l in old]
    if summarize:
        try:
            texts = [t for t in summarize(texts) if t.strip()] or texts
        except Exception:  # an LLM hiccup must not lose memory
            pass
    summary = [l for l in secs.get("Summary", []) if l.lstrip().startswith("-")]
    for t in texts:
        t = t if len(t) <= 160 else t[:157] + "..."
        if not any(similar(t, s) >= 0.6 for s in summary):
            summary.append(f"- {t}")
    secs["Summary"] = summary[-max_summary:]
    if "Summary" not in order:
        # Summary sits right before Lessons so the newest lessons stay at the end
        order.insert(order.index("Lessons") if "Lessons" in order else len(order), "Summary")
    _write_sections(path, head, secs, order)
    agent.memory = path.read_text(encoding="utf-8")
    return True


# --- lessons ledger and skill promotion -------------------------------------------------------

def record_lessons(conn, agent_slug, lessons, ok=True) -> list[str]:
    """Store lessons; promote any that reached PROMOTE_AT successful repeats. Returns promoted skill names."""
    promoted = []
    for lesson in lessons:
        key = " ".join(sorted(words(lesson)))
        if not key:
            continue
        with conn:
            conn.execute("INSERT INTO lessons (agent, text, key, ok, created_at) VALUES (?,?,?,?,?)",
                         (agent_slug, lesson, key, int(bool(ok)), state.now()))
        if not ok:
            continue
        group = [dict(r) for r in conn.execute("SELECT * FROM lessons WHERE ok = 1 ORDER BY id DESC LIMIT 2000")
                 if similar(set(r["key"].split()), set(key.split())) >= SIMILAR]
        if len(group) >= PROMOTE_AT and not any(g["promoted"] for g in group):
            name = promote(group)
            ids = [g["id"] for g in group]
            with conn:
                conn.execute(f"UPDATE lessons SET promoted = ? WHERE id IN ({','.join('?' * len(ids))})", [name, *ids])
            state.event(conn, f"Lesson promoted to shared skill '{name}': {lesson}", kind="learning", agent=agent_slug)
            promoted.append(name)
    return promoted


def promote(group: list[dict]) -> str:
    """Write a shared SKILL.md from a group of similar successful lessons."""
    counts: dict = {}
    for g in group:
        for w in g["key"].split():
            counts[w] = counts.get(w, 0) + 1
    top = [w for w, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:4]]
    name = agents_mod.slugify("-".join(top)) or "lesson"
    root = agents_mod.shared_skills_dir()
    base, n = name, 2
    while (root / name).exists():
        name, n = f"{base}-{n}", n + 1
    best = max(group, key=lambda g: len(g["text"]))["text"]
    seen, variants = set(), []
    for g in group:
        if g["text"] not in seen:
            seen.add(g["text"]); variants.append(f"- {g['text']} ({g['agent']})")
    body = ("Learned from repeated successful runs; promoted automatically by the learning loop.\n\n"
            f"## Rule\n{best}\n\n## Evidence\n" + "\n".join(variants[:10]) + "\n")
    (root / name).mkdir(parents=True, exist_ok=True)
    (root / name / "SKILL.md").write_text(agents_mod.skill_md(name, best[:200], body, top), encoding="utf-8")
    return name


# --- outcomes and scorecards ------------------------------------------------------------------

def record_outcome(conn, agent_slug, ok, *, task_id=None, run=None, role=None, gates_ok=None, fix_rounds=0,
                   duration_secs=None, cost_usd=None) -> int:
    run = run or {}
    with conn:
        cur = conn.execute(
            "INSERT INTO outcomes (agent, task_id, run_id, role, ok, gates_ok, fix_rounds, duration_secs, cost_usd, "
            "created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (agent_slug, task_id, run.get("id"), role, int(bool(ok)), None if gates_ok is None else int(bool(gates_ok)),
             int(fix_rounds), float(duration_secs if duration_secs is not None else run.get("duration_secs") or 0),
             float(cost_usd if cost_usd is not None else run.get("cost_usd") or 0), state.now()))
    return cur.lastrowid


def scorecard(conn, agent_slug, window=200) -> dict:
    rows = [dict(r) for r in conn.execute("SELECT * FROM outcomes WHERE agent = ? ORDER BY id DESC LIMIT ?",
                                          (agent_slug, window))]
    n = len(rows)
    ok = sum(r["ok"] for r in rows)
    gates = [r["gates_ok"] for r in rows if r["gates_ok"] is not None]
    lessons = conn.execute("SELECT COUNT(*), COUNT(DISTINCT promoted) FROM lessons WHERE agent = ?", (agent_slug,)).fetchone()
    return {
        "agent": agent_slug, "runs": n, "ok": ok,
        "success_rate": round(ok / n, 3) if n else None,
        "gate_pass_rate": round(sum(gates) / len(gates), 3) if gates else None,
        "avg_fix_rounds": round(sum(r["fix_rounds"] for r in rows) / n, 2) if n else 0,
        "avg_duration": round(sum(r["duration_secs"] for r in rows) / n, 1) if n else 0,
        "cost_usd": round(sum(r["cost_usd"] for r in rows), 4),
        "lessons": lessons[0], "skills_promoted": lessons[1],
        "score": score_value(n, ok, gates),
    }


def score_value(n, ok, gates) -> float:
    """Laplace-smoothed success rate, nudged by the gate pass rate: 0.5 for an agent with no history."""
    s = (ok + 1) / (n + 2)
    if gates:
        s = 0.7 * s + 0.3 * ((sum(gates) + 1) / (len(gates) + 2))
    return round(s, 3)


def scorecards(conn, roster=None) -> dict:
    slugs = [a.slug for a in (roster if roster is not None else agents_mod.list_agents())]
    slugs += [r[0] for r in conn.execute("SELECT DISTINCT agent FROM outcomes") if r[0] not in slugs]
    return {s: scorecard(conn, s) for s in slugs}


def route(conn, task: str, role: str | None = None, root=None, roster=None, customer: str | None = None):
    """Best agent for a task: specialty/skill match plus a bonus for its track record. Paused and
    over-budget agents are passed over when someone else can do the job. A customer's dedicated
    agents get its work first (agents_mod.scope_to_customer)."""
    pool = roster if roster is not None else agents_mod.list_agents(root)
    if role:
        pool = [a for a in pool if role.lower() in (r.lower() for r in a.roles)]
    if not pool:
        raise KeyError(f"no agent has role {role!r}")
    pool = agents_mod.scope_to_customer(pool, customer)
    avail = [a for a in pool if not _unavailable(conn, a.slug)] or pool
    tw = agents_mod._words(task)

    def fit(a):
        match = len(tw & agents_mod._words(" ".join(a.specialties) + " " + a.role)) * 2 + sum(s.score(task) for s in a.skills)
        return match + 4 * scorecard(conn, a.slug, window=50)["score"]
    return max(avail, key=fit)


def _unavailable(conn, slug) -> bool:
    row = db.get_agent(conn, slug)
    return bool(row and (row.get("status") == "paused" or db.over_budget(conn, slug)))


# --- the post-run hook ------------------------------------------------------------------------

def learn(conn, agent, output: str, ok: bool, *, task_id=None, run=None, role=None, gates_ok=None, fix_rounds=0,
          compact_with=None) -> dict:
    """Everything that happens after a run: reflection -> memory, lessons -> skills, outcome -> scorecard."""
    lessons = parse_reflection(output)
    if not lessons and not ok and run and run.get("error"):
        lessons = [f"Avoid: {' '.join(str(run['error']).split())[:200]}"]
    added = remember(agent, lessons, compact_with) if lessons else []
    promoted = record_lessons(conn, agent.slug, lessons, ok)
    record_outcome(conn, agent.slug, ok, task_id=task_id, run=run, role=role, gates_ok=gates_ok, fix_rounds=fix_rounds)
    if added:
        state.event(conn, f"{agent.name} learned: " + " | ".join(added), kind="learning", agent=agent.slug, task_id=task_id)
    return {"lessons": lessons, "added": added, "promoted": promoted}


def lessons_for(conn, agent_slug=None, limit=50) -> list[dict]:
    if agent_slug:
        rows = conn.execute("SELECT * FROM lessons WHERE agent = ? ORDER BY id DESC LIMIT ?", (agent_slug, limit))
    else:
        rows = conn.execute("SELECT * FROM lessons ORDER BY id DESC LIMIT ?", (limit,))
    return [dict(r) for r in rows]


def to_json(obj) -> str:
    return json.dumps(obj, indent=2, default=str)
