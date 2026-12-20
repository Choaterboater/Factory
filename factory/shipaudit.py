"""`factory ship-audit`: the ship-gap-audit / worktree-dirty-before-ship checklist as code.

For every built build (pipeline.BUILT) it reports commits ahead of and behind the base (origin/main, else main),
tracked files left dirty in the worktree outside the build's project, `git merge-tree` conflicts with the base,
other builds on the same branch, the pull request and the gh login. needs_person is True when a build that still
has to ship can't ship cleanly, or when one is waiting and gh is signed out.

Read-only and offline: every git/gh call goes through the injectable exec(args, cwd=None, timeout=...) -> (ok, out)
(github.run), and nothing here fetches, pushes or writes to the database."""
import re
from pathlib import Path

from . import github, state

WAITING = ("unshipped", "needs-rebase")  # built, but no pull request yet
SHIP_BLOCKERS = ("dirty", "conflict")   # problems that make a pull request unmergeable or incomplete
_OID = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")


def _built():
    from .pipeline import (
        BUILT,  # pipeline imports this module; import lazily to keep the cycle harmless
    )
    return BUILT


def _git(exec, repo, *args, cwd=None):
    return exec(["git", "-C", str(repo), *args], cwd=cwd, timeout=120)


def base_ref(repo, exec=None) -> str | None:
    """R1: origin/main when that ref exists in repo, else main; None without a repo."""
    exec = exec or github.run
    if repo is None:
        return None
    ok, _ = _git(exec, repo, "rev-parse", "--verify", "-q", "origin/main")
    return "origin/main" if ok else "main"


def _ahead_behind(output) -> tuple[int | None, int | None]:
    """`rev-list --left-right --count base...branch` prints "<behind>\\t<ahead>". Returns (ahead, behind),
    (None, None) when the output can't be parsed."""
    parts = (output or "").split()
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        return None, None
    return int(parts[1]), int(parts[0])


def _classify_merge(ok, output) -> tuple[str, list]:
    """`merge-tree --write-tree --name-only` result -> ("clean"|"conflict"|"error", conflicted paths)."""
    if ok:
        return "clean", []
    lines = (output or "").splitlines()
    if not lines or not _OID.match(lines[0].strip()):
        return "error", []
    paths = []
    for line in lines[1:]:
        if not line.strip():
            break
        paths.append(line.strip())
    return "conflict", paths


def _dirty(exec, root: Path, b) -> list:
    ok, out = exec(["git", "-c", "core.quotepath=off", "diff", "--name-only", "HEAD"], cwd=str(root), timeout=120)
    if not ok:
        return []
    project = f"projects/{b['customer']}/{b['project']}/"
    workflow = f".github/workflows/{b['customer']}-{b['project']}.yml"
    keep = []
    for p in (ln.strip().replace("\\", "/") for ln in out.splitlines()):
        if not p or p.startswith(project) or p == workflow or p in github.NEVER_COMMIT:
            continue
        keep.append(p)
    return keep


def _kind(b, everyone, built) -> tuple[str, int | None]:
    """R3: info | superseded | actionable, plus the id of the newest build that supersedes this one."""
    if b.get("pr_url"):
        return "info", None
    if b["status"] in WAITING:
        newer = [o["id"] for o in everyone
                 if o["id"] > b["id"] and b.get("branch") and o.get("branch") == b["branch"] and o["status"] in built]
        if newer:
            return "superseded", max(newer)
        return "actionable", None
    return "info", None


def _all_builds(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, status, branch, pr_url FROM builds ORDER BY id")]


def _row(b, everyone, repo, base, exec) -> dict:
    kind, superseded_by = _kind(b, everyone, _built())
    row = {"id": b["id"], "status": b["status"], "branch": b.get("branch"), "pr_url": b.get("pr_url"),
           "merged": bool(b.get("merged")), "kind": kind, "superseded_by": superseded_by,
           "ahead": None, "behind": None, "merge": "skipped", "conflicts": [], "dirty": [],
           "same_branch": [f"#{o['id']} {o['status']}" for o in everyone
                           if o["id"] != b["id"] and b.get("branch") and o.get("branch") == b["branch"]],
           "problems": []}
    found = []
    projdir = Path(b["dir"]) if b.get("dir") else None
    root = projdir.parents[2] if projdir is not None and len(projdir.parents) > 2 else None
    if root is None or not projdir.is_dir() or not root.is_dir():
        found.append("no-worktree")
    elif base is not None:
        row["dirty"] = _dirty(exec, root, b)
    if base is not None:
        branch = b.get("branch")
        if not branch or not _git(exec, repo, "rev-parse", "--verify", "-q", branch)[0]:
            found.append("no-branch")
        else:
            _, counts = _git(exec, repo, "rev-list", "--left-right", "--count", f"{base}...{branch}")
            row["ahead"], row["behind"] = _ahead_behind(counts)
            ok, out = _git(exec, repo, "merge-tree", "--write-tree", "--name-only", base, branch)
            row["merge"], row["conflicts"] = _classify_merge(ok, out)
    if row["dirty"]:
        found.append("dirty")
    if row["merge"] == "conflict":
        found.append("conflict")
    elif row["merge"] == "error":
        found.append("merge-error")
    if kind == "actionable":
        row["problems"] = found
    return row


def audit_build(conn, build_id, *, repo=None, exec=None, base=None) -> dict | None:
    """The R4 row for one build (any status), or None when there is no such build."""
    exec = exec or github.run
    b = state.get_build(conn, build_id)
    if not b:
        return None
    repo = Path(repo) if repo else github.repo_root()
    base = base or base_ref(repo, exec)
    return _row(b, _all_builds(conn), repo, base, exec)


def audit(conn, repo=None, exec=None, auth=None, statuses=None) -> dict:
    """{base, auth, rows, needs_person}. rows: every build whose status is in pipeline.BUILT (or `statuses`),
    newest first. exec defaults to github.run, looked up at call time."""
    exec = exec or github.run
    repo = Path(repo) if repo else github.repo_root()
    base = base_ref(repo, exec)
    everyone = _all_builds(conn)
    want = tuple(statuses or _built())
    rows = []
    for b in sorted((o for o in everyone if o["status"] in want), key=lambda o: -o["id"]):
        rows.append(_row(state.get_build(conn, b["id"]), everyone, repo, base, exec))
    auth = auth if auth is not None else github.auth_status(exec)
    actionable = [r for r in rows if r["kind"] == "actionable"]
    needs = any(r["problems"] for r in actionable) or (not auth.get("ok") and bool(actionable))
    return {"base": base, "auth": {"ok": bool(auth.get("ok")), "detail": auth.get("detail", "")},
            "rows": rows, "needs_person": bool(needs)}


def blocking_reason(row, base) -> str:
    """Why a build can't ship as-is (dirty and/or conflicting), '' when nothing blocks it. Max 300 characters."""
    parts = []
    if "conflict" in row["problems"]:
        parts.append(f"conflicts with {base}: " + (", ".join(row["conflicts"]) or "see merge-tree"))
    if "dirty" in row["problems"]:
        parts.append("dirty outside project: " + ", ".join(row["dirty"]))
    return "; ".join(parts)[:300]


def verdict(row) -> str:
    if row["kind"] == "superseded":
        return f"SUPERSEDED by #{row['superseded_by']}"
    if row["kind"] == "info":
        return "INFO"
    return "NEEDS PERSON: " + ",".join(row["problems"]) if row["problems"] else "OK"


def _n(n):
    return "?" if n is None else str(n)


def format_report(result) -> str:
    """R6: the text report."""
    auth = result["auth"]
    lines = [f"base: {result['base'] or 'none'}",
             "gh auth: ok" if auth["ok"] else f"gh auth: signed out ({auth.get('detail') or 'unknown'})"]
    for r in result["rows"]:
        same = f" same-branch={','.join(s.split()[0] for s in r['same_branch'])}" if r["same_branch"] else ""
        lines.append(f"#{r['id']} {r['status']} {r['branch'] or '-'} ahead={_n(r['ahead'])} behind={_n(r['behind'])} "
                     f"merge={r['merge']} dirty={len(r['dirty'])} pr={r['pr_url'] or '-'}{same} {verdict(r)}")
        lines += [f"  conflict: {p}" for p in r["conflicts"]]
        lines += [f"  dirty: {p}" for p in r["dirty"]]
    lines.append(f"needs a person: {'yes' if result['needs_person'] else 'no'}")
    return "\n".join(lines)
