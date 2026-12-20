"""Git and GitHub plumbing for the assembly line (Herald's tools).

- worktree(): every job gets its own git worktree under $FACTORY_HOME/worktrees/<name> on branch
  factory/<name>, cut from origin/main of the factory repo, so agents never trip over each other.
- ship(): commit the job's projects/<customer>/<project>/ plus the factory dirs it changed (build_paths),
  never registry.json/CATALOG.md; refuse to push when other tracked changes are left behind; else push
  the branch, open a PR into Choaterboater/Factory (pipeline.json "ship") and turn on auto-merge so it lands once CI is green.
- findings()/collect()/publish() are ported from PR #1: split check reports into findings and,
  when "publish" is on, push an app to its own repo and file each finding as an issue.

Every command goes through an injectable exec(args, cwd) -> (ok, output) so tests never touch GitHub."""
import json
import re
import subprocess
from pathlib import Path

from . import config
from .templates import slugify

DEFAULT_REPO = "Choaterboater/Factory"


def run(args, cwd=None, timeout=600):
    """Run a command; return (ok, output). Never raises on a non-zero exit or a missing binary."""
    try:
        p = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return False, f"{type(ex).__name__}: {ex}"
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def auth_status(exec=run) -> dict:
    """Can this process open pull requests? {ok, detail}. gh reads GH_TOKEN, then its saved login."""
    ok, msg = exec(["gh", "auth", "status"], None, 30)
    lines = [ln.strip() for ln in (msg or "").splitlines() if ln.strip()]
    bad = next((ln for ln in lines if "invalid" in ln.lower() or "not logged" in ln.lower() or "error" in ln.lower()), "")
    return {"ok": bool(ok), "detail": "" if ok else (bad or (lines[0] if lines else "gh is not signed in"))[:300]}


# --- worktrees ----------------------------------------------------------------------------------

def repo_root() -> Path | None:
    """The factory's own git checkout: FACTORY_HOME when it is a clone (D:\\factory), else this source tree."""
    for p in (config.home(), config.CHECKOUT):
        if (p / ".git").exists():
            return p
    return None


def worktrees_dir() -> Path:
    return config.home() / "worktrees"


def worktree(name, repo=None, base="main", exec=run) -> tuple[Path, str | None]:
    """Create (or reuse) $FACTORY_HOME/worktrees/<name> on branch factory/<name>. Returns (path, branch);
    branch is None when there is no git repo to branch from (a plain folder is used instead)."""
    name = slugify(name)[:60] or "job"
    path = worktrees_dir() / name
    branch = f"factory/{name}"
    repo = Path(repo) if repo else repo_root()
    if path.exists() and any(path.iterdir()):
        return path, branch if (path / ".git").exists() else None
    if repo is None:
        path.mkdir(parents=True, exist_ok=True)
        return path, None
    path.parent.mkdir(parents=True, exist_ok=True)
    exec(["git", "-C", repo, "fetch", "-q", "origin", base])
    for start in (f"origin/{base}", base, "HEAD"):
        ok, _ = exec(["git", "-C", repo, "worktree", "add", "-f", "-B", branch, path, start])
        if ok:
            return path, branch
    path.mkdir(parents=True, exist_ok=True)
    return path, None


def remove_worktree(path, repo=None, exec=run):
    repo = Path(repo) if repo else repo_root()
    if repo is not None:
        exec(["git", "-C", repo, "worktree", "remove", "--force", path])


# --- shipping -----------------------------------------------------------------------------------

# Factory code a build may change besides its own projects/<customer>/<project>/ folder.
SHARED_DIRS = ("factory", "tests", "skills", "scripts")
# Written by the factory itself while it runs; never part of a build's commit.
NEVER_COMMIT = ("registry.json", "CATALOG.md")


def changed(cwd, pathspecs=(), untracked=True, exec=run) -> list[str]:
    """Repo-relative paths changed in cwd since HEAD (optionally limited to pathspecs), plus untracked,
    not-ignored files when `untracked`. Uses name-only listings: run() strips output, which would eat the
    leading status column of `git status --porcelain`."""
    tail = ["--", *pathspecs] if pathspecs else []
    lists = [["git", "-c", "core.quotepath=off", "diff", "--name-only", "HEAD", *tail]]
    if untracked:
        lists.append(["git", "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard", *tail])
    files = []
    for args in lists:
        ok, msg = exec(args, cwd=cwd)
        if ok:
            files += [ln.strip() for ln in (msg or "").splitlines() if ln.strip() and ln.strip() not in files]
    return files


def build_paths(cwd, rel, workflow=None, exec=run) -> list[str]:
    """What a build commits: its project folder, its CI workflow, and each of SHARED_DIRS it changed."""
    cwd = Path(cwd)
    paths = [p for p in (rel, workflow) if p and (cwd / p).exists()]
    return paths + [d for d in SHARED_DIRS if changed(cwd, [d], exec=exec)]


def _under(name, paths):
    name = name.replace("\\", "/")
    return any(name == p or name.startswith(p.rstrip("/") + "/") for p in (str(x).replace("\\", "/") for x in paths))


def _revert_runtime_files(cwd, base, exec=run):
    """Stage the base version of each NEVER_COMMIT file an earlier commit on this branch changed, so the
    ship commit takes that noise back out of the PR. Skipped when the base branch can't be resolved."""
    ref = next((r for r in (f"origin/{base}", base)
                if exec(["git", "rev-parse", "--verify", "-q", r], cwd=cwd)[0]), None)
    if not ref:
        return
    ok, mb = exec(["git", "merge-base", "HEAD", ref], cwd=cwd)
    mb = (mb or "").strip()
    if not ok or not mb:
        return
    for f in NEVER_COMMIT:
        ok, msg = exec(["git", "diff", "--name-only", mb, "HEAD", "--", f], cwd=cwd)
        if ok and (msg or "").strip() and not exec(["git", "checkout", mb, "--", f], cwd=cwd)[0]:
            exec(["git", "rm", "-q", "--cached", "--ignore-unmatch", "--", f], cwd=cwd)  # added by the branch


def ship(cwd, branch, title, body="", cfg=None, paths=None, exec=run) -> dict:
    """Commit, push and open a PR (with auto-merge). cfg keys: enabled, repo, base, push, auto_merge,
    merge_method. Returns {committed, pushed, pr_url, auto_merge, error|skipped}."""
    cfg = {"enabled": True, "repo": DEFAULT_REPO, "base": "main", "push": True, "auto_merge": True,
           "merge_method": "squash", **(cfg or {})}
    out = {"branch": branch, "committed": False, "pushed": False, "pr_url": None, "auto_merge": False}
    if not branch:
        return {**out, "skipped": "not a git worktree"}
    exec(["git", "reset", "-q"], cwd=cwd)  # drop anything staged earlier: only `paths` go in this commit
    exec(["git", "add", "-A", "--", *(paths or ["."])], cwd=cwd)
    for f in NEVER_COMMIT:  # unstage per file, not via ":(exclude)" pathspecs: git 2.55 then silently skips
        exec(["git", "reset", "-q", "--", f], cwd=cwd)  # some untracked dirs (projects/internal/<x>)
    _revert_runtime_files(cwd, cfg["base"], exec)
    ok, msg = exec(["git", "commit", "-q", "-m", title, "-m", body[:4000] or title], cwd=cwd)
    out["committed"] = ok or "nothing to commit" in msg
    if paths:  # a build commits only its paths: refuse to push a branch that leaves its other changes behind
        left = [f for f in changed(cwd, untracked=False, exec=exec) if f not in NEVER_COMMIT and not _under(f, paths)]
        if left:
            return {**out, "error": "uncommitted changes outside the project: " + ", ".join(left[:20])}
    if not cfg["enabled"] or not cfg["push"]:
        return {**out, "skipped": "shipping disabled in pipeline.json"}
    ok, msg = exec(["git", "push", "-u", "origin", f"HEAD:{branch}", "--force-with-lease"], cwd=cwd)
    if not ok:
        return {**out, "error": "push failed: " + msg[-300:]}
    out["pushed"] = True
    ok, msg = exec(["gh", "pr", "create", "--repo", cfg["repo"], "--base", cfg["base"], "--head", branch,
                    "--title", title, "--body", body or title], cwd=cwd)
    url = _url(msg)
    if not ok and not url:  # already open: look it up
        ok, msg = exec(["gh", "pr", "view", branch, "--repo", cfg["repo"], "--json", "url", "-q", ".url"], cwd=cwd)
        url = _url(msg)
    if not url:
        return {**out, "error": "pr create failed: " + msg[-300:]}
    out["pr_url"] = url
    if cfg["auto_merge"]:
        ok, msg = exec(["gh", "pr", "merge", url, "--auto", f"--{cfg['merge_method']}"], cwd=cwd)
        if not ok and "auto" in msg.lower() and "not allowed" in msg.lower():
            ok, msg = exec(["gh", "pr", "merge", url, f"--{cfg['merge_method']}"], cwd=cwd)
        out["auto_merge"] = ok
        if not ok:
            out["merge_note"] = msg[-300:]
    return out


def pr_state(url, exec=run) -> dict:
    """{state, merged, checks} for a PR URL, or {} when gh cannot tell."""
    ok, msg = exec(["gh", "pr", "view", url, "--json", "state,mergedAt,statusCheckRollup"])
    if not ok:
        return {}
    try:
        d = json.loads(msg)
    except ValueError:
        return {}
    checks = [c.get("conclusion") or c.get("status") for c in d.get("statusCheckRollup") or []]
    return {"state": d.get("state"), "merged": bool(d.get("mergedAt")), "checks": checks}


def _url(text):
    m = re.search(r"https://github\.com/\S+/pull/\d+", text or "")
    return m.group(0) if m else None


# --- findings (ported from PR #1) ---------------------------------------------------------------

def findings(text):
    """Split a check report (TESTS/REVIEW/SECURITY) into findings: its numbered or bulleted items after the verdict line."""
    lines = text.splitlines()
    body = "\n".join(lines[1:]) if lines and lines[0].strip().strip("#* ").upper() in ("PASS", "FAIL") else text
    items, cur = [], None
    for line in body.splitlines():
        if re.match(r"\s*(\d+[.)]|[-*])\s+\S", line):  # a new list item starts a new finding
            if cur:
                items.append(cur)
            cur = line
        elif cur is not None and line.strip():
            cur += "\n" + line
    if cur:
        items.append(cur)
    return [i.strip() for i in items if i.strip()]


def title(source, item):
    first = re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", item.splitlines()[0]).strip().strip("*`#")
    return f"[{source}] {first[:90]}" if first else f"[{source}] finding"


def collect(record):
    """Every check finding in a build, deduplicated by title: [(source, title, body)]."""
    src = {"tester": "tests", "reviewer": "review", "security": "security"}
    out, seen = [], set()
    for a in record.get("attempts", []):
        source = src.get(a.get("role"))
        if not source or not a.get("report"):
            continue
        for item in findings(a["report"]):
            t = title(source, item)
            if t not in seen:
                seen.add(t)
                out.append((source, t, item))
    return out


def publish(record, cfg, exec=run):
    """Create or reuse the app's own GitHub repo, push it, and file an issue per finding (pipeline.json
    "publish"; off by default). record needs key, dir (absolute) and attempts. Returns a status dict."""
    owner = (cfg.get("owner") or "").strip()
    if not owner:
        return {"skipped": "no owner set"}
    slug = f"{owner}/{cfg.get('prefix', 'app-')}{slugify(record['key'])}"
    app = Path(record["dir"])
    if not (app / ".git").exists():
        exec(["git", "init", "-q"], cwd=app)
    exec(["git", "add", "-A"], cwd=app)
    exec(["git", "commit", "-q", "-m", f"Factory build: {record['key']}"], cwd=app)  # may be nothing new to commit
    if exec(["gh", "repo", "view", slug])[0]:
        exec(["git", "remote", "add", "origin", f"https://github.com/{slug}.git"], cwd=app)  # no-op if already set
        pushed, out = exec(["git", "push", "origin", "HEAD"], cwd=app)
    else:
        vis = "--private" if cfg.get("private", True) else "--public"
        pushed, out = exec(["gh", "repo", "create", slug, vis, "--source", str(app), "--remote", "origin", "--push"])
    if not pushed:
        return {"repo": slug, "error": "push failed: " + out[:200]}
    filed = failed = 0
    for source, t, body in collect(record):
        ok, _ = exec(["gh", "issue", "create", "--repo", slug, "--title", t,
                      "--body", f"{body}\n\n---\nFiled by the software factory from {source.upper()}.md."])
        filed += ok
        failed += not ok
    return {"repo": slug, "url": f"https://github.com/{slug}", "issues_filed": filed, "issues_failed": failed}
