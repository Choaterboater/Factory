"""`factory daemon`: the always-on worker (Paperclip-style heartbeats + DOT-Deck-style cron per agent).

Every tick (default 15 s):
  1. heartbeat every agent; agents of a paused factory show Paused, rate-limited ones Waiting
  2. Atlas takes in new CRM requests: each becomes a goal on the task queue (request -> planned)
  3. cron: each agent's `schedule` (agent.toml, 5-field cron in local time) fires once per matching minute.
     Built-in jobs: scout = trending scan + research -> ideas; atlas = turn ideas into goals when idle
     (config auto_ideas = true); ledger = sync the CRM with GitHub. Anyone else gets a check-in task
     (config cron_prompt) so they keep working and learning on their own.
  4. dispatch: ready tasks (queued, deps done, retry time passed) go to a worker pool unless paused.
     Goals run the whole pipeline (pipeline.run_job); plain tasks run their agent once and learn from it.
     Rate limits requeue the task for when the limit resets; budget stops block the task.
"""
import argparse
import datetime as dt
import json
import logging
import re
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import (agents as agents_mod, collab, config, crm, cron, db, github, learning, licence, pipeline, research,
               runner, scanner, state, taskq, usage)

TICK = 15
GITHUB_CHECK_SECS = 600
BUILTIN = {"scout", "atlas", "ledger"}


class Daemon:
    def __init__(self, workers=None, tick=TICK, engine=None, engine_factory=None, job_opts=None, inline=False):
        self.tick_secs, self.engine, self.engine_factory = tick, engine, engine_factory
        self.job_opts = job_opts or {}
        self.inline = inline  # tests: run tasks in the calling thread
        self.conn = state.open_db()
        self.workers = int(workers or state.get(self.conn, "workers", 2) or 2)
        self.pool = None if inline else ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="factory-worker")
        self.active: dict[int, object] = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()

    # --- one tick -------------------------------------------------------------------------------
    def tick(self, now=None) -> dict:
        now = now or dt.datetime.now()
        conn = self.conn
        roster = agents_mod.sync_db(conn)
        state.put(conn, "daemon:heartbeat", state.now())
        paused = state.paused(conn)
        limited = usage.limited_engines(conn)
        running = set(self._running_agents())
        for a in roster:
            db.heartbeat(conn, a.slug)
            row = db.get_agent(conn, a.slug) or {}
            busy = a.slug in running
            if paused and not busy and row.get("status") != "paused":
                db.set_agent_status(conn, a.slug, "paused", "factory paused")
            elif not paused and row.get("status") == "paused" and row.get("detail") == "factory paused":
                db.set_agent_status(conn, a.slug, "idle")
            elif not paused and not busy and a.engine in limited and row.get("status") in ("idle", "waiting"):
                db.set_agent_status(conn, a.slug, "waiting", f"{a.engine} rate-limited")
            elif not busy and row.get("status") in ("working", "thinking"):
                db.set_agent_status(conn, a.slug, "idle")  # a crashed worker left it busy
        out = {"intake": [], "cron": [], "dispatched": []}
        if paused:
            return out
        out["intake"] = intake(conn)
        out["cron"] = self.run_cron(roster, now)
        out["dispatched"] = self.dispatch()
        return out

    def _running_agents(self):
        with self.lock:
            ids = list(self.active)
        return [(db.get_task(self.conn, i) or {}).get("agent") for i in ids]

    # --- cron -----------------------------------------------------------------------------------
    def run_cron(self, roster, now) -> list:
        fired = []
        for a in roster:
            expr = (a.schedule or "").strip()
            if not expr or not cron.valid(expr):
                continue
            key = f"cron:{a.slug}"
            last = state.parse_ts(state.get(self.conn, key))
            if last is not None:
                last = last.astimezone().replace(tzinfo=None) if last.tzinfo else last
            if not cron.due(expr, last, now):
                continue
            state.put(self.conn, key, now.astimezone().isoformat(timespec="seconds"))
            try:
                what = self.scheduled(a)
            except Exception as ex:
                what = f"error: {ex}"
                state.event(self.conn, f"{a.name}'s scheduled job failed: {ex}", kind="cron", agent=a.slug, level="error")
            fired.append((a.slug, what))
        return fired

    def scheduled(self, a) -> str:
        conn = self.conn
        cfg = a.config or {}
        job = cfg.get("cron_job") or a.slug
        if job == "scout":
            return scout_job(conn, a, self.job_opts.get("scan"), self.job_opts.get("research_get"))
        if job == "atlas":
            return atlas_job(conn, a)
        if job == "ledger":
            return ledger_job(conn, a, self.job_opts.get("crm_runner"))
        if cfg.get("cron_prompt"):
            prompt = cfg["cron_prompt"]
        elif a.customers:
            prompt = (
                f"Scheduled account check-in for {a.name}, who looks after: {', '.join(a.customers)}. Their CRM "
                "records are in your context below. For each customer: review open requests, recent activity, "
                "unbilled time and unpaid invoices; spot anything stuck, overdue or worth chasing. Record what the "
                "user should know as lines 'NOTE: <customer-slug>: <text>' (they go into that customer's CRM "
                "activity), and new work worth doing as lines starting with IDEA:. Do not build anything yourself. "
                "End with your ## Reflection.")
        else:
            prompt = (
                f"Scheduled check-in for {a.name}. Look over your area ({', '.join(a.specialties) or a.role}): "
                "review your MEMORY.md, tidy and improve what you own in the factory repo, and note anything the "
                "team should pick up next as lines starting with IDEA:. End with your ## Reflection.")
        if any(t["agent"] == a.slug and t["status"] in ("queued", "running") and taskq.meta(t).get("kind") == "cron"
               for t in db.list_tasks(conn, limit=200)):
            return "skipped: previous check-in still pending"
        tid = taskq.add(conn, f"{a.name}: scheduled check-in", prompt, agent=a.slug, priority=-1, source="cron", kind="cron")
        state.event(conn, f"{a.name}'s schedule fired: check-in task #{tid}", kind="cron", agent=a.slug, task_id=tid)
        return f"task #{tid}"

    # --- dispatch -------------------------------------------------------------------------------
    def dispatch(self) -> list:
        with self.lock:
            free = self.workers - len(self.active)
        if free <= 0:
            return []
        out = []
        busy = set(self._running_agents())
        for t in taskq.ready(self.conn, limit=50):
            if len(out) >= free:
                break
            kind = taskq.meta(t).get("kind")
            if kind != "goal" and t.get("agent") in busy:
                continue  # one task per agent at a time (goals fan out to many agents)
            if not taskq.claim(self.conn, t["id"]):
                continue
            busy.add(t.get("agent"))
            out.append(t["id"])
            if self.inline:
                self.execute(t["id"])
            else:
                with self.lock:
                    self.active[t["id"]] = self.pool.submit(self._worker, t["id"])
        return out

    def _worker(self, task_id):
        try:
            self.execute(task_id)
        finally:
            with self.lock:
                self.active.pop(task_id, None)

    def execute(self, task_id):
        conn = state.open_db() if not self.inline else self.conn
        t = db.get_task(conn, task_id)
        m = taskq.meta(t)
        try:
            if m.get("kind") == "goal":
                pipeline.run_job(conn, task_id, engine=self.engine, engine_factory=self.engine_factory,
                                 **{k: v for k, v in self.job_opts.items() if k in (
                                     "exec", "gate_runner", "research_get", "roster", "repo", "cfg")})
            else:
                run_task(conn, t, engine=self.engine, engine_factory=self.engine_factory)
        except runner.RateLimited as ex:
            until = ex.until or (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=15))
            until = until.isoformat(timespec="seconds") if isinstance(until, dt.datetime) else str(until)
            taskq.requeue(conn, task_id, retry_at=until, reason=str(ex))
            if t.get("agent"):
                db.set_agent_status(conn, t["agent"], "waiting", f"rate limit until {until}")
            state.event(conn, f"Task #{task_id} waits for the rate limit ({until})", kind="usage",
                        agent=t.get("agent"), task_id=task_id, level="warning")
        except runner.BudgetExceeded as ex:
            db.update_task(conn, task_id, status="blocked")
            state.event(conn, f"Task #{task_id} blocked: {ex}", kind="budget", agent=t.get("agent"), task_id=task_id,
                        level="warning")
        except Exception as ex:
            db.update_task(conn, task_id, status="failed")
            state.event(conn, f"Task #{task_id} failed: {type(ex).__name__}: {ex}\n{traceback.format_exc()[-1500:]}",
                        kind="error", agent=t.get("agent"), task_id=task_id, level="error")
        finally:
            if conn is not self.conn:
                conn.close()

    # --- forever --------------------------------------------------------------------------------
    def sleep(self):
        """Wait out the tick, but wake early when the dashboard/CLI asks (a chat message, a delegation)."""
        seen = state.get(self.conn, "daemon:wake")
        waited = 0.0
        while waited < self.tick_secs and not self.stop.is_set():
            self.stop.wait(1.0)
            waited += 1.0
            if state.get(self.conn, "daemon:wake") != seen:
                return

    def check_github(self) -> dict:
        """Can Herald open pull requests? Kept in kv github:auth for the dashboard's banner. When the login
        comes back, builds that were waiting for it are shipped."""
        conn = self.conn
        self.github_checked = time.monotonic()
        was = state.get(conn, "github:auth") or {}
        now = {**github.auth_status(self.job_opts.get("exec") or github.run), "checked": state.now()}
        state.put(conn, "github:auth", now)
        if not now["ok"] and was.get("ok", True):
            state.event(conn, f"GitHub is signed out, so builds cannot open pull requests: {now['detail']}",
                        kind="ship", level="warning")
        if now["ok"] and not was.get("ok", True):
            state.event(conn, "GitHub is signed in again", kind="ship")
            for b in state.list_builds(conn, limit=20, status="unshipped"):
                try:
                    pipeline.reship(conn, b["id"], cfg=self.job_opts.get("cfg"),
                                    exec=self.job_opts.get("exec") or github.run)
                except Exception as ex:
                    state.event(conn, f"Could not ship build #{b['id']}: {ex}", kind="ship", level="warning")
        return now

    def run_forever(self, once=False):
        state.setup_logging("daemon")
        log = logging.getLogger("factory.daemon")
        state.event(self.conn, f"Daemon started ({self.workers} workers, tick {self.tick_secs}s)", kind="daemon")
        log.info("daemon started")
        try:
            collab.recover(self.conn)
        except Exception as ex:
            state.event(self.conn, f"restart recovery failed: {ex}", kind="daemon", level="error")
        try:
            while not self.stop.is_set():
                try:
                    if time.monotonic() - getattr(self, "github_checked", -GITHUB_CHECK_SECS) >= GITHUB_CHECK_SECS:
                        self.check_github()
                    self.tick()
                except Exception as ex:
                    state.event(self.conn, f"tick failed: {ex}\n{traceback.format_exc()[-1500:]}", kind="daemon",
                                level="error")
                if once:
                    break
                self.sleep()
        except KeyboardInterrupt:
            pass
        finally:
            if self.pool:
                self.pool.shutdown(wait=once)
            state.event(self.conn, "Daemon stopped", kind="daemon")


# --- the work, outside the class so the dashboard/CLI can call it too ----------------------------

def intake(conn) -> list:
    """Atlas turns every new CRM request into a goal on the queue (request -> planned)."""
    out = []
    for r in crm.list_requests(conn, status="new"):
        cust = r["customer_slug"]
        project = r.get("project_slug")
        kind = None
        if project:
            try:
                kind = crm.get_project(conn, project, cust)["kind"]
            except crm.CRMError:
                pass
        gid = taskq.add_goal(conn, r["title"], body=r.get("body") or "", customer=cust, project=project,
                             template=kind if kind and kind != "other" else None, request=r["id"], source="crm")
        crm.link_task(conn, r["id"], gid, author="atlas")
        state.event(conn, f"Atlas planned request {r.get('uid') or r['id']} for {cust}: goal #{gid}", kind="intake",
                    agent="atlas", task_id=gid)
        out.append(gid)
    return out


def run_task(conn, t, engine=None, engine_factory=None):
    """A plain task: its agent (or the best-scoring one) runs it once, learns, and files any IDEA:/SKILL: lines."""
    roster = agents_mod.list_agents()
    customer = taskq.meta(t).get("customer")
    text = f"{t['title']} {t['body']}"
    try:
        agent = agents_mod.find_agent(t["agent"]) if t.get("agent") else learning.route(conn, text, roster=roster,
                                                                                          customer=customer)
    except KeyError:
        agent = learning.route(conn, text, roster=roster, customer=customer)
    db.update_task(conn, t["id"], agent=agent.slug)
    custs = [customer.lower()] if customer else agent.customers
    cwd = t.get("cwd") or None
    if not cwd and not t.get("project") and len(custs) == 1:
        cwd = str(config.projects_dir() / custs[0])  # a customer's agent works in that customer's folder
        db.update_task(conn, t["id"], cwd=cwd)
    run, res = runner.run_agent(conn, agent, t["body"] or t["title"], task_id=t["id"], cwd=cwd,
                                engine=engine, engine_factory=engine_factory, roster=roster, project=t.get("project"),
                                context=customer_context(conn, custs))
    learning.learn(conn, agent, res.output, res.ok, task_id=t["id"], run=run)
    harvest(conn, res.output, agent.slug, customers=custs)
    return run, res


def customer_context(conn, slugs) -> str:
    """CRM brief for an agent's own customers: open requests, projects, recent activity, money."""
    out = []
    for slug in slugs or ():
        try:
            c = crm.customer_summary(conn, slug)
        except crm.NotFound:
            out.append(f"## Customer {slug}\n(not in the CRM yet: add it with `factory crm customer add`)")
            continue
        lines = [f"## Customer {c['name']} ({c['slug']}), status {c['status']}"]
        if c.get("company"):
            lines.append(f"Company: {c['company']}")
        if c.get("notes"):
            lines.append(f"Notes: {' '.join(c['notes'].split())[:400]}")
        lines.append(f"Unbilled time: {c['unbilled_minutes']} min; outstanding invoices: "
                     f"{crm.format_money(c['outstanding_cents'])}")
        lines += ["Projects:"] + ([f"- {p['slug']} ({p['kind']}, {p['status']})" for p in c["projects"]] or ["- none"])
        lines += ["Open requests:"] + ([f"- {r['uid']} [{r['status']}] {r['title']}" for r in c["open_requests"]]
                                       or ["- none"])
        lines += ["Recent activity (newest first):"] + ([
            f"- {a['created_at'][:10]} {a['kind']} by {a['author']}: {' '.join((a['body'] or '').split())[:200]}"
            for a in c["activity"][:10]] or ["- none"])
        out.append("\n".join(lines))
    return ("# Your customers\n\n" + "\n\n".join(out)) if out else ""


IDEA_RE = re.compile(r"^\s*[-*]?\s*IDEA:\s*(.+)$", re.M)
PROJECT_REF = r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*"
IDEA_TAG_RE = re.compile(rf"^\[({PROJECT_REF})\]\s*(\S.*)$", re.I)
SKILL_RE = re.compile(r"^\s*[-*]?\s*SKILL:\s*([^:\n]{3,60}):\s*(.+)$", re.M)
NOTE_RE = re.compile(r"^\s*[-*]?\s*NOTE:\s*(?:([A-Za-z0-9][A-Za-z0-9-]*):\s+)?(.+)$", re.M)


def harvest(conn, output, agent_slug, customers=()) -> dict:
    """IDEA: lines become ideas; 'SKILL: name: what it does' lines become shared skills; for agents
    dedicated to customers, 'NOTE: <customer>: text' lines go into that customer's CRM activity.
    Licence gate: a line naming a registry repo whose licence verdict is block is dropped (with an event);
    a skill from an ideas-only or review repo is created with a "technique only" licence line."""
    reg = None
    if IDEA_RE.search(output or "") or SKILL_RE.search(output or ""):
        try:
            reg = scanner.load()
        except (OSError, ValueError) as ex:
            reg = {}
            state.event(conn, f"Licence gate could not read the registry: {ex}", kind="licence", agent=agent_slug,
                        level="warning")

    def blocked(kind, line):
        repo = licence.blocked_repo(line, reg or {})
        if repo:
            why = (reg[repo].get("licence_check") or {}).get("reason") or "licence verdict block"
            state.event(conn, f"Licence gate: {agent_slug}'s {kind} line names {repo} ({why}), so it was not filed",
                        kind="licence", agent=agent_slug, level="warning")
        return repo

    ideas = []
    for line in IDEA_RE.findall(output or ""):
        if blocked("IDEA", line):
            continue
        tag = IDEA_TAG_RE.match(line.strip())  # "IDEA: [customer/project] ..." is work on that project
        iid = (state.add_idea(conn, tag.group(2), source=agent_slug, project=tag.group(1).lower()) if tag
               else state.add_idea(conn, line.strip(), source=agent_slug))
        if iid:
            ideas.append(iid)
    notes = []
    for raw, text in NOTE_RE.findall(output or "") if customers else ():
        slug = raw.lower()
        if slug not in customers:
            text, slug = (f"{raw}: {text}" if raw else text), (customers[0] if len(customers) == 1 else "")
        if not slug:
            continue
        try:
            crm.add_note(conn, slug, text.strip(), author=agent_slug)
            notes.append((slug, text.strip()))
        except crm.CRMError as ex:
            state.event(conn, f"{agent_slug}'s note for {slug} was dropped: {ex}", kind="crm", agent=agent_slug,
                        level="warning")
    skills = []
    for name, desc in SKILL_RE.findall(output or ""):
        if blocked("SKILL", f"{name}: {desc}"):
            continue
        d = agents_mod.shared_skills_dir() / agents_mod.slugify(name)
        if not d.exists():
            body = desc.strip()
            for repo in licence.repo_refs(f"{name}: {desc}", reg or {}):
                lc = licence.entry_check(reg[repo])
                if lc["verdict"] in ("ideas-only", "review"):
                    body += (f"\n\nLicence: {reg[repo].get('license') or 'none'} ({lc['verdict']}): "
                             "technique only, never copy code.")
                    break
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text(agents_mod.skill_md(agents_mod.slugify(name), desc.strip(), body,
                                                            [agent_slug]), encoding="utf-8")
            skills.append(name.strip())
    if notes:
        state.event(conn, f"{agent_slug} filed {len(notes)} CRM note(s) for {', '.join(sorted({s for s, _ in notes}))}",
                    kind="crm", agent=agent_slug)
    return {"ideas": ideas, "skills": skills, "notes": notes}


def scout_job(conn, a, scan=None, research_get=None) -> str:
    """Scout: scan trending repos, file the fastest risers as ideas, research the top idea, then queue a
    Scout task to read it all and propose IDEA:/SKILL: lines. Licence gate: new ideas for repos whose licence
    verdict is block are dismissed, blocked repos are never filed, and every filed idea carries its verdict."""
    got = 0
    try:
        (scan or (lambda: scanner.cmd_scan(argparse.Namespace(period="daily", limit=30, language=None, topics=None))))()
        reg = scanner.load()
        for i in state.list_ideas(conn, status="new"):  # stale ideas for repos we must not learn from
            m = _meta(i)
            e = reg.get(m.get("repo") or "")
            if _held(i) or e is None:
                continue
            lc = licence.entry_check(e)
            if lc["verdict"] == "block":
                lic = {k: lc.get(k) for k in ("verdict", "category", "reason")}
                state.update_idea(conn, i["id"], status="dismissed", meta={**m, "licence": lic})
                state.event(conn, f"Licence gate dismissed idea #{i['id']} ({m['repo']}): {lc.get('reason')}",
                            kind="licence", agent="scout", level="warning")
        have = {_meta(i).get("repo") for i in state.list_ideas(conn)}
        considered = 0
        for name, e in sorted(reg.items(), key=lambda kv: -(kv[1].get("stars_per_day") or 0)):
            if considered >= 5:
                break
            lc = licence.entry_check(e)
            if lc["verdict"] == "block":
                state.event(conn, f"Licence gate skipped trending repo {name}: {lc.get('reason')}", kind="licence",
                            agent="scout", level="warning")
                continue
            if name in have:  # already an idea, whatever its status
                continue
            considered += 1
            text = f"Learn from trending repo {name}: {e.get('description') or ''}".strip()
            if lc["verdict"] in ("ideas-only", "review"):
                text += f" (licence {e.get('license') or 'none'}: {lc['verdict']}, don't copy code)"
            if state.add_idea(conn, text, source="trending", repo=name, url=e.get("url"),
                              licence={k: lc.get(k) for k in ("verdict", "category", "reason")}):
                got += 1
    except Exception as ex:
        state.event(conn, f"Scout's scan failed: {ex}", kind="cron", agent="scout", level="warning")
    # newest "new" idea that is not on hold and has not been researched yet (research runs once per idea)
    new = [i for i in state.list_ideas(conn, status="new") if not _held(i) and not _meta(i).get("research")
           and (_meta(i).get("licence") or {}).get("verdict") != "block"][:1]
    if new:
        try:
            out = config.home() / "research" / f"idea-{new[0]['id']}"
            research.collect(research.topic(new[0]["text"]), out, days=30,
                             **({"get": research_get} if research_get else {}))
            state.update_idea(conn, new[0]["id"], meta={**_meta(new[0]), "research": str(out)})
        except Exception as ex:
            state.event(conn, f"Scout's research failed: {ex}", kind="cron", agent="scout", level="warning")
    tid = taskq.add(conn, "Scout: review trending repos and research", (
        "Read the factory's trending registry (factory scan list) and any research/ folders under FACTORY_HOME. "
        "Propose up to 5 concrete things worth building as lines starting with IDEA:. The user is the customer for "
        "internal builds, so an idea needs no outside buyer: small tools, apps and ESP32-S3 firmware projects the "
        "user would use themselves all count. Each idea must be buildable and testable on this PC in one job. "
        "For more work on a project that already exists under projects/, write 'IDEA: [customer/project] ...'. "
        "Also propose any reusable technique worth teaching the team as lines 'SKILL: <name>: <what it does>'. "
        "End with your ## Reflection."), agent=a.slug, priority=-1, source="cron", kind="cron")
    state.event(conn, f"Scout filed {got} trending idea(s) and queued task #{tid}", kind="cron", agent=a.slug, task_id=tid)
    return f"{got} ideas, task #{tid}"


def atlas_job(conn, a) -> str:
    """Atlas: when the queue is empty and auto_ideas is on, the best new idea becomes a goal."""
    if not (a.config or {}).get("auto_ideas") and not state.get(conn, "auto_ideas"):
        return "auto_ideas off"
    if any(t["status"] in ("queued", "running") for t in db.list_tasks(conn, limit=100)):
        return "queue busy"
    # raw "trending" leads are for Scout to read, not to build as they stand
    ideas = [i for i in state.list_ideas(conn, status="new")
             if not _held(i) and (i["source"] != "trending" or idea_rank(i) is not None)]
    if not ideas:
        return "no ideas"
    # Atlas's best-ranked idea first, then the oldest unranked one
    i = min(ideas, key=lambda i: (idea_rank(i) is None, idea_rank(i) or 0, i["id"]))
    gid = idea_to_goal(conn, i)
    return f"idea {i['id']} -> goal #{gid}"


def _meta(row) -> dict:
    m = row.get("meta")
    return json.loads(m) if isinstance(m, str) else dict(m or {})


def _held(row) -> bool:
    """Atlas put this idea on hold (meta.atlas.hold): automation that picks up "new" ideas skips it."""
    a = _meta(row).get("atlas")
    return isinstance(a, dict) and bool(a.get("hold"))


def idea_rank(row):
    """Atlas's ranking of this idea (meta.atlas.rank, 1 is best), or None."""
    a = _meta(row).get("atlas")
    r = a.get("rank") if isinstance(a, dict) else None
    return r if isinstance(r, (int, float)) and not isinstance(r, bool) else None


def set_hold(conn, idea, hold: bool, why="") -> None:
    """Put an idea on hold (automation skips it) or release it."""
    meta = _meta(idea)
    atlas = dict(meta["atlas"]) if isinstance(meta.get("atlas"), dict) else {}
    atlas["hold"] = bool(hold)
    if why:
        atlas["why"] = why
    state.update_idea(conn, idea["id"], meta={**meta, "atlas": atlas})


def idea_target(idea) -> tuple:
    """(customer, project) an idea is for: its meta "project" (the "[customer/project]" tag or the dashboard's
    Project choice). Default: a new internal project. Naming a project in the text is not enough, because ideas
    often mention a project they only reuse."""
    want = str(_meta(idea).get("project") or "").strip().lower()
    if re.fullmatch(PROJECT_REF, want):
        return tuple(want.split("/"))
    return "internal", None


def idea_to_goal(conn, idea) -> int:
    meta = _meta(idea)
    customer, project = idea_target(idea)
    gid = taskq.add_goal(conn, idea["text"][:200], body=idea["text"], customer=customer, project=project,
                         template=meta.get("template"), source="idea")
    taskq.set_meta(conn, gid, idea=idea["id"], **({"repo": meta["repo"]} if meta.get("repo") else {}))
    state.update_idea(conn, idea["id"], status="queued", task_id=gid)
    state.event(conn, f"Atlas turned idea #{idea['id']} into goal #{gid}", kind="intake", agent="atlas", task_id=gid)
    return gid


def ledger_job(conn, a, crm_runner=None) -> str:
    """Ledger: sync customers/requests with GitHub (needs gh auth)."""
    try:
        res = crm.sync_github(conn, **({"runner": crm_runner} if crm_runner else {}))
        state.event(conn, f"Ledger synced the CRM with GitHub: {res if isinstance(res, str) else 'ok'}"[:500],
                    kind="cron", agent=a.slug)
        return "synced"
    except Exception as ex:
        state.event(conn, f"Ledger's GitHub sync skipped: {ex}", kind="cron", agent=a.slug, level="warning")
        return f"skipped: {ex}"


def main(argv=None):
    p = argparse.ArgumentParser(prog="factory daemon", description="Run the factory's agents forever.")
    p.add_argument("--once", action="store_true", help="run one tick and wait for its work, then exit")
    p.add_argument("--workers", type=int, help="parallel tasks (default: kv 'workers' or 2)")
    p.add_argument("--tick", type=float, default=TICK, help="seconds between ticks")
    a = p.parse_args(argv)
    Daemon(workers=a.workers, tick=a.tick).run_forever(once=a.once)
    return 0
