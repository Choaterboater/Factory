"""Agent roster on disk: agents/<slug>/ holds

    AGENT.md     persona: who the agent is, its job, specialties, working style
    MEMORY.md    persistent memory: "## Pinned" facts first, then dated lessons (newest last)
    agent.toml   engine, model, schedule (cron), budget, specialties, reports_to, icon settings
    skills/<skill>/SKILL.md   skills with frontmatter (name, description, optional tags/always)
    icon.svg     generated avatar (factory.icons)

load_agent()/list_agents() read it; build_prompt() turns agent + task into an engine prompt."""
import datetime as dt
import re
import shutil
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import config, icons
from .roster import ROSTER

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MEMORY_CHARS = 4000
SKILL_CHARS = 6000


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    body: str
    tags: list = field(default_factory=list)
    always: bool = False

    def score(self, text: str) -> int:
        """Relevance to a task: shared words between the task and the skill's name/description/tags."""
        want = _words(text)
        return len(want & _words(f"{self.name} {self.description} {' '.join(self.tags)}"))


@dataclass
class Agent:
    slug: str
    name: str
    role: str
    path: Path
    engine: str = "claude"
    model: str | None = "opus"
    schedule: str = ""
    budget_usd_month: float | None = None
    reports_to: str = ""
    specialties: list = field(default_factory=list)
    roles: list = field(default_factory=list)      # pipeline roles: researcher, planner, builder, tester...
    customers: list = field(default_factory=list)  # CRM customer slugs this agent is dedicated to
    fallback: list | None = None  # engines to try after `engine` fails; None = harnesses.json order
    effort: str = ""  # reasoning effort: low|medium|high|xhigh|max ("" = the engine's default)
    config: dict = field(default_factory=dict)
    persona: str = ""
    memory: str = ""
    skills: list = field(default_factory=list)

    @property
    def icon_path(self) -> Path:
        return self.path / "icon.svg"

    def db_fields(self) -> dict:
        return {"display_name": self.name, "role": self.role, "engine": self.engine, "model": self.model,
                "reports_to": self.reports_to or None, "specialties": self.specialties, "schedule": self.schedule,
                "budget_usd_month": self.budget_usd_month}


def _words(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower().replace("-", " ")) if len(w) > 2} - STOPWORDS


STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "into", "are", "use", "using", "build", "make", "new"}


def _root(root=None) -> Path:
    return Path(root) if root else config.agents_dir()


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Minimal YAML frontmatter: `key: value` lines, [a, b] lists, true/false."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    meta = {}
    for line in text[3:end].strip().splitlines():
        if ":" not in line or line.startswith((" ", "#")):
            continue
        k, v = (s.strip() for s in line.split(":", 1))
        v = v.strip("'\"")
        if v.startswith("[") and v.endswith("]"):
            v = [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
        elif v.lower() in ("true", "false"):
            v = v.lower() == "true"
        meta[k] = v
    return meta, text[end + 4:].lstrip("\n")


def load_skills(path: Path) -> list[Skill]:
    out = []
    for f in sorted(path.glob("*/SKILL.md")):
        meta, body = parse_frontmatter(f.read_text(encoding="utf-8"))
        tags = meta.get("tags") or []
        out.append(Skill(str(meta.get("name") or f.parent.name), str(meta.get("description") or ""), f, body.strip(),
                         tags if isinstance(tags, list) else [tags], bool(meta.get("always"))))
    return out


def load_agent(slug: str, root=None) -> Agent:
    path = _root(root) / slug.lower()
    if not (path / "agent.toml").exists():
        raise KeyError(f"no agent {slug!r} in {_root(root)}")
    cfg = tomllib.loads((path / "agent.toml").read_text(encoding="utf-8"))
    read = lambda n: (path / n).read_text(encoding="utf-8") if (path / n).exists() else ""  # noqa: E731
    return Agent(slug=path.name, name=cfg.get("name") or path.name.title(), role=cfg.get("role", ""), path=path,
                 engine=cfg.get("engine", "claude"), model=cfg.get("model") or None, schedule=cfg.get("schedule", ""),
                 budget_usd_month=cfg.get("budget_usd_month"), reports_to=cfg.get("reports_to", ""),
                 specialties=list(cfg.get("specialties") or []), roles=list(cfg.get("roles") or []),
                 customers=customer_slugs(cfg.get("customers")), fallback=cfg.get("fallback"),
                 effort=str(cfg.get("effort") or ""), config=cfg, persona=read("AGENT.md"),
                 memory=read("MEMORY.md"), skills=_with_shared(load_skills(path / "skills")))


def shared_skills_dir() -> Path:
    """Skills promoted by the learning loop, shared by every agent: $FACTORY_HOME/skills/<name>/SKILL.md."""
    return config.home() / "skills"


def _with_shared(own: list[Skill]) -> list[Skill]:
    names = {s.name for s in own}
    return own + [s for s in load_skills(shared_skills_dir()) if s.name not in names]


def list_agents(root=None) -> list[Agent]:
    r = _root(root)
    return [load_agent(f.parent.name, r) for f in sorted(r.glob("*/agent.toml"))]


def find_agent(name: str, root=None) -> Agent:
    """Look up by slug or display name (case-insensitive)."""
    for a in list_agents(root):
        if name.lower() in (a.slug, a.name.lower()):
            return a
    raise KeyError(f"no agent named {name!r}")


def agent_for_role(role: str, root=None) -> Agent:
    """First agent whose `roles` include a pipeline role (researcher, reverse-engineer, planner,
    builder, tester, reviewer, security, fixer, shipper). Builders: prefer find_best_agent(task)."""
    for a in list_agents(root):
        if role.lower() in (r.lower() for r in a.roles):
            return a
    raise KeyError(f"no agent has role {role!r}")


def customer_slugs(value) -> list:
    """Normalise a customers value (list or comma-separated string) to unique lowercase slugs."""
    items = value.split(",") if isinstance(value, str) else (value or [])
    out = []
    for s in (str(x).strip().lower() for x in items):
        if s and s not in out:
            out.append(s)
    return out


def agents_for_customer(customer: str, root=None) -> list[Agent]:
    """Agents dedicated to a customer (agent.toml `customers`)."""
    c = (customer or "").strip().lower()
    return [a for a in list_agents(root) if c and c in a.customers]


def scope_to_customer(pool: list, customer: str | None) -> list:
    """Routing scope: a customer's own agents get its work first; agents dedicated to other customers stay
    out of everyone else's work. Falls back to the whole pool rather than leave a job unassigned."""
    c = (customer or "").strip().lower()
    mine = [a for a in pool if c and c in a.customers]
    return mine or [a for a in pool if not a.customers] or pool


def find_best_agent(task: str, role: str | None = None, root=None, customer: str | None = None) -> Agent:
    """Pick the agent whose specialties and skills best match the task, optionally limited to a role."""
    pool = [a for a in list_agents(root) if not role or role.lower() in (r.lower() for r in a.roles)]
    if not pool:
        raise KeyError(f"no agent has role {role!r}")
    pool = scope_to_customer(pool, customer)
    words = _words(task)
    def score(a):
        return len(words & _words(" ".join(a.specialties) + " " + a.role)) * 2 + sum(s.score(task) for s in a.skills)
    return max(pool, key=score)


# --- memory -----------------------------------------------------------------------------------

def top_memory(agent: Agent, limit: int = MEMORY_CHARS) -> str:
    """Pinned section in full, then the newest bullet lines from the rest until the budget is spent."""
    pinned, rest, section = [], [], ""
    for line in agent.memory.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if line.startswith("# ") or not line.strip() or line.lstrip().startswith("<!--"):
            continue
        (pinned if section == "pinned" else rest).append(line)
    out, used = list(pinned), sum(len(x) + 1 for x in pinned)
    recent = []
    for line in reversed(rest):
        if used + len(line) + 1 > limit:
            break
        recent.append(line)
        used += len(line) + 1
    return "\n".join(out + recent[::-1])[:limit]


def append_memory(agent: Agent, text: str, section: str = "Lessons") -> None:
    """Add a dated bullet under `## <section>` (created if missing). Used by the learning loop."""
    path = agent.path / "MEMORY.md"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else [f"# {agent.name} memory"]
    entry = f"- {dt.date.today().isoformat()}: {' '.join(text.split())}"
    header = f"## {section}"
    if header not in lines:
        lines += ["", header]
    i = lines.index(header) + 1
    while i < len(lines) and not lines[i].startswith("## "):
        i += 1
    while i > 0 and not lines[i - 1].strip():
        i -= 1
    lines.insert(i, entry)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    agent.memory = path.read_text(encoding="utf-8")


# --- prompt -----------------------------------------------------------------------------------

def relevant_skills(agent: Agent, task: str, k: int = 3) -> list[Skill]:
    scored = sorted(((s.score(task), s) for s in agent.skills), key=lambda x: (not x[1].always, -x[0]))
    return [s for sc, s in scored if s.always or sc > 0][:k]


COLLAB_HOWTO = (
    "# Working with the team\n"
    "To hand work to a teammate, put a line in your reply (at the start of the line):\n"
    "    @delegate <agent>: <what they should do, with everything they need to know>\n"
    "Use `@delegate any: ...` to let the factory pick the best agent. Their result comes back to your inbox.\n"
    "To tell a teammate something without giving them a task:\n"
    "    @message <agent>: <text>\n"
    "These lines are the only way to reach teammates - don't write files for them or try other channels.")


STEP_HOWTO = (
    "# Your place on the line\n"
    "You are one step of a build pipeline. The other steps (research, plan, build, test, review) run on their "
    "own, before or after you, in this same folder. Do your step yourself and write down what the next step "
    "needs. Do not hand work to teammates: `@delegate` lines are ignored here.")


def build_prompt(agent: Agent, task: str, context: str = "", roster: list | None = None,
                 project: str | None = None, inbox: list | None = None, chat: bool = False,
                 step: bool = False) -> str:
    """Persona + top memory + relevant skills + team + task + context, in that order.
    step=True is a pipeline role: no team section, because the pipeline already runs the other roles."""
    parts = [f"You are {agent.name}, the {agent.role} of a software factory of named AI specialists. "
             "You have full access to this machine: run any command, edit any file, install what you need, "
             "use git and gh. Work autonomously to completion; do not ask for permission.",
             "# Persona\n" + agent.persona.strip()]
    mem = top_memory(agent)
    if mem:
        parts.append("# Memory (most relevant first)\n" + mem)
    if agent.skills:
        lines, used, included = [], 0, []
        for s in relevant_skills(agent, f"{task} {context}"):
            if used + len(s.body) <= SKILL_CHARS:
                lines.append(f"## Skill: {s.name}\n{s.description}\n\n{s.body}")
                used += len(s.body)
                included.append(s)
        others = [s for s in agent.skills if s not in included]
        if others:
            lines.append("Other skills (read the file when useful):\n"
                         + "\n".join(f"- {s.name}: {s.description} ({s.path})" for s in others))
        parts.append("# Skills\n" + "\n\n".join(lines))
    if step:
        parts.append(STEP_HOWTO)
    elif roster:
        team = [f"- {a.name} ({a.slug}): {a.role}; {', '.join(a.specialties[:6])}" for a in roster if a.slug != agent.slug]
        parts.append("# Team (hand off work outside your specialties)\n" + "\n".join(team))
        parts.append(COLLAB_HOWTO)
    if inbox:
        names = {a.slug: a.name for a in roster or []}
        parts.append("# Inbox (messages from teammates since your last run)\n" + "\n".join(
            f"- From {names.get(m['sender'], m['sender'])}"
            + (f" (task #{m['task_id']})" if m.get("task_id") else "") + f": {m['body'].strip()}" for m in inbox))
    if project:
        parts.append(f"# Project\nWork in {project} (projects/<customer>/<project>/ in the factory repo).")
    parts.append("# Task\n" + task.strip())
    if context.strip():
        parts.append("# Context\n" + context.strip())
    if not chat:
        parts.append("# When you finish\nEnd your reply with a `## Reflection` section: 1-3 bullets of lessons worth "
                     "remembering next time (what worked, what to avoid). Keep them specific and reusable.")
    return "\n\n".join(parts) + "\n"


# --- create / rename / seed -------------------------------------------------------------------

def dump_toml(cfg: dict) -> str:
    """Small TOML writer for agent.toml: scalars and string lists at top level, one level of tables."""
    def val(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, (int, float)):
            return repr(v)
        if isinstance(v, list):
            return "[" + ", ".join(val(x) for x in v) + "]"
        return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'
    top = [f"{k} = {val(v)}" for k, v in cfg.items() if not isinstance(v, dict) and v is not None]
    tables = [f"\n[{k}]\n" + "\n".join(f"{kk} = {val(vv)}" for kk, vv in v.items() if vv is not None)
              for k, v in cfg.items() if isinstance(v, dict)]
    return "\n".join(top) + "\n" + "".join(t + "\n" for t in tables)


def persona_md(name, role, job, specialties, style="", reports_to="") -> str:
    lines = [f"# {name}", "", f"**Role:** {role}", ""]
    if reports_to:
        lines += [f"**Reports to:** {reports_to}", ""]
    lines += ["## Job", job, "", "## Specialties", *[f"- {s}" for s in specialties], ""]
    if style:
        lines += ["## Working style", style, ""]
    lines += ["## Rules", "- Full access: run commands, install packages, edit files, push branches, open PRs.",
              "- Ship working, tested results under projects/<customer>/<project>/ unless told otherwise.",
              "- Hand work outside your specialties to the teammate who owns it.", ""]
    return "\n".join(lines)


def skill_md(name, description, body, tags=()) -> str:
    fm = [f"name: {name}", f"description: {description}"] + ([f"tags: [{', '.join(tags)}]"] if tags else [])
    return "---\n" + "\n".join(fm) + "\n---\n\n" + body.strip() + "\n"


def new_agent(name, role, specialties=(), job="", style="", engine="claude", model="opus", schedule="",
              budget_usd_month=None, reports_to="atlas", emblem="", slug=None, root=None, skills=(),
              overwrite=False, roles=(), fallback=None, customers=(), effort="") -> Agent:
    slug = slug or slugify(name)
    if not SLUG.match(slug):
        raise ValueError(f"invalid agent slug {slug!r}")
    path = _root(root) / slug
    if (path / "agent.toml").exists() and not overwrite:
        raise FileExistsError(f"agent {slug!r} already exists at {path}")
    (path / "skills").mkdir(parents=True, exist_ok=True)
    cfg = {"name": name, "role": role, "engine": engine, "model": model, "effort": effort or None,
           "schedule": schedule,
           "heartbeat_minutes": 60, "budget_usd_month": budget_usd_month, "reports_to": reports_to,
           "specialties": list(specialties), "roles": list(roles), "customers": customer_slugs(customers),
           "fallback": None if fallback is None else list(fallback),
           "icon": {"emblem": emblem or icons.emblem_for(role, specialties)}}
    (path / "agent.toml").write_text(dump_toml(cfg), encoding="utf-8")
    (path / "AGENT.md").write_text(persona_md(name, role, job or f"{role}.", specialties, style, reports_to), encoding="utf-8")
    if not (path / "MEMORY.md").exists():
        (path / "MEMORY.md").write_text(f"# {name} memory\n\n## Pinned\n\n## Lessons\n", encoding="utf-8")
    for sname, sdesc, sbody in skills:
        sp = path / "skills" / sname
        sp.mkdir(parents=True, exist_ok=True)
        (sp / "SKILL.md").write_text(skill_md(sname, sdesc, sbody, specialties[:4]), encoding="utf-8")
    agent = load_agent(slug, root)
    write_icon(agent)
    return agent


def write_icon(agent: Agent, provider: str | None = None) -> Path:
    icon_cfg = agent.config.get("icon") or {}
    return icons.generate_icon(agent.name, agent.role, agent.path, specialties=agent.specialties,
                               emblem=icon_cfg.get("emblem"), provider=provider or icon_cfg.get("provider"))


def seed(root=None, overwrite=False) -> list[str]:
    """Write the default roster; existing agents are left alone unless overwrite."""
    made = []
    for r in ROSTER:
        if (_root(root) / r["slug"] / "agent.toml").exists() and not overwrite:
            continue
        new_agent(r["name"], r["role"], r["specialties"], r["job"], r.get("style", ""), schedule=r["schedule"],
                  budget_usd_month=r["budget_usd_month"], reports_to=r["reports_to"], emblem=r["emblem"],
                  slug=r["slug"], root=root, skills=r["skills"], overwrite=overwrite,
                  roles=r.get("pipeline_roles", ()))
        made.append(r["slug"])
    return made


EFFORTS = ("low", "medium", "high", "xhigh", "max")
EDITABLE = ("role", "engine", "model", "effort", "schedule", "budget_usd_month", "reports_to", "specialties", "roles",
            "fallback", "heartbeat_minutes", "cron_job", "cron_prompt", "customers")


def update_agent(slug: str, *, persona: str | None = None, memory: str | None = None, root=None, conn=None,
                 **fields) -> Agent:
    """Edit agent.toml fields (EDITABLE), and optionally rewrite AGENT.md / MEMORY.md."""
    agent = find_agent(slug, root)
    bad = set(fields) - set(EDITABLE)
    if bad:
        raise ValueError(f"cannot edit {', '.join(sorted(bad))}")
    if fields.get("schedule"):
        from . import cron
        cron.parse(fields["schedule"])
    if "customers" in fields:
        fields["customers"] = customer_slugs(fields["customers"])
    if "effort" in fields:
        fields["effort"] = (fields["effort"] or "").strip().lower().replace("default", "") or None
        if fields["effort"] and fields["effort"] not in EFFORTS:
            raise ValueError(f"effort must be one of {', '.join(EFFORTS)}")
    cfg = dict(agent.config, **fields)
    (agent.path / "agent.toml").write_text(dump_toml(cfg), encoding="utf-8")
    if persona is not None:
        (agent.path / "AGENT.md").write_text(persona, encoding="utf-8")
    if memory is not None:
        (agent.path / "MEMORY.md").write_text(memory, encoding="utf-8")
    updated = load_agent(agent.slug, root)
    if conn is not None:
        from . import db
        db.upsert_agent(conn, updated.slug, **updated.db_fields())
    return updated


def rename_agent(old: str, new_name: str, root=None, conn=None) -> Agent:
    """Give an agent a new name: moves agents/<old>/ to agents/<new-slug>/, rewrites its toml and
    persona, repoints teammates' reports_to, regenerates the icon, and renames the DB row."""
    agent = find_agent(old, root)
    new_slug = slugify(new_name)
    if not SLUG.match(new_slug):
        raise ValueError(f"invalid name {new_name!r}")
    dest = _root(root) / new_slug
    if dest.exists() and new_slug != agent.slug:
        raise FileExistsError(f"agent {new_slug!r} already exists")
    if new_slug != agent.slug:
        shutil.move(str(agent.path), str(dest))
    cfg = dict(agent.config, name=new_name)
    (dest / "agent.toml").write_text(dump_toml(cfg), encoding="utf-8")
    for fname in ("AGENT.md", "MEMORY.md"):
        f = dest / fname
        if f.exists():
            f.write_text(re.sub(rf"\b{re.escape(agent.name)}\b", new_name, f.read_text(encoding="utf-8")), encoding="utf-8")
    for other in list_agents(root):
        if other.config.get("reports_to") == agent.slug and other.slug != new_slug:
            (other.path / "agent.toml").write_text(dump_toml(dict(other.config, reports_to=new_slug)), encoding="utf-8")
    renamed = load_agent(new_slug, root)
    write_icon(renamed)
    if conn is not None:
        from . import db
        if db.get_agent(conn, agent.slug):
            db.rename_agent(conn, agent.slug, new_slug, new_name)
        db.upsert_agent(conn, new_slug, **renamed.db_fields())
    return renamed


def sync_db(conn, root=None) -> list[Agent]:
    """Mirror agent.toml settings into the agents table (runtime status/spend columns untouched)."""
    from . import db
    agents = list_agents(root)
    for a in agents:
        db.upsert_agent(conn, a.slug, **a.db_fields())
    return agents
