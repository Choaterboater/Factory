#!/usr/bin/env python3
"""Software factory: find trending GitHub repos (daily/weekly/monthly), keep them in a registry,
profile them, clone them and build them. See PLAN.md.

  python3 factory.py scan [--period daily|weekly|monthly|all] [--limit 25] [--language python]
  python3 factory.py add owner/repo [owner/repo ...]
  python3 factory.py list [--period weekly]
  python3 factory.py build [--period daily] [--max 10] [--max-mb 500] [--timeout 600] [--no-run]
                                                         # clone into repos/, detect the build system, run the build
  python3 factory.py report [--top 25]                   # write CATALOG.md
"""
import argparse, datetime as dt, json, os, re, shutil, signal, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REGISTRY = HERE / "registry.json"
REPOS = HERE / "repos"
PERIODS = {"daily": 1, "weekly": 7, "monthly": 30}
API = "https://api.github.com"
CATALOG = HERE / "CATALOG.md"
SPAM = re.compile(r"cheat|trainer|crack|keygen|aimbot|wallhack|injector|executor|free[- ]download", re.I)
# (marker file, system, build command, test command); first match wins, so more specific systems come first.
RECIPES = [
    ("Cargo.toml", "cargo", "cargo build --release", "cargo test"),
    ("go.mod", "go", "go build ./...", "go test ./..."),
    ("package.json", "node", None, None),  # commands come from package.json, see recipe()
    ("pyproject.toml", "python", "pip install -e .", "pytest"),
    ("setup.py", "python", "pip install -e .", "pytest"),
    ("requirements.txt", "python", "pip install -r requirements.txt", "pytest"),
    ("Package.swift", "swift", "swift build", "swift test"),
    ("gradlew", "gradle", "./gradlew build", "./gradlew test"),
    ("pom.xml", "maven", "mvn package", "mvn test"),
    ("CMakeLists.txt", "cmake", "cmake -B build && cmake --build build", "ctest --test-dir build"),
    ("Makefile", "make", "make", "make test"),
    ("*.sln", "dotnet", "dotnet build", "dotnet test"),
    ("*.csproj", "dotnet", "dotnet build", "dotnet test"),
    ("Dockerfile", "docker", "docker build -t app .", ""),
]
NODE_LOCKS = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun"}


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
    # shortcut: drops common star-farmed bait (".github" download pages, cheats, cracks); other spam gets through.
    return [r for r in items if not r["fork"] and not r["archived"] and r["name"] != ".github"
            and not SPAM.search(f"{r['name']} {r.get('description') or ''}")]


def slug(text):
    """Folder-safe name: lowercase letters, digits and dashes, at most 40 characters."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "app"


def load():
    return json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}


def save(reg):
    REGISTRY.write_text(json.dumps(reg, indent=2, sort_keys=True) + "\n")


def merge(reg, repo, period, now):
    """Add or refresh one GitHub API repo object in the registry, tagged with how it was found."""
    entry = reg.setdefault(repo["full_name"], {"first_seen": now, "periods": []})
    age_days = (dt.datetime.fromisoformat(now) - dt.datetime.fromisoformat(repo["created_at"])).total_seconds() / 86400
    entry.update(url=repo["html_url"], clone_url=repo["clone_url"], description=repo.get("description") or "",
                 language=repo.get("language") or "", stars=repo["stargazers_count"], last_seen=now,
                 license=(repo.get("license") or {}).get("spdx_id") or "", topics=repo.get("topics") or [],
                 created_at=repo["created_at"], pushed_at=repo.get("pushed_at") or "",
                 size_mb=round(repo.get("size", 0) / 1024),  # GitHub reports KB; it undercounts LFS
                 stars_per_day=round(repo["stargazers_count"] / max(age_days, 1), 1))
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


def recipe(path):
    """Detect a cloned repo's build system from its root files. Returns {system, build, test}."""
    for marker, system, build, test in RECIPES:
        if not any(path.glob(marker)):
            continue
        if system == "node":
            pm = next((v for k, v in NODE_LOCKS.items() if (path / k).exists()), "npm")
            try:
                scripts = json.loads((path / "package.json").read_text()).get("scripts") or {}
            except (ValueError, OSError):
                scripts = {}
            build = f"{pm} install" + (f" && {pm} run build" if "build" in scripts else "")
            test = f"{pm} test" if "test" in scripts else ""
        return {"system": system, "build": build, "test": test}
    return {"system": "none", "build": "", "test": ""}


def run_build(dest, r, timeout):
    """Run a recipe's build command in its clone; log to repos/<name>.build.log. Returns {status, seconds, log}."""
    tool = r["build"].split()[0]
    if not tool.startswith("./") and not shutil.which(tool):
        return {"status": "no-toolchain", "seconds": 0, "log": f"{tool} is not installed"}
    log, t = dest.with_name(dest.name + ".build.log"), time.time()
    status = run_logged(r["build"], dest, log, timeout)
    return {"status": status, "seconds": round(time.time() - t), "log": str(log.relative_to(HERE))}


def run_logged(cmd, cwd, log, timeout):
    """Run cmd (a shell string, or an argv list) in cwd, output to log. Returns "ok", "failed" or "timeout"."""
    with open(log, "w") as f:
        proc = subprocess.Popen(cmd, shell=isinstance(cmd, str), cwd=cwd, stdout=f, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            return "ok" if proc.wait(timeout=timeout) == 0 else "failed"
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)  # the whole group: npm/cargo/agents leave child processes behind
            proc.wait()
            return "timeout"


def cmd_build(a):
    REPOS.mkdir(exist_ok=True)
    reg = load()
    for name, e in selected(reg, a.period)[: a.max]:
        dest = REPOS / name.replace("/", "__")
        if not dest.exists() and e.get("size_mb", 0) > a.max_mb:
            print(f"skip   {name} ({e['size_mb']} MB > --max-mb {a.max_mb})")
            continue
        if not dest.exists() and subprocess.run(["git", "clone", "--depth", "1", "--quiet", e["clone_url"], str(dest)]).returncode:
            print(f"FAILED {name}")
            continue
        e["recipe"] = recipe(dest)
        if e["recipe"]["build"] and not a.no_run:
            print(f"build  {name:<45} [{e['recipe']['system']}] {e['recipe']['build']}", flush=True)
            e["build_result"] = run_build(dest, e["recipe"], a.timeout)
            print(f"       -> {e['build_result']['status']} in {e['build_result']['seconds']}s  {e['build_result']['log']}")
        else:
            print(f"ready  {name:<45} [{e['recipe']['system']}] {e['recipe']['build'] or 'nothing to build'}")
        save(reg)  # save as we go so an interrupted run keeps its results


def in_window(e, period, today):
    """Still trending for this window: found in it and created within it (old tags age out)."""
    created = dt.date.fromisoformat(e.get("created_at", "1970-01-01")[:10])
    return period in e["periods"] and (period == "manual" or created >= today - dt.timedelta(days=PERIODS[period]))


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")[:80]


def report(reg, top, today):
    out = [f"# Software Factory catalog\n\nUpdated {today.isoformat()} · {len(reg)} repos in the registry · "
           "sorted by stars per day\n"]
    for p in [*PERIODS, "manual"]:
        rows = sorted(((k, v) for k, v in reg.items() if in_window(v, p, today)), key=lambda kv: -kv[1].get("stars_per_day", 0))
        if not rows:
            continue
        out += [f"\n## {p.capitalize()}\n", "| # | Repo | ★ | ★/day | Language | License | Build | Result | Description |",
                "|---:|---|---:|---:|---|---|---|---|---|"]
        for i, (name, e) in enumerate(rows[:top], 1):
            r = e.get("recipe") or {}
            build = f"`{cell(r['build'])}`" if r.get("build") else r.get("system", "not cloned")
            res = (e.get("build_result") or {}).get("status", "")
            out.append(f"| {i} | [{name}]({e['url']}) | {e['stars']} | {e.get('stars_per_day', '')} | {cell(e['language'])} "
                       f"| {cell(e.get('license', ''))} | {build} | {res} | {cell(e['description'])} |")
    return "\n".join(out) + "\n"


def cmd_report(a):
    CATALOG.write_text(report(load(), a.top, dt.date.today()))
    print(f"wrote {CATALOG}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan"); s.add_argument("--period", choices=[*PERIODS, "all"], default="all")
    s.add_argument("--limit", type=int, default=25); s.add_argument("--language"); s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("add"); s.add_argument("repos", nargs="+"); s.set_defaults(fn=cmd_add)
    s = sub.add_parser("list"); s.add_argument("--period"); s.set_defaults(fn=cmd_list)
    s = sub.add_parser("build"); s.add_argument("--period"); s.add_argument("--max", type=int, default=10)
    s.add_argument("--max-mb", type=int, default=500)
    s.add_argument("--timeout", type=int, default=600, help="seconds per build")
    s.add_argument("--no-run", action="store_true", help="clone and detect only, do not build")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("report"); s.add_argument("--top", type=int, default=25); s.set_defaults(fn=cmd_report)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
