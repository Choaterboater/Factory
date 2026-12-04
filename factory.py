#!/usr/bin/env python3
"""Software factory: find trending GitHub repos (daily/weekly/monthly), keep them in a registry, clone them.

  python3 factory.py scan [--period daily|weekly|monthly|all] [--limit 25] [--language python]
  python3 factory.py add owner/repo [owner/repo ...]
  python3 factory.py list [--period weekly]
  python3 factory.py build [--period daily] [--max 10]   # shallow-clone registry repos into repos/
"""
import argparse, datetime as dt, json, os, subprocess, sys, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGISTRY = HERE / "registry.json"
REPOS = HERE / "repos"
PERIODS = {"daily": 1, "weekly": 7, "monthly": 30}
API = "https://api.github.com"


def gh_get(path):
    req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "software-factory"})
    if os.environ.get("GITHUB_TOKEN"):  # optional: lifts the search limit from 10 to 30 requests/min
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def trending(period, limit, language=None, today=None):
    # shortcut: github.com/trending has no API, so "trending" = repos created in the window, sorted by stars.
    since = (today or dt.date.today()) - dt.timedelta(days=PERIODS[period])
    q = f"created:>={since.isoformat()}" + (f" language:{language}" if language else "")
    query = urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": min(limit, 100)})
    items = gh_get(f"/search/repositories?{query}")["items"]
    # shortcut: drops the common star-farmed "<Thing>-Download/.github" bait repos; spam with other names gets through.
    return [r for r in items if not r["fork"] and not r["archived"] and r["name"] != ".github"]


def load():
    return json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}


def save(reg):
    REGISTRY.write_text(json.dumps(reg, indent=2, sort_keys=True) + "\n")


def merge(reg, repo, period, now):
    """Add or refresh one GitHub API repo object in the registry, tagged with how it was found."""
    entry = reg.setdefault(repo["full_name"], {"first_seen": now, "periods": []})
    entry.update(url=repo["html_url"], clone_url=repo["clone_url"], description=repo.get("description") or "",
                 language=repo.get("language") or "", stars=repo["stargazers_count"], last_seen=now)
    if period not in entry["periods"]:
        entry["periods"].append(period)
    return entry


def cmd_scan(a):
    reg, now = load(), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for p in PERIODS if a.period == "all" else [a.period]:
        items = trending(p, a.limit, a.language)
        new = sum(r["full_name"] not in reg for r in items)
        for r in items:
            merge(reg, r, p, now)
        print(f"{p}: {len(items)} repos, {new} new")
    save(reg)
    print(f"registry: {len(reg)} repos -> {REGISTRY}")


def cmd_add(a):
    reg, now = load(), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for name in a.repos:
        merge(reg, gh_get(f"/repos/{name}"), "manual", now)
        print(f"added {name}")
    save(reg)


def selected(reg, period):
    rows = [(k, v) for k, v in reg.items() if not period or period in v["periods"]]
    return sorted(rows, key=lambda kv: -kv[1]["stars"])


def cmd_list(a):
    for name, e in selected(load(), a.period):
        print(f"{e['stars']:>7}★  {name:<45} {e['language']:<12} {','.join(e['periods']):<22} {e['description'][:70]}")


def cmd_build(a):
    REPOS.mkdir(exist_ok=True)
    for name, e in selected(load(), a.period)[: a.max]:
        dest = REPOS / name.replace("/", "__")
        if dest.exists():
            print(f"skip   {name} (already cloned)")
            continue
        ok = subprocess.run(["git", "clone", "--depth", "1", "--quiet", e["clone_url"], str(dest)]).returncode == 0
        print(f"{'cloned' if ok else 'FAILED'} {name}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan"); s.add_argument("--period", choices=[*PERIODS, "all"], default="all")
    s.add_argument("--limit", type=int, default=25); s.add_argument("--language"); s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("add"); s.add_argument("repos", nargs="+"); s.set_defaults(fn=cmd_add)
    s = sub.add_parser("list"); s.add_argument("--period"); s.set_defaults(fn=cmd_list)
    s = sub.add_parser("build"); s.add_argument("--period"); s.add_argument("--max", type=int, default=10)
    s.set_defaults(fn=cmd_build)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
