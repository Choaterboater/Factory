#!/usr/bin/env python3
"""Publish each built app to its own GitHub repo and file an issue for every finding.

Off by default. Turn it on in pipeline.json ("publish": {"enabled": true, "owner": "you"}) or the control panel.
It needs the gh CLI, logged in to an account allowed to create repos; it runs on the machine that runs the loop,
and files nothing unless switched on. One repo per app (named <prefix><slug>), and one issue per tester, reviewer
and security finding, deduplicated by title.

  python3 github.py apps/idea-notes --owner you            # push it and file its findings as issues
"""
import argparse, json, re, subprocess, sys
from pathlib import Path

import factory, loop


def run(args, cwd=None):
    """Run a command; return (ok, output). Never raises on a non-zero exit."""
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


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
    """Create or reuse the app's GitHub repo, push it, and file an issue per finding. Returns a status dict."""
    owner = (cfg.get("owner") or "").strip()
    if not owner:
        return {"skipped": "no owner set"}
    slug = f"{owner}/{cfg.get('prefix', 'app-')}{factory.slug(record['key'])}"
    app = loop.HERE / record["dir"]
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


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dir", help="the app folder, e.g. apps/idea-notes")
    ap.add_argument("--owner", required=True, help="GitHub owner to create the repo under")
    ap.add_argument("--public", action="store_true")
    a = ap.parse_args(argv)
    builds = loop.load_json(loop.BUILDS, {})
    rel = str(Path(a.dir))
    record = next((b for b in builds.values() if b["dir"] == rel), None)
    if not record:
        sys.exit(f"no build found for {rel} in {loop.BUILDS.name}")
    print(json.dumps(publish(record, {"owner": a.owner, "private": not a.public}), indent=2))


if __name__ == "__main__":
    main()
