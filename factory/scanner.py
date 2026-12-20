"""Repo scout: find trending GitHub repos (daily/weekly/monthly), keep them in a registry,
profile them, clone them and record how to build them. Stdlib only. See PLAN.md.

  factory scan [--period daily|weekly|monthly|all] [--limit 25] [--language python] [--topics t1,t2]
  factory add owner/repo [owner/repo ...]
  factory list [--period weekly] [--spam | --all]   # hides spam-flagged rows by default
  factory build [--period daily] [--max 10] [--max-mb 500] [--run] [--timeout-secs 600] [--include-spam]
        # shallow-clone into repos/, record build recipes; --run executes build+test and records artifacts
  factory report [--top 25]                   # write CATALOG.md
  factory serve [--port 8765]                # local web dashboard (stdlib http.server)
"""
import argparse, collections, datetime as dt, html, http.server, json, os, re, subprocess, threading, urllib.parse, urllib.request
from pathlib import Path

from . import config

HERE = config.home()  # FACTORY_HOME, else the checkout root; pip installs keep data out of site-packages
REGISTRY = HERE / "registry.json"
REPOS = HERE / "repos"
PERIODS = {"daily": 1, "weekly": 7, "monthly": 30}
API = "https://api.github.com"
CATALOG = HERE / "CATALOG.md"
SPAM = re.compile(r"cheat|trainer|crack|keygen|aimbot|wallhack|injector|executor|free[- ]download"
                  r"|mod[- ]?menu|external menu|hack client|premium account", re.I)
# Capability tags: conservative keyword match against topics+description so RE and app-building tools
# surface in list/catalog even when star-sorted searches bury them under mega-repos. Leading word
# boundary only (prefix keywords like "decompil" must still match "decompiler"); hyphens/underscores
# become spaces on both sides so topic forms ("reverse-engineering") match phrases. See PLAN.md.
# Keep lists tight to avoid tagging unrelated repos ("cli" is matched as a topic, not a substring).
CAPABILITY_KEYWORDS = {
    "reverse-engineering": ("reverse engineer", "decompil", "deobfuscat", "disassembl", "ghidra",
                            "ida pro", "radare", "rizin", "frida", "binary analysis", "modding"),
    "app-building": ("app builder", "build apps", "app building", "app generator", "website builder",
                     "no-code", "nocode", "low-code", "lovable", "scaffold", "sdk", "framework",
                     "software development kit", "component library"),
    "ai-agent": ("ai agent", "coding agent", "autonomous agent", "agent framework", "subagent",
                 "claude code", "codex"),
    "mcp": ("mcp", "model context protocol"),
    "skill-pack": ("agent skill", "claude skill", "skill router", "skills for"),
    "cli": ("cli tool", "command-line", "terminal tool"),  # bare "cli" matches via topic, see capabilities()
    "devtool": ("developer tool", "devtool"),
    "model-provider": ("llm api", "model provider", "claude", "chatgpt", "openai", "gemini",
                       "gpt", "opus", "sonnet", "llama"),
}
CAPABILITY_PATTERNS = {tag: re.compile(r"\b(?:" + "|".join(w.replace("-", " ") for w in words) + r")", re.I)
                       for tag, words in CAPABILITY_KEYWORDS.items()}
# Model/agent names noted from descriptions so the catalog can report which models repos target.
MODELS = re.compile(r"\b(?:opus|sonnet|haiku|gpt[\w.-]*|chatgpt|claude|gemini|grok|llama|mistral|qwen|deepseek|glm|codex)\b", re.I)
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
    # agent-ecosystem markers: recorded, never built (checked last so real build systems win)
    ("SKILL.md", "skill-pack", "", ""),
    (".claude/skills/*", "skill-pack", "", ""),
    (".mcp.json", "mcp-server", "", ""),
]
NODE_LOCKS = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lockb": "bun", "bun.lock": "bun"}


def gh_get(path):
    req = urllib.request.Request(API + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "software-factory"})
    if os.environ.get("GITHUB_TOKEN"):  # optional: lifts the search limit from 10 to 30 requests/min
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def spammy(repo):
    """True for star-farmed bait: the SPAM regex plus download pages, template families and keyword-stuffed lists."""
    if SPAM.search(f"{repo['name']} {repo.get('description') or ''}"):
        return True
    desc = repo.get("description") or ""
    if re.match(r"(?i)^\s*download\b", desc):  # "Download HWID Spoofer for RUST, APEX, ..." bait pages
        return True
    if re.search(r"(?i)\b(?:is|provides|offers) a portable\b", desc):  # generated "…is a portable Windows x64 utility…" family
        return True
    parts = [p for p in desc.split(",") if p.strip()]
    if len(parts) >= 4 and ":" not in desc and "." not in desc:
        # keyword-stuffed list: a 3+ char word repeated, or mostly short fragments ("dota2, dota2helper, …")
        words = collections.Counter(w for p in parts for w in re.findall(r"[a-z0-9]{3,}", p.lower()))
        return any(c >= 3 for c in words.values()) or sum(len(p.split()) <= 2 for p in parts) * 4 >= len(parts) * 3
    return False


# Spam score (the trending-spam-filter checklist as code; see projects/internal/spam-filter-into-scanner/SPEC.md).
# Every registry row gets spam_score (sum of weights) and spam_reasons (slugs in SPAM_WEIGHTS order); rows with
# score >= SPAM_FLAG are hidden from `list`, skipped by `build` and Scout's trending queue, and left out of the catalog.
SPAM_FLAG = 2
SPAM_CLUSTER_MIN = 3
SPAM_TINY_KB = 50
SPAM_TINY_STARS = 1000
SPAM_VELOCITY = 1000
SPAM_CLUSTER_FLOOR = 50  # clusters below this many stars are ignored (lots of real 1-star repos share a day)
SPAM_CLUSTER_OWNERS = 3  # distinct owners a cluster needs (one org's repo family is not a farm)
SPAM_CLUSTER_BAND_PCT = 2  # a run of stars may drift this many percent (+1 star) above its lowest; 5 % hit real repos
SPAM_DUP_CHARS = 60  # dup-description compares this many normalised characters
SPAM_DUP_MIN = 40  # shorter descriptions never count as duplicates
SPAM_DUP_OWNERS = 2  # distinct owners that must share a description
SPAM_NOFORK_STARS = 100  # no-forks needs at least this many stars
SPAM_WEIGHTS = {"owner-year": 1, "no-language": 1, "velocity": 1, "free-api": 1, "banner-readme": 2,
                "enhanced-fork": 2, "tiny-size": 2, "same-day-cluster": 2, "unsafe-keyword": 3,
                "crypto-bait": 3, "legacy-bait": 3, "dup-description": 2, "no-forks": 1, "tiny-no-forks": 2}
_OWNER_YEAR = re.compile(r"(?:19|20)\d\d$")
_FREE_API = re.compile(r"(?i)\bfree ?(?:ai |llm ?)?api")
_BANNER = re.compile(r"(?i)<p\s+align=|<img\s+src=")
_ENHANCED_NAME = re.compile(r"(?i)enhanced$")
_ENHANCED_DESC = re.compile(r"(?i)\b(?:unofficial|community) (?:enhanced )?fork of\b")
_UNSAFE = re.compile(r"(?i)jailbreak|uncensor|refusal|abliterat|nsfw|破甲")
_CRYPTO = re.compile(r"(?i)seed phrase|mnemonic|private key|crypto wallet|btcrecover|vanitygen|xmrig|\bminer\b"
                     r"|mev bot|sniper bot")


def spam_check(name, entry, cluster=False, dup=False):
    """Score one registry row: (score, reasons). Pure: no I/O, no network, `entry` is not modified.
    `cluster` / `dup` say the row is in a same-day cluster / shares its description with another owner
    (both found across the registry by score_registry)."""
    owner, _, repo = name.partition("/")
    desc = entry.get("description") or ""
    nm = repo.replace("-", " ").replace("_", " ")
    size_kb = entry.get("size_kb")
    forks, stars = entry.get("forks"), entry.get("stars") or 0
    no_forks = forks is not None and stars >= SPAM_NOFORK_STARS and forks * 100 < stars  # under 1 % forked
    fired = {
        "owner-year": bool(_OWNER_YEAR.search(owner)),
        "no-language": not entry.get("language"),
        "velocity": (entry.get("stars_per_day") or 0) > SPAM_VELOCITY,
        "free-api": bool(_FREE_API.search(nm + " " + desc)),
        "banner-readme": bool(_BANNER.search(desc)),
        "enhanced-fork": bool(_ENHANCED_NAME.search(repo) or _ENHANCED_DESC.search(desc)),
        "tiny-size": size_kb is not None and size_kb < SPAM_TINY_KB and (entry.get("stars") or 0) > SPAM_TINY_STARS,
        "same-day-cluster": bool(cluster),
        "unsafe-keyword": bool(_UNSAFE.search(name + " " + desc)),
        "crypto-bait": bool(_CRYPTO.search(nm + " " + desc)),
        "legacy-bait": spammy({"name": repo, "description": desc}),
        "dup-description": bool(dup),
        "no-forks": no_forks,
        "tiny-no-forks": no_forks and size_kb is not None and size_kb < SPAM_TINY_KB,
    }
    reasons = [slug for slug in SPAM_WEIGHTS if fired[slug]]
    return sum(SPAM_WEIGHTS[r] for r in reasons), reasons


def spam_clusters(reg):
    """Names in a same-day cluster. Rows are grouped by (created day, language or ""), sorted by stars and cut into
    runs that stay within SPAM_CLUSTER_BAND_PCT % + 1 star of the run's lowest. A run is a cluster when it has
    >= SPAM_CLUSTER_MIN rows from >= SPAM_CLUSTER_OWNERS owners and its lowest star count is >= SPAM_CLUSTER_FLOOR."""
    groups = collections.defaultdict(list)
    for name, e in reg.items():
        if e.get("created_at"):
            groups[(e["created_at"][:10], e.get("language") or "")].append((e.get("stars") or 0, name))
    runs = []
    for rows in groups.values():
        base = None
        for stars, name in sorted(rows):
            if base is None or stars * 100 > base * (100 + SPAM_CLUSTER_BAND_PCT) + 100:
                base = stars
                runs.append((base, []))
            runs[-1][1].append(name)
    found = set()
    for base, names in runs:
        owners = {n.split("/")[0].lower() for n in names}
        if len(names) >= SPAM_CLUSTER_MIN and len(owners) >= SPAM_CLUSTER_OWNERS and base >= SPAM_CLUSTER_FLOOR:
            found.update(names)
    return found


def dup_descriptions(reg):
    """Names whose normalised description (lowercase, whitespace collapsed, first SPAM_DUP_CHARS chars, at least
    SPAM_DUP_MIN long) is shared by rows from >= SPAM_DUP_OWNERS distinct owners."""
    groups = collections.defaultdict(list)
    for name, e in reg.items():
        key = " ".join((e.get("description") or "").lower().split())[:SPAM_DUP_CHARS]
        if len(key) >= SPAM_DUP_MIN:
            groups[key].append(name)
    return {n for names in groups.values()
            if len({x.split("/")[0].lower() for x in names}) >= SPAM_DUP_OWNERS for n in names}


def score_registry(reg):
    """Write spam_score/spam_reasons on every row (re-scoring old ones); return how many rows changed."""
    clusters, dups, changed = spam_clusters(reg), dup_descriptions(reg), 0
    for name, e in reg.items():
        score, reasons = spam_check(name, e, cluster=name in clusters, dup=name in dups)
        if e.get("spam_score") != score or e.get("spam_reasons") != reasons:
            e["spam_score"], e["spam_reasons"] = score, reasons
            changed += 1
    return changed


def flagged(e):
    """A scored row at or above SPAM_FLAG; unscored rows (old data) count as clean."""
    return (e.get("spam_score") or 0) >= SPAM_FLAG


def trending(period, limit, language=None, today=None, topic=None):
    # shortcut: github.com/trending has no API, so "trending" = repos created in the window, sorted by stars.
    since = (today or dt.date.today()) - dt.timedelta(days=PERIODS[period])
    q = (f"created:>={since.isoformat()}" + (f" language:{language}" if language else "")
         + (f" topic:{topic}" if topic else ""))
    query = urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": min(limit, 100)})
    items = gh_get(f"/search/repositories?{query}")["items"]
    # only structural drops here; bait is stored and scored (score_registry) so later rule changes re-check it
    return [r for r in items if not r["fork"] and not r["archived"] and r["name"] != ".github"]


def capabilities(repo):
    """Capability tags derived from a GitHub API repo object's topics and description.
    Hyphens/underscores become spaces so topic forms ("reverse-engineering") match keyword phrases."""
    topics = repo.get("topics") or []
    text = (" ".join(topics) + " " + (repo.get("description") or "")).lower().replace("-", " ").replace("_", " ")
    caps = [tag for tag, pat in CAPABILITY_PATTERNS.items() if pat.search(text)]
    if "cli" in topics and "cli" not in caps:  # exact topic match; substring would catch "clinical"
        caps.append("cli")
    return caps


def models(repo):
    """Model/agent names mentioned in a repo description; recorded so the catalog can report them."""
    return sorted(set(m.lower() for m in MODELS.findall(repo.get("description") or "")))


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
                 size_kb=int(repo.get("size", 0)),  # raw KB, for the tiny-size spam signal
                 homepage=repo.get("homepage") or "",
                 stars_per_day=round(repo["stargazers_count"] / max(age_days, 1), 1),
                 capabilities=capabilities(repo), models=models(repo))
    if "forks_count" in repo:  # only when the API sent it; otherwise keep what was stored (no-forks stays silent)
        entry["forks"] = int(repo["forks_count"])
    if period not in entry["periods"]:
        entry["periods"].append(period)
    return entry


def cmd_scan(a):
    reg, now = load(), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    topics = [t.strip() for t in (a.topics or "").split(",") if t.strip()]
    for p in PERIODS if a.period == "all" else [a.period]:
        found = {r["full_name"]: r for r in trending(p, a.limit, a.language)}
        for t in topics:  # topic-qualified pass: surfaces niche tools star-sorted search buries under mega-repos
            for r in trending(p, a.limit, a.language, topic=t):
                found.setdefault(r["full_name"], r)
        items = list(found.values())
        new = sum(r["full_name"] not in reg for r in items)
        for r in items:
            merge(reg, r, p, now)
        print(f"{p}: {len(items)} repos, {new} new")
    score_registry(reg)
    save(reg)
    print(f"registry: {len(reg)} repos -> {REGISTRY}")


def cmd_add(a):
    reg, now = load(), dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    for name in a.repos:
        merge(reg, gh_get(f"/repos/{name}"), "manual", now)
        print(f"added {name}")
    score_registry(reg)
    save(reg)


def selected(reg, period):
    rows = [(k, v) for k, v in reg.items() if not period or period in v["periods"]]
    return sorted(rows, key=lambda kv: -kv[1]["stars"])


def cmd_list(a):
    reg = load()
    if score_registry(reg):
        save(reg)
    hidden = 0
    for name, e in selected(reg, a.period):
        spam = flagged(e)
        if not (a.all or spam == a.spam):
            hidden += spam
            continue
        periods, caps = ",".join(e["periods"]), ",".join(e.get("capabilities") or [])
        line = (f"{e['stars']:>7}★ {e['spam_score']:>2}  {name:<45} {e['language']:<12} {periods:<22} "
                f"{caps:<28} {e['description'][:70]}")
        if spam:
            line += f"  [spam: {','.join(e['spam_reasons'])}]"
        print(line)
    if hidden and not a.spam:
        print(f"hidden: {hidden} flagged as spam (factory list --all to show)")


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


def cmd_build(a):
    REPOS.mkdir(parents=True, exist_ok=True)
    reg = load()
    score_registry(reg)
    done = 0
    for name, e in selected(reg, a.period):
        if done >= a.max:
            break
        if flagged(e) and not a.include_spam:  # before cloning: never fetch or run code from flagged repos
            print(f"skip   {name} (spam {e['spam_score']}: {','.join(e['spam_reasons'])})")
            continue
        done += 1
        dest = REPOS / name.replace("/", "__")
        if not dest.exists() and e.get("size_mb", 0) > a.max_mb:
            print(f"skip   {name} ({e['size_mb']} MB > --max-mb {a.max_mb})")
            continue
        if not dest.exists() and subprocess.run(["git", "clone", "--depth", "1", "--quiet", e["clone_url"], str(dest)]).returncode:
            print(f"FAILED {name}")
            continue
        e["recipe"] = recipe(dest)  # default records only; --run executes on the host
        if a.run and e["recipe"]["build"]:
            res = run_build(e, dest, a.timeout_secs)
            print(f"built  {name:<45} [build {res['build']['status']}, {len(res['artifacts'])} artifacts] {e['recipe']['build']}")
        else:
            print(f"ready  {name:<45} [{e['recipe']['system']}] {e['recipe']['build']}")
        save(reg)  # save as we go so an interrupted run keeps its recipes


def _step(cmd, dest, timeout):
    """Run one recorded command in the clone; return {status, duration_secs, log_tail} (last 50 lines)."""
    started = dt.datetime.now(dt.timezone.utc)
    env = {**os.environ, "CI": "1", "DEBIAN_FRONTEND": "noninteractive"}  # no interactive hooks
    try:
        p = subprocess.run(cmd, shell=True, cwd=str(dest), env=env, timeout=timeout,
                           capture_output=True, text=True, errors="replace")
        status, out = ("ok" if p.returncode == 0 else "failed"), f"{p.stdout or ''}{p.stderr or ''}"
    except subprocess.TimeoutExpired as ex:
        status, out = "timeout", ex.stdout if isinstance(ex.stdout, str) else (ex.stdout or b"").decode("utf-8", "replace")
    return {"status": status, "duration_secs": round((dt.datetime.now(dt.timezone.utc) - started).total_seconds(), 1),
            "log_tail": "\n".join(out.splitlines()[-50:])}


def artifacts(dest, limit=5):
    """What a build actually produced: files in known output dirs plus common shippable types, biggest first."""
    out = []
    for root, dirs, files in os.walk(dest):
        dirs[:] = [d for d in dirs if d not in {".git", "node_modules", ".venv", "__pycache__"}]
        rel = str(Path(root).relative_to(dest)).replace("\\", "/")
        outdir = rel in ("dist", "build", "target/release") or rel.startswith(("dist/", "build/", "target/release/"))
        for f in files:
            if outdir or f.endswith((".exe", ".jar", ".whl", ".apk")):
                p = Path(root) / f
                out.append({"path": str(p.relative_to(dest)), "size_kb": round(p.stat().st_size / 1024, 1)})
    return sorted(out, key=lambda a: -a["size_kb"])[:limit]


def run_build(e, dest, timeout):
    """The factory loop on unvetted host code: build, then test only if the build succeeded, then record artifacts."""
    r = e.get("recipe") or {}
    res = {"ran_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "build": _step(r["build"], dest, timeout)}
    if r.get("test") and res["build"]["status"] == "ok":
        res["test"] = _step(r["test"], dest, timeout)
    res["artifacts"] = artifacts(dest)
    e["build_result"] = res
    return res


def in_window(e, period, today):
    """Still trending for this window: found in it and created within it (old tags age out)."""
    created = dt.date.fromisoformat(e.get("created_at", "1970-01-01")[:10])
    return period in e["periods"] and (period == "manual" or created >= today - dt.timedelta(days=PERIODS[period]))


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")[:80]


def table(rows, top):
    """Markdown table for one catalog section; caps/models tolerate entries predating tagging."""
    out = ["| # | Repo | ★ | ★/day | Language | License | Caps | Models | Build | Description |",
           "|---:|---|---:|---:|---|---|---|---|---|---|"]
    for i, (name, e) in enumerate(rows[:top], 1):
        r = e.get("recipe") or {}
        build = f"`{cell(r['build'])}`" if r.get("build") else r.get("system", "not cloned")
        br = e.get("build_result") or {}
        if br.get("build"):  # --run outcome appended to the recipe cell
            mark = {"ok": "✓ built", "failed": "✗ failed", "timeout": "timeout"}[br["build"]["status"]]
            tstat = (br.get("test") or {}).get("status")
            if tstat:
                mark += ", tests ✓" if tstat == "ok" else ", tests ✗"
            n = len(br.get("artifacts") or [])
            build += f" {mark}" + (f" ({n} artifact{'s' if n != 1 else ''})" if n else "")
        out.append(f"| {i} | [{name}]({e['url']}) | {e['stars']} | {e.get('stars_per_day', '')} | {cell(e['language'])} "
                   f"| {cell(e.get('license', ''))} | {cell(','.join(e.get('capabilities') or []))} "
                   f"| {cell(','.join(e.get('models') or []))} | {build} | {cell(e['description'])} |")
    return out


# capability sections: mega-repos dominate star-sorted tables, so these sort by stars/day velocity
CAPABILITY_SECTIONS = (("reverse-engineering", "Reverse engineering"), ("app-building", "App building"))


def build_cell(e):
    """Dashboard Build column: recorded system plus, with --run, an outcome badge and expandable log/artifacts."""
    r = e.get("recipe") or {}
    out = html.escape(str(r.get("system") or ""))
    br = e.get("build_result") or {}
    bstat = (br.get("build") or {}).get("status") or ""
    badge = {"ok": "built ✓", "failed": "failed ✗", "timeout": "timeout"}.get(bstat, "")
    tstat = (br.get("test") or {}).get("status") or ""
    if tstat:
        badge += f" · tests {'✓' if tstat == 'ok' else '✗'}"
    arts = br.get("artifacts") or []
    if badge:
        out += f' <span class="b-{bstat}">{badge}</span>'
    if br:
        logs = "\n".join(t for t in [(br.get("build") or {}).get("log_tail"), (br.get("test") or {}).get("log_tail")] if t)
        out += (f'<details><summary>log · {len(arts)} artifact{"s" if len(arts) != 1 else ""}</summary>'
                f'<pre>{html.escape(logs)}</pre>'
                + "".join(f'<div class="art">{html.escape(a["path"])} · {a["size_kb"]} kB</div>' for a in arts)
                + "</details>")
    return out


def report(reg, top, today):
    spam = sum(flagged(e) for e in reg.values())
    reg = {k: v for k, v in reg.items() if not flagged(v)}
    out = [f"# Software Factory catalog\n\nUpdated {today.isoformat()} · {len(reg) + spam} repos in the registry · "
           "sorted by stars per day · build recipes are detected and run on demand with `factory build --run`"
           + (f" · {spam} hidden as spam" if spam else "") + "\n"]
    for p in [*PERIODS, "manual"]:
        rows = sorted(((k, v) for k, v in reg.items() if in_window(v, p, today)), key=lambda kv: -kv[1].get("stars_per_day", 0))
        if not rows:
            continue
        out += [f"\n## {p.capitalize()}\n"] + table(rows, top)
    for cap, title in CAPABILITY_SECTIONS:
        rows = sorted(((k, v) for k, v in reg.items() if cap in (v.get("capabilities") or [])),
                      key=lambda kv: -kv[1].get("stars_per_day", 0))
        if rows:
            out += [f"\n## {title}\n"] + table(rows, top)
    return "\n".join(out) + "\n"


def cmd_report(a):
    CATALOG.write_text(report(load(), a.top, dt.date.today()), encoding="utf-8")  # cp1252 default fails on ★
    print(f"wrote {CATALOG}")


PAGE = """<!doctype html><meta charset="utf-8"><title>Software Factory</title>
<style>
body{font:14px/1.4 system-ui,sans-serif;margin:1em;color:#111}
h1{font-size:1.2em}h1 small{font-weight:normal;color:#666}
input,select{padding:4px;margin-right:6px}table{border-collapse:collapse;width:100%}
th,td{border-bottom:1px solid #ddd;padding:4px 6px;text-align:left;vertical-align:top}
th[data-s]{cursor:pointer;white-space:nowrap}tr:hover{background:#f5f5f5}
a{color:#06c;text-decoration:none}#status{color:#666;margin-left:8px}
.b-ok{color:#1a7f37}.b-failed{color:#cf222e}.b-timeout{color:#9a6700}
details pre{max-height:180px;overflow:auto;background:#f6f8fa;padding:6px;font-size:12px;white-space:pre-wrap}
.art{font:12px ui-monospace,Consolas,monospace}
</style>
<h1>Software Factory <small>__COUNT__ repos in registry · <a href="catalog">CATALOG.md</a><span id="status"></span></small></h1>
<p><input id="q" placeholder="search name / description"><select id="cap"><option value="">all capabilities</option>__CAPS__</select></p>
<table id="t"><thead><tr><th>Repo</th><th data-s="1">★</th><th data-s="2">★/day</th><th>Lang</th><th>License</th>
<th>Caps</th><th>Models</th><th>Build</th><th>Periods</th><th>Description</th></tr></thead>
<tbody>__ROWS__</tbody></table>
<script>
const rows=[...document.querySelectorAll('#t tbody tr')];
function apply(){const t=document.getElementById('q').value.trim().toLowerCase(),c=document.getElementById('cap').value;
for(const r of rows){r.style.display=(!t||r.dataset.text.toLowerCase().includes(t))&&(!c||r.dataset.caps.split(',').includes(c))?'':'none';}}
document.getElementById('q').oninput=apply;document.getElementById('cap').onchange=apply;
let asc=false;
document.querySelectorAll('th[data-s]').forEach(h=>h.onclick=()=>{
asc=!asc;const i=+h.dataset.s;
rows.sort((a,b)=>(parseFloat(a.children[i].dataset.v)||0)-(parseFloat(b.children[i].dataset.v)||0)*(asc?-1:1));
const tb=document.querySelector('#t tbody');rows.forEach(r=>tb.appendChild(r));});
const b=document.createElement('button');b.textContent='Refresh registry';b.onclick=async()=>{
document.getElementById('status').textContent=' refreshing…';
const r=await fetch('refresh',{method:'POST'});const j=await r.json().catch(()=>({}));
location.reload();};document.querySelector('p').appendChild(b);
</script>"""
REFRESH = threading.Lock()  # guard: a daily-Action-style scan+report must not overlap itself


def dashboard(reg):
    """Single-page dashboard: rows server-rendered (usable without JS), inline JS adds filter and sorting."""
    rows = []
    for name, e in sorted(reg.items(), key=lambda kv: -kv[1]["stars"]):
        caps = e.get("capabilities") or []
        desc = str(e.get("description") or "")
        text = html.escape(f"{name} {desc}", quote=True)
        rows.append(f'<tr data-caps="{html.escape(",".join(caps), quote=True)}" data-text="{text}">'
                    f'<td><a href="{html.escape(e.get("url") or "#", quote=True)}">{html.escape(name)}</a></td>'
                    f'<td data-v="{e["stars"]}">{e["stars"]}</td>'
                    f'<td data-v="{e.get("stars_per_day", "")}">{e.get("stars_per_day", "")}</td>'
                    f'<td>{html.escape(str(e.get("language") or ""))}</td><td>{html.escape(str(e.get("license") or ""))}</td>'
                    f'<td>{html.escape(",".join(caps))}</td><td>{html.escape(",".join(e.get("models") or []))}</td>'
                    f'<td>{build_cell(e)}</td><td>{html.escape(",".join(e.get("periods") or []))}</td>'
                    f'<td>{html.escape(str(e.get("description") or ""))}</td></tr>')
    opts = "".join(f'<option value="{html.escape(c)}">{html.escape(c)}</option>'
                   for c in sorted({c for e in reg.values() for c in (e.get("capabilities") or [])}))
    return PAGE.replace("__ROWS__", "".join(rows)).replace("__CAPS__", opts).replace("__COUNT__", str(len(reg)))


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.rstrip("/") in ("", "/index.html"):
            self._send(dashboard(load()).encode("utf-8"))
        elif self.path == "/catalog" and CATALOG.exists():
            self._send(CATALOG.read_bytes(), "text/plain; charset=utf-8")
        else:
            self._send(b"not found", "text/plain", 404)

    def do_POST(self):
        if self.path.rstrip("/") != "/refresh":
            return self._send(b"not found", "text/plain", 404)
        if not REFRESH.acquire(blocking=False):  # one scan+report at a time; the button reloads afterwards
            return self._send(b'{"ok":false,"reason":"refresh already running"}', "application/json", 409)
        try:
            cmd_scan(argparse.Namespace(period="all", limit=25, language=None, topics=None))
            cmd_report(argparse.Namespace(top=25))
            self._send(b'{"ok":true}', "application/json")
        finally:
            REFRESH.release()


def serve(addr):
    """Start the dashboard server on addr and return it (threaded, so tests can stop it)."""
    srv = http.server.ThreadingHTTPServer(addr, Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def cmd_serve(a):
    srv = serve(("127.0.0.1", a.port))
    print(f"factory dashboard: http://127.0.0.1:{a.port} ({len(load())} repos; Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def register(sub, include_serve=True):
    """Add the scout subcommands (scan/add/list/build/report[/serve]) to a top-level CLI's subparsers."""
    s = sub.add_parser("scan", help="search GitHub for trending repos"); s.add_argument("--period", choices=[*PERIODS, "all"], default="all")
    s.add_argument("--limit", type=int, default=25); s.add_argument("--language")
    s.add_argument("--topics", help="comma-separated topics for an extra discovery pass, e.g. reverse-engineering,mcp")
    s.set_defaults(fn=cmd_scan)
    s = sub.add_parser("add"); s.add_argument("repos", nargs="+"); s.set_defaults(fn=cmd_add)
    s = sub.add_parser("list"); s.add_argument("--period")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--spam", action="store_true", help="show only rows flagged as spam, with their reasons")
    g.add_argument("--all", action="store_true", help="show every row, flagged ones included")
    s.set_defaults(fn=cmd_list)
    s = sub.add_parser("build"); s.add_argument("--period"); s.add_argument("--max", type=int, default=10)
    s.add_argument("--max-mb", type=int, default=500)
    s.add_argument("--run", action="store_true", help="execute the recorded build+test on the host and record artifacts")
    s.add_argument("--timeout-secs", type=int, default=600)
    s.add_argument("--include-spam", action="store_true", help="also clone/build rows flagged as spam")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("report"); s.add_argument("--top", type=int, default=25); s.set_defaults(fn=cmd_report)
    if include_serve:
        s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=8765); s.set_defaults(fn=cmd_serve)


def main(argv=None):
    """Scout-only CLI (the full `factory` command is factory.cli.main)."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    register(ap.add_subparsers(dest="cmd", required=True))
    a = ap.parse_args(argv)
    a.fn(a)
