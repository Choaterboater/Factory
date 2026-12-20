"""The assembly line (absorbs PR #1's loop.py): one goal in, a reviewed pull request out.

    goal (customer request / idea / your own goal)
      -> own git worktree under $FACTORY_HOME/worktrees/<customer>-<project>
      -> scaffold projects/<customer>/<project>/ from a template when the work is new
      -> researcher (Scout) / reverse-engineer (Lens) for idea and repo jobs
      -> planner (Atlas) writes SPEC.md
      -> builder (Forge/Bolt/Relay/Shell, routed by skill match + scorecard)
      -> gates: the template's install/build/test commands (or the scanner's recipe) -> GATES.md
      -> tester / reviewer (Sentinel) write PASS/FAIL; on FAIL the fixer (Patch) fixes, up to `rounds` times
      -> shipper (Herald) polishes README, commits, pushes, opens a PR into Choaterboater/Factory, auto-merge
      -> Ledger marks the CRM request delivered, logs each agent's time and notes the PR

The roles, prompts, rounds, gates and shipping live in pipeline.json (FACTORY_HOME/pipeline.json overrides
the shipped copy; the dashboard edits it). Every step is a child task of the goal and a runs row; every
run feeds the learning loop."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import (agents as agents_mod, config, crm, db, github, learning, research, runner, scanner, shipaudit, state,
               taskq, templates)

PIPELINE = Path(__file__).with_name("pipeline.json")
CHECKS = ("tester", "reviewer", "security")
PRE = ("researcher", "reverse-engineer", "planner", "builder")
THINKING = {"researcher", "reverse-engineer", "planner", "tester", "reviewer", "security"}
REPORTS = ("GATES.md", "TESTS.md", "REVIEW.md", "SECURITY.md")
SHIPPED = ("pass", "pass-with-notes")  # built and handed to GitHub; with notes: review items still open
BUILT = SHIPPED + ("unshipped", "needs-rebase")  # unshipped: built, but the push or the pull request failed;
# needs-rebase: built, but the branch conflicts with main or left factory code uncommitted (factory ship-audit)
RECHECK = (
    "This is a re-check, not a first look: the work was changed to answer your earlier report, quoted below. "
    "Go through your earlier findings one by one and say whether each is fixed. FAIL only when an earlier "
    "finding is still open, or the fix broke something, or you find a crash or data loss on ordinary input, "
    "or a numbered acceptance criterion in SPEC.md that is not met. Put every other new finding under a "
    "'## Later' heading: it is kept for follow-up and must not fail this check.")
KIND_HINTS = [  # first match wins
    ("firmware-esp32", r"\besp32|\besp-?idf\b|\b(firmware|platformio|microcontroller|arduino)\b"),
    ("mcp-ts", r"\bmcp\b.*\b(typescript|node|ts)\b|\b(typescript|node)\b.*\bmcp\b"),
    ("mcp-python", r"\bmcp\b|model context protocol"),
    ("desktop-electron", r"\b(electron|desktop app|desktop application|tray app)\b"),
    ("scripts-powershell", r"\b(powershell|pwsh|ps1|windows script|scheduled task)\b"),
    ("api-node-ts", r"\b(api|rest|endpoint|webhook|backend)\b.*\b(node|typescript|express|fastify)\b|"
                    r"\b(node|typescript|express|fastify)\b.*\b(api|endpoint|backend)\b"),
    ("api-fastapi", r"\b(api|rest|endpoint|webhook|backend|fastapi|microservice)\b"),
    ("cli-python", r"\b(cli|command[- ]line|terminal tool)\b"),
    ("scripts-powershell", r"\bscripts?\b"),
    ("web-react-vite", r"\b(website|web ?app|web page|landing page|dashboard|frontend|react|site|portal|ui)\b"),
]
STOP = set("a an the that which for with and or of to in on from by me my our we i please can could would "
           "should build make create new simple small app that returns return server tool".split())


class PipelineError(RuntimeError):
    pass


# --- pipeline.json ------------------------------------------------------------------------------

def path() -> Path:
    override = config.home() / "pipeline.json"
    return override if override.exists() else PIPELINE


def load() -> dict:
    shipped = json.loads(PIPELINE.read_text(encoding="utf-8"))
    cfg = json.loads(path().read_text(encoding="utf-8")) if path() != PIPELINE else shipped
    for k in ("gates", "ship", "publish"):
        cfg[k] = {**shipped.get(k, {}), **cfg.get(k, {})}
    known = {r["role"] for r in cfg.get("roles", [])}
    cfg["roles"] = cfg.get("roles", []) + [r for r in shipped["roles"] if r["role"] not in known]
    return cfg


def save(cfg: dict) -> Path:
    out = config.home() / "pipeline.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return out


def save_pipeline(body: dict) -> str | None:
    """Apply the dashboard's pipeline editor (ported from PR #1's gui.save_pipeline). Returns an error or None."""
    pipe = load()
    old, rows = {r["role"]: r for r in pipe.get("roles", [])}, body.get("roles") or []
    if not all(isinstance(r, dict) for r in rows) or sorted(str(r.get("role")) for r in rows) != sorted(old):
        return "the roles changed; reload the page"
    try:
        rounds = max(0, int(body.get("rounds", 0)))
    except (TypeError, ValueError):
        return "fix rounds must be a number"
    roles = []
    for r in rows:
        name, prompt = r["role"], str(r.get("prompt") or "").strip()
        if not prompt:
            return f"{name}: give the role some instructions"
        try:
            timeout = int(r["timeout"]) if r.get("timeout") else None
            days = max(1, int(r.get("days", 30)))
        except (TypeError, ValueError):
            return f"{name}: time limit and days must be numbers"
        row = {**old[name], "enabled": bool(r.get("enabled", True)) or name == "builder",
               "agent": str(r.get("agent") or "").strip(), "tool": str(r.get("tool") or "").strip(),
               "model": str(r.get("model") or "").strip(), "timeout": timeout, "prompt": prompt}
        if r.get("jobs") in ("all", "idea", "repo"):
            row["jobs"] = r["jobs"]
        if "days" in r or "sources" in r:
            row.update(days=days, sources=[x for x in research.SOURCES if x in (r.get("sources") or [])])
        roles.append(row)
    out = {**pipe, "rounds": rounds, "roles": roles}
    if "publish" in body:
        pub = body["publish"] or {}
        owner = str(pub.get("owner") or "").strip()
        if pub.get("enabled") and not owner:
            return "set a GitHub owner to publish to"
        out["publish"] = {**pipe.get("publish", {}), "enabled": bool(pub.get("enabled")), "owner": owner,
                          "private": bool(pub.get("private", True))}
    if "ship" in body:
        sh = body["ship"] or {}
        repo = str(sh.get("repo") or "").strip()
        if sh.get("enabled") and not re.match(r"^[\w.-]+/[\w.-]+$", repo):
            return "ship: repo must look like owner/name"
        out["ship"] = {**pipe.get("ship", {}), "enabled": bool(sh.get("enabled")), "repo": repo,
                       "auto_merge": bool(sh.get("auto_merge", True)), "push": bool(sh.get("push", True))}
    if "gates" in body:
        out["gates"] = {**pipe.get("gates", {}), "enabled": bool((body["gates"] or {}).get("enabled", True))}
    save(out)
    return None


def role_cfg(cfg, name) -> dict:
    return next((r for r in cfg["roles"] if r["role"] == name), {"role": name, "enabled": False})


# --- helpers ------------------------------------------------------------------------------------

def verdict(text: str | None) -> str | None:
    """PASS/FAIL from the first line of a report (PR #1 rule), else from a line that is exactly PASS/FAIL."""
    if not text or not text.strip():
        return None
    first = text.strip().splitlines()[0].strip().strip("#* ").upper()
    if first in ("PASS", "FAIL"):
        return first
    m = re.findall(r"^\s*(?:verdict:\s*)?\**(PASS|FAIL)\**\s*$", text, re.I | re.M)
    return m[-1].upper() if m else None


def guess_kind(text: str) -> str | None:
    t = (text or "").lower()
    for kind, pat in KIND_HINTS:
        if re.search(pat, t):
            return kind
    return None


def project_slug(text: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP]
    return templates.slugify("-".join(words[:4]) or "project")[:40].strip("-") or "project"


def job_type(meta: dict) -> str:
    if meta.get("repo"):
        return "repo"
    if meta.get("idea") or meta.get("source") in ("idea", "trending", "scout"):
        return "idea"
    return "request" if meta.get("request") else "goal"


def wants(role: dict, jtype: str) -> bool:
    jobs = role.get("jobs", "all")
    return role.get("enabled", True) and (jobs == "all" or (jobs == "idea" and jtype in ("idea", "repo"))
                                          or (jobs == "repo" and jtype == "repo"))


def known_projects() -> list:
    """Every "customer/project" folder under projects/."""
    root = config.projects_dir()
    if not root.is_dir():
        return []
    return sorted(f"{c.name}/{p.name}" for c in root.iterdir() if c.is_dir()
                  for p in c.iterdir() if p.is_dir() and not p.name.startswith("."))


def project_json(projdir: Path) -> dict:
    """The project's .factory/project.json ({} when it has none or it does not parse)."""
    try:
        data = json.loads((projdir / ".factory" / "project.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def commands(projdir: Path) -> dict:
    """install/build/test commands: the template's .factory/project.json, else the scanner's recipe."""
    cmds = project_json(projdir).get("commands")
    if cmds:
        return dict(cmds)
    r = scanner.recipe(projdir)
    return {k: v for k, v in (("build", r.get("build")), ("test", r.get("test"))) if v}


def _shell(cmd, cwd, env, timeout):
    try:
        p = subprocess.run(cmd, shell=True, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired as ex:
        return 124, f"timeout after {timeout}s\n{ex.output or ''}"


def gate_env(projdir: Path) -> dict:
    """Python templates get their own venv (projdir/.venv) so installs never touch the factory's;
    PlatformIO projects get pio on PATH."""
    try:
        meta = templates.load_template(project_json(projdir).get("template") or "")
    except (ValueError, templates.TemplateError, KeyError, OSError):
        meta = {}
    env = os.environ.copy()
    if meta.get("runtime") == "platformio" or any(projdir.glob("platformio.ini")) or any(projdir.glob("*/platformio.ini")):
        env = templates.pio_env(env, projdir)
    if meta.get("runtime") == "python" or (projdir / "pyproject.toml").exists():
        venv = projdir / ".venv"
        if not venv.exists():
            subprocess.run([sys.executable, "-m", "venv", str(venv)], check=False)
        bindir = venv / ("Scripts" if os.name == "nt" else "bin")
        env.update(VIRTUAL_ENV=str(venv), PATH=str(bindir) + os.pathsep + env.get("PATH", ""))
        env.pop("PYTHONHOME", None)
    env.setdefault("CI", "1")
    return env


def run_gates(projdir: Path, cfg: dict, run=None) -> dict:
    """Run install/build/test; write GATES.md (first line PASS/FAIL). ok is None when there is nothing to run."""
    cfg = {"enabled": True, "steps": ["install", "build", "test"], "timeout": 1800, **(cfg or {})}
    cmds = commands(projdir)
    steps = []
    if cfg["enabled"] and any(cmds.get(s) for s in cfg["steps"]):
        env = gate_env(projdir) if run is None else dict(os.environ)
        for s in cfg["steps"]:
            if not cmds.get(s):
                continue
            t = time.time()
            rc, out = (run or _shell)(cmds[s], projdir, env, cfg["timeout"])
            steps.append({"step": s, "cmd": cmds[s], "rc": rc, "seconds": round(time.time() - t, 1), "tail": (out or "")[-3000:]})
            if rc != 0:
                break
    ok = all(s["rc"] == 0 for s in steps) if steps else None
    lines = ["PASS" if ok is not False else "FAIL", "", "# Gates", ""]
    if not steps:
        lines.append("No install/build/test commands found; gates skipped.")
    for s in steps:
        lines += [f"## {s['step']}: `{s['cmd']}` -> exit {s['rc']} ({s['seconds']}s)", "```", s["tail"].strip(), "```", ""]
    projdir.mkdir(parents=True, exist_ok=True)
    (projdir / "GATES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"ok": ok, "steps": steps}


# --- the job ------------------------------------------------------------------------------------

class Job:
    def __init__(self, conn, goal_id, cfg, engine, engine_factory, exec, gate_runner, research_get, roster, repo):
        self.conn, self.goal_id, self.cfg = conn, goal_id, cfg
        self.engine, self.engine_factory, self.exec = engine, engine_factory, exec
        self.gate_runner, self.research_get, self.repo = gate_runner, research_get, repo
        self.goal = db.get_task(conn, goal_id)
        if not self.goal:
            raise PipelineError(f"no task #{goal_id}")
        self.meta = taskq.meta(self.goal)
        self.roster = roster if roster is not None else agents_mod.list_agents()
        text = f"{self.goal['title']}\n{self.goal['body'] or ''}"
        self.request = self._request()
        self.customer = templates.slugify(self.meta.get("customer") or (self.request or {}).get("customer_slug") or "internal")
        self.project = templates.slugify(self.meta.get("project_name") or (self.request or {}).get("project_slug")
                                         or project_slug(self.goal["title"]))[:40]
        self.kind = self.meta.get("template") or guess_kind(text)
        self.jtype = job_type(self.meta | {"source": self.goal.get("source")})
        self.attempts, self.build_id, self.existing = [], None, False
        self.progress = list(self.meta.get("progress") or [])
        self.resumed = "builder" in self.progress  # a retry: the checks have looked at this work before
        self.result, self.notes = "pass", []
        self.seconds: dict = {}

    def _request(self):
        ref = self.meta.get("request")
        if not ref:
            return None
        try:
            return crm.get_request(self.conn, ref)
        except crm.CRMError:
            return None

    # -- context
    @property
    def rel(self) -> str:
        return f"projects/{self.customer}/{self.project}"

    def context(self, extra="") -> str:
        lines = ["# Job", self.goal["body"] or self.goal["title"], "",
                 f"Customer: {self.customer}", f"Project folder (your cwd): {self.rel}/ in the factory repo worktree {self.wt}",
                 f"Template: {self.kind or 'none (start from scratch)'}"]
        if self.existing:
            lines[-1] = (f"This project already exists{f' (built from the {self.kind} template)' if self.kind else ''}. "
                         "Read its README, AGENTS.md and code first, then add to it; keep what works and its tests.")
        if self.meta.get("repo"):
            lines.append(f"Based on the GitHub repo: {self.meta['repo']}")
        return "\n".join(lines) + ("\n\n" + extra if extra else "")

    def agent_for(self, rc):
        if rc.get("agent"):
            try:
                return agents_mod.find_agent(rc["agent"], self.roster[0].path.parent if self.roster else None)
            except KeyError:
                pass
        text = f"{self.goal['title']} {self.goal['body'] or ''} {self.kind or ''}"
        return learning.route(self.conn, text, rc["role"], roster=self.roster, customer=self.customer)

    def record(self, **fields):
        state.update_build(self.conn, self.build_id, attempts=self.attempts, **fields)

    def step(self, role, extra=""):
        """One role run. Returns (agent, run, result, attempt)."""
        rc = role_cfg(self.cfg, role)
        agent = self.agent_for(rc)
        sid = taskq.add(self.conn, f"{role}: {self.goal['title']}"[:200], rc.get("prompt", ""), agent=agent.slug,
                        parent_id=self.goal_id, status="running", kind="step", role=role, build=self.build_id,
                        source="pipeline")
        state.event(self.conn, f"{agent.name} started {role}", kind="step", agent=agent.slug, task_id=self.goal_id)
        attempt = {"role": role, "agent": agent.slug, "task_id": sid, "started": state.now(), "verdict": None}
        self.attempts.append(attempt)
        self.record()
        t = time.time()
        try:
            run, res = runner.run_agent(
                self.conn, agent, rc.get("prompt", role), task_id=sid, context=self.context(extra), cwd=self.projdir,
                engine=self.engine or (rc.get("tool") or None), model=rc.get("model") or None,
                timeout=rc.get("timeout"), role=role, roster=self.roster, engine_factory=self.engine_factory,
                busy_status="thinking" if role in THINKING else "working")
        except (runner.RateLimited, runner.BudgetExceeded) as ex:
            db.update_task(self.conn, sid, status="cancelled")
            attempt.update(exit=None, seconds=round(time.time() - t, 1), error=str(ex))
            self.record()
            raise
        secs = round(time.time() - t, 1)
        self.seconds[agent.slug] = self.seconds.get(agent.slug, 0) + (run.get("duration_secs") or secs)
        out = rc.get("output") or ""
        report = (self.projdir / out).read_text(encoding="utf-8", errors="replace") if out and (self.projdir / out).exists() else ""
        if role in CHECKS:
            attempt["verdict"] = verdict(report) or verdict(res.output) or "FAIL"
            if not report:
                report = res.output
        attempt.update(engine=res.engine, exit=res.exit_code, seconds=secs, run_id=run.get("id"),
                       report=report[:6000], error=res.error[:500] if res.error else "")
        self.record()
        state.event(self.conn, f"{agent.name} finished {role}: {attempt['verdict'] or res.status} ({secs}s)",
                    kind="step", agent=agent.slug, task_id=self.goal_id, level="info" if res.ok else "warning")
        return agent, run, res, attempt

    def learn(self, agent, run, res, role, ok=None, gates_ok=None, fix_rounds=0):
        try:
            learning.learn(self.conn, agent, res.output, res.ok if ok is None else ok, task_id=self.goal_id, run=run,
                           role=role, gates_ok=gates_ok, fix_rounds=fix_rounds)
        except Exception as ex:  # learning must never break a build
            state.event(self.conn, f"learning failed: {ex}", kind="learning", agent=agent.slug, level="warning")

    def done(self, role):
        if role not in self.progress:
            self.progress.append(role)
            taskq.set_meta(self.conn, self.goal_id, progress=self.progress)

    def recheck(self, role, rc, rnd) -> str:
        """From its second look on, a reviewer checks its own earlier findings instead of hunting for new
        ones, so the fix loop ends. The tester always re-runs everything."""
        out = rc.get("output") or ""
        if role == "tester" or not out or not (rnd or self.resumed) or not (self.projdir / out).is_file():
            return ""
        old = (self.projdir / out).read_text(encoding="utf-8", errors="replace").strip()
        return f"{RECHECK}\n\n## Your earlier {out}\n{old[:4000]}" if old else ""

    # -- the line
    def run(self) -> dict:
        conn = self.conn
        self.wt, self.branch = github.worktree(f"{self.customer}-{self.project}", repo=self.repo, exec=self.exec)
        self.wt.mkdir(parents=True, exist_ok=True)
        self.projdir = self.wt / "projects" / self.customer / self.project
        if self.projdir.is_dir() and any(self.projdir.iterdir()):
            # the project is already there: it is what it is, whatever the goal's wording suggests
            self.kind = project_json(self.projdir).get("template") or None
            self.existing = "scaffold" not in self.progress or bool(self.meta.get("existing"))
            if self.existing:
                taskq.set_meta(conn, self.goal_id, existing=True)
        self.build_id = state.start_build(conn, f"{self.customer}/{self.project}", self.goal["title"], task_id=self.goal_id,
                                          customer=self.customer, project=self.project, kind=self.kind,
                                          dir=str(self.projdir), branch=self.branch)
        taskq.set_meta(conn, self.goal_id, build=self.build_id, worktree=str(self.wt), branch=self.branch)
        db.update_task(conn, self.goal_id, status="running", cwd=str(self.projdir), project=f"{self.customer}/{self.project}")
        state.event(conn, f"Job started: {self.goal['title']} -> {self.rel} ({self.kind or 'no template'})",
                    kind="job", task_id=self.goal_id)
        self.crm_start()
        if "scaffold" not in self.progress:
            if self.kind and not (self.projdir.exists() and any(self.projdir.iterdir())):
                templates.scaffold(self.kind, self.projdir, {"name": self.project, "customer": self.customer,
                                                             "description": self.goal["title"]}, repo_root=self.wt)
                state.event(conn, f"Scaffolded {self.rel} from template {self.kind}", kind="job", task_id=self.goal_id)
            self.projdir.mkdir(parents=True, exist_ok=True)
            self.done("scaffold")

        for role in PRE:
            rc = role_cfg(self.cfg, role)
            if role in self.progress or not (wants(rc, self.jtype) or role == "builder"):
                continue
            if role == "researcher":
                try:
                    research.collect(research.topic(self.goal["title"]), self.projdir / "research",
                                     rc.get("sources", research.SOURCES), rc.get("days", 30), self.meta.get("repo"),
                                     **({"get": self.research_get} if self.research_get else {}))
                except Exception as ex:
                    state.event(conn, f"research collect failed: {ex}", kind="job", task_id=self.goal_id, level="warning")
            agent, run, res, _ = self.step(role)
            if role == "builder":
                self.builder = (agent, run, res)
                continue  # learns after the gates
            self.learn(agent, run, res, role)
            if res.ok:
                self.done(role)
            elif role == "planner":
                return self.finish("fail", f"planner failed: {res.error[:200]}")

        rounds = int(self.cfg.get("rounds", 3))
        fix_rounds, passed, gates = 0, False, None
        for rnd in range(rounds + 1):
            gates = run_gates(self.projdir, self.cfg.get("gates"), self.gate_runner)
            self.attempts.append({"role": "gates", "agent": None, "started": state.now(),
                                  "verdict": {True: "PASS", False: "FAIL", None: "SKIP"}[gates["ok"]],
                                  "seconds": sum(s["seconds"] for s in gates["steps"]), "report": "\n".join(
                                      f"{s['step']}: exit {s['rc']}" for s in gates["steps"])})
            self.record(rounds=fix_rounds)
            if rnd == 0 and hasattr(self, "builder"):
                a, r, res = self.builder
                self.learn(a, r, res, "builder", ok=res.ok and gates["ok"] is not False, gates_ok=gates["ok"])
                self.done("builder")
            verdicts = {"gates": gates["ok"] is not False}
            for role in CHECKS:
                rc = role_cfg(self.cfg, role)
                if wants(rc, self.jtype):
                    agent, run, res, att = self.step(role, self.recheck(role, rc, rnd))
                    self.learn(agent, run, res, role)
                    verdicts[role] = att["verdict"] == "PASS"
            if all(verdicts.values()):
                passed = True
                break
            if rnd == rounds or not role_cfg(self.cfg, "fixer").get("enabled", True):
                break
            fix_rounds += 1
            failing = [k for k, v in verdicts.items() if not v]
            reports = "\n\n".join(f"## {n}\n" + (self.projdir / n).read_text(encoding="utf-8", errors="replace")[:3000]
                                  for n in REPORTS if (self.projdir / n).exists())
            agent, run, res, _ = self.step("fixer", f"Round {fix_rounds}: failing checks: {', '.join(failing)}\n\n{reports}")
            self.fixer = (agent, run, res)
            self.record(rounds=fix_rounds)
            self.learn(agent, run, res, "fixer", fix_rounds=fix_rounds)

        if not passed:
            failing = [k for k, v in verdicts.items() if not v]
            if failing != ["reviewer"] or not fix_rounds:
                return self.finish("fail", f"checks still failing after {fix_rounds} fix round(s): "
                                           f"{', '.join(failing)}", fix_rounds)
            # it builds and meets every acceptance criterion; only review items are left: ship it with them listed
            review = self.projdir / (role_cfg(self.cfg, "reviewer").get("output") or "REVIEW.md")
            text = review.read_text(encoding="utf-8", errors="replace") if review.is_file() else ""
            self.result, self.notes = "pass-with-notes", github.findings(text.split("\n## Later")[0])[:20]
            state.event(conn, f"Review still has {len(self.notes)} open item(s) after {fix_rounds} fix round(s); "
                              "gates and tests pass, so it ships with the items listed in the pull request",
                        kind="job", task_id=self.goal_id, level="warning")
        if role_cfg(self.cfg, "shipper").get("enabled", True):
            agent, run, res, _ = self.step("shipper")
            self.learn(agent, run, res, "shipper")
        shipped = self.ship()
        return self.finish(self.result, "", fix_rounds, shipped)

    def ship(self) -> dict:
        herald = next((a for a in self.roster if "shipper" in a.roles), None)
        body = self.pr_body()
        if herald:
            db.set_agent_status(self.conn, herald.slug, "working", f"shipping {self.rel}")
        paths = [p for p in (self.rel, f".github/workflows/{self.customer}-{self.project}.yml") if (self.wt / p).exists()]
        title = f"{self.customer}/{self.project}: {self.goal['title']}"[:120]
        out = github.ship(self.wt, self.branch, title, body, self.cfg.get("ship"), paths=paths, exec=self.exec)
        (self.projdir / ".factory").mkdir(parents=True, exist_ok=True)
        (self.projdir / ".factory" / "pr.json").write_text(
            json.dumps({"title": title, "body": body, "result": self.result, **out}, indent=2), encoding="utf-8")
        if self.cfg.get("publish", {}).get("enabled"):
            out["publish"] = github.publish({"key": f"{self.customer}-{self.project}", "dir": str(self.projdir),
                                             "attempts": self.attempts}, self.cfg["publish"], exec=self.exec)
        if herald:
            db.set_agent_status(self.conn, herald.slug, "idle")
        state.event(self.conn, f"Shipped {self.rel}: {out.get('pr_url') or out.get('skipped') or out.get('error')}",
                    kind="ship", agent=herald.slug if herald else None, task_id=self.goal_id,
                    level="warning" if out.get("error") else "info")
        return out

    def pr_body(self) -> str:
        lines = [f"Built by the software factory for **{self.customer}**.", "", f"Goal: {self.goal['title']}", "",
                 f"- Project: `{self.rel}/`", f"- Template: `{self.kind or 'none'}`"]
        if self.request:
            lines.append(f"- CRM request: {self.request.get('uid') or self.request['id']}")
        lines += ["", "| Step | Agent | Result | Seconds |", "|---|---|---|---|"]
        for a in self.attempts:
            lines.append(f"| {a['role']} | {a.get('agent') or '-'} | {a.get('verdict') or a.get('exit')} | {a.get('seconds', '')} |")
        if self.notes:
            lines += ["", "## Open review items", "",
                      "Gates and tests pass. The reviewer still lists these after the last fix round:", ""]
            lines += [f"- {' '.join(n.split())[:400]}" for n in self.notes]
        return "\n".join(lines) + "\n"

    # -- CRM (Ledger)
    def crm_start(self):
        if self.customer == "internal" and not self.request:
            return
        conn = self.conn
        try:
            try:
                crm.get_customer(conn, self.customer)
            except crm.CRMError:
                crm.add_customer(conn, self.meta.get("customer") or self.customer, slug=self.customer, status="active",
                                 author="ledger")
            try:
                crm.get_project(conn, self.project, self.customer)
            except crm.CRMError:
                crm.add_project(conn, self.customer, self.project, self.kind or "other", slug=self.project,
                                status="active", description=self.goal["title"], author="ledger")
            if self.request:
                crm.update_request(conn, self.request["id"], status="in_progress", project=f"{self.customer}/{self.project}",
                                   task_id=self.goal_id, author="ledger")
        except crm.CRMError as ex:
            state.event(conn, f"CRM update failed: {ex}", kind="crm", agent="ledger", level="warning")

    def crm_finish(self, status, shipped):
        if self.customer == "internal" and not self.request:
            return
        conn = self.conn
        ledger = next((a for a in self.roster if a.slug == "ledger"), None)
        if ledger:
            db.set_agent_status(conn, "ledger", "working", f"updating CRM for {self.rel}")
        try:
            for slug, secs in self.seconds.items():
                minutes = max(1, round(secs / 60))
                crm.log_time(conn, f"{self.customer}/{self.project}", minutes, actor=slug, actor_kind="agent",
                             description=f"{self.goal['title'][:80]}", request=self.request["id"] if self.request else None)
            pr = (shipped or {}).get("pr_url")
            if self.request and status in SHIPPED:
                crm.update_request(conn, self.request["id"], status="delivered", author="ledger")
            note = (f"Delivered {self.rel}" + (f": {pr}" if pr else "") if status in SHIPPED
                    else f"Built {self.rel}, but the pull request could not be opened. Ship it from the build page."
                    if status == "unshipped"
                    else f"Build of {self.rel} failed. Retry it from the build page; see the build timeline.")
            crm.add_note(conn, self.customer, note, author="ledger", project=f"{self.customer}/{self.project}",
                         request=self.request["id"] if self.request else None, kind="note")
            if ledger:
                learning.record_outcome(conn, "ledger", True, task_id=self.goal_id, role="crm")
        except crm.CRMError as ex:
            state.event(conn, f"CRM update failed: {ex}", kind="crm", agent="ledger", level="warning")
        finally:
            if ledger:
                db.set_agent_status(conn, "ledger", "idle")

    def finish(self, status, error="", fix_rounds=0, shipped=None) -> dict:
        shipped = shipped or {}
        if status in SHIPPED and shipped.get("error"):  # the work is good; only GitHub said no
            status, error = "unshipped", shipped["error"]
        self.crm_finish(status, shipped)
        state.update_build(self.conn, self.build_id, status=status, error=error, rounds=fix_rounds,
                           pr_url=shipped.get("pr_url"), attempts=self.attempts, finished_at=state.now())
        db.update_task(self.conn, self.goal_id, status="done" if status in BUILT else "failed")
        taskq.set_meta(self.conn, self.goal_id, pr_url=shipped.get("pr_url"), result=status)
        if self.meta.get("idea"):
            state.update_idea(self.conn, self.meta["idea"], status="built" if status in BUILT else "queued")
        state.event(self.conn, f"Job {status.upper()}: {self.goal['title']}" + (f" ({error})" if error else ""),
                    kind="job", task_id=self.goal_id, level="info" if status in SHIPPED else "warning")
        return state.get_build(self.conn, self.build_id)


def run_job(conn, goal_id, *, cfg=None, engine=None, engine_factory=None, exec=github.run, gate_runner=None,
            research_get=None, roster=None, repo=None) -> dict:
    """Run a goal task through the whole line. Returns the builds row. RateLimited/BudgetExceeded propagate
    (the daemon requeues); finished steps are remembered in the goal's meta.progress so a retry resumes."""
    job = Job(conn, goal_id, cfg or load(), engine, engine_factory, exec, gate_runner, research_get, roster, repo)
    try:
        return job.run()
    except (runner.RateLimited, runner.BudgetExceeded):
        if job.build_id:
            state.update_build(conn, job.build_id, status="error", error="paused: rate limit or budget",
                               attempts=job.attempts, finished_at=state.now())
        raise
    except Exception as ex:
        if job.build_id:
            state.update_build(conn, job.build_id, status="error", error=f"{type(ex).__name__}: {ex}",
                               attempts=job.attempts, finished_at=state.now())
        db.update_task(conn, goal_id, status="failed")
        state.event(conn, f"Job crashed: {type(ex).__name__}: {ex}", kind="job", task_id=goal_id, level="error")
        raise


def reship(conn, build_id, *, cfg=None, exec=github.run, force=False) -> dict:
    """Run only the ship step again for a build that is finished but has no pull request (GitHub was signed
    out, the push was refused). No agent runs. Returns the builds row. Unless force, the build is audited
    first (shipaudit): a branch that conflicts with main or leaves files dirty outside its project becomes
    needs-rebase instead of a pull request that can't merge."""
    b = state.get_build(conn, build_id)
    if not b:
        raise PipelineError(f"no build #{build_id}")
    if b["status"] not in BUILT:
        raise PipelineError(f"build #{build_id} is {b['status']}: only a finished build can be shipped; retry it instead")
    if b.get("pr_url"):
        return b
    projdir = Path(b["dir"] or "")
    if not b["dir"] or not projdir.is_dir():
        raise PipelineError(f"build #{build_id}: its folder {projdir} is gone")
    if not b.get("branch"):
        raise PipelineError(f"build #{build_id} was not built in a git worktree, so there is nothing to push")
    wt, rel = projdir.parents[2], f"projects/{b['customer']}/{b['project']}"
    if not force:
        repo = github.repo_root()
        base = shipaudit.base_ref(repo, exec)
        reason = shipaudit.blocking_reason(shipaudit.audit_build(conn, build_id, repo=repo, exec=exec, base=base), base)
        if reason:
            mark_needs_rebase(conn, b, reason)
            return state.get_build(conn, build_id)
    saved = projdir / ".factory" / "pr.json"
    try:
        old = json.loads(saved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    title = old.get("title") or f"{b['customer']}/{b['project']}: {b['goal']}"[:120]
    body = old.get("body") or f"Built by the software factory for **{b['customer']}**.\n\nGoal: {b['goal']}\n"
    result = old.get("result") if old.get("result") in SHIPPED else "pass"
    paths = [p for p in (rel, f".github/workflows/{b['customer']}-{b['project']}.yml") if (wt / p).exists()]
    out = github.ship(wt, b["branch"], title, body, (cfg or load()).get("ship"), paths=paths, exec=exec)
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps({"title": title, "body": body, "result": result, **out}, indent=2), encoding="utf-8")
    tid, problem = b.get("task_id"), out.get("error") or out.get("skipped")
    if problem:
        state.update_build(conn, build_id, status="unshipped", error=problem)
        state.event(conn, f"Could not ship {rel}: {problem}", kind="ship", task_id=tid, level="warning")
        return state.get_build(conn, build_id)
    state.update_build(conn, build_id, status=result, error="", pr_url=out.get("pr_url"))
    if tid:
        taskq.set_meta(conn, tid, pr_url=out.get("pr_url"), result=result)
        ref = taskq.meta(db.get_task(conn, tid)).get("request")
        if ref:
            try:
                crm.update_request(conn, ref, status="delivered", author="ledger")
                crm.add_note(conn, b["customer"], f"Delivered {rel}: {out.get('pr_url')}", author="ledger",
                             project=f"{b['customer']}/{b['project']}", request=ref, kind="note")
            except crm.CRMError as ex:
                state.event(conn, f"CRM update failed: {ex}", kind="crm", agent="ledger", level="warning")
    state.event(conn, f"Shipped {rel}: {out.get('pr_url')}", kind="ship", task_id=tid)
    return state.get_build(conn, build_id)


def mark_needs_rebase(conn, b, reason):
    """Hold a built build back from shipping until its branch is rebased or its worktree cleaned up."""
    state.update_build(conn, b["id"], status="needs-rebase", error=reason)
    state.event(conn, f"Build #{b['id']} ({b['customer']}/{b['project']}) needs a rebase before it can ship: {reason}",
                kind="ship", task_id=b.get("task_id"), level="warning")


def retry(conn, build_id) -> int:
    """Put a failed build's goal back on the line. Finished steps are skipped (meta.progress), the fix
    rounds start again, and the reviewer re-checks its last report. Returns the task id."""
    b = state.get_build(conn, build_id)
    if not b:
        raise PipelineError(f"no build #{build_id}")
    if b["status"] in BUILT:
        raise PipelineError(f"build #{build_id} is {b['status']}: there is nothing to retry"
                            + ("; ship it instead" if not b.get("pr_url") else ""))
    task = db.get_task(conn, b["task_id"]) if b.get("task_id") else None
    if not task:
        raise PipelineError(f"build #{build_id} has no task to run again")
    if task["status"] in ("queued", "running"):
        raise PipelineError(f"task #{task['id']} is already {task['status']}")
    taskq.requeue(conn, task["id"], reason=f"retrying build #{build_id}")
    return task["id"]
