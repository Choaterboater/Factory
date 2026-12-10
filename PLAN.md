# Software Factory: plan

Goal: a pipeline that finds GitHub repos trending daily, weekly and monthly, adds them to a registry,
sizes each one up, and gets them ready to build. It runs every day without anyone starting it.

## Pipeline

| Stage | Command | What it does | Status |
|---|---|---|---|
| 1. Discover | `scan` | Search GitHub for repos created in the last 1/7/30 days, most stars first. Skip forks, archived repos and `.github` bait repos. Optional `--topics t1,t2` adds a topic-qualified pass per window so niche RE/agent tools surface despite mega-repo star counts. | done (v4) |
| 2. Intake | `add` | Add any repo by name. | done (v1) |
| 3. Profile | `scan` / `add` | Record license, topics, created/pushed dates, and **stars per day** (how fast it is growing). | done (v2) |
| 3b. Tag | `scan` / `add` | Derive **capability tags** (reverse-engineering, app-building, ai-agent, mcp, skill-pack, cli, devtool, model-provider) from topics + description via word-boundary keyword matching with hyphen/underscore normalization, and record **model/agent names** mentioned in the description. | done (v4) |
| 4. Fetch | `build` | Shallow-clone into `repos/`. | done (v1) |
| 5. Recipe | `build` | Find the build system in the clone (Cargo, npm, Go, Python, Make, CMake, Docker…) and save its build and test commands to the registry. Also detects agent-ecosystem markers (SKILL.md / .claude/skills → `skill-pack`, .mcp.json → `mcp-server`). With `--run`, execute build → test (only after a successful build) with a per-repo timeout, and record the outcome, test results and produced artifacts (largest first, up to 5) as `build_result`. | done (v2) |
| 6. Catalog | `report` | Write `CATALOG.md`: the top repos for each window, fastest-growing first, with language, license, capability tags, models mentioned and build recipe; plus "Reverse engineering" and "App building" sections sorted by stars/day so new niche tools surface despite mega-repo star counts. | done (v4) |
| 7. Automate | GitHub Actions | Every day: scan, write the catalog, commit `registry.json` and `CATALOG.md`. | done (v2) |
| 8. View | `serve` | Local web dashboard (`http.server`, zero dependencies): server-rendered registry table with text search, capability filter and stars/stars-per-day sorting, a link to `CATALOG.md`, and a lock-guarded refresh endpoint that re-runs scan+report. | done (v1) |

## Decisions
- **Recipes are recorded by default; `--run` opts into execution.** These are unvetted repos, so the factory writes down how to build each one and a person chooses what to run. `build --run` executes build → test on the host with a timeout and cleaned env (`CI=1`), recording status, durations, log tails and artifacts (the build → verify → ship-artifact loop); the dashboard shows outcome badges, artifacts and log tails.
- **No new dependencies.** Python standard library and `git` only.
- **No extra API calls per repo.** Profile data comes from the search results already fetched, and recipes come from files in the local clone, so a scan stays within GitHub's unauthenticated limits.
- **Capabilities are derived, not curated.** Keyword tags come from topics + description only (no README fetch), kept conservative with word-boundary matching; entries predating tagging simply show no caps until the next scan refreshes them.
- **Capability matching normalizes punctuation.** Topics arrive hyphenated (`reverse-engineering`) while keywords use spaces; both sides are normalized so researched topics tag correctly. The topic-qualified discovery pass (`scan --topics`) is opt-in so the default scan's API cost is unchanged.
- **Spam is filtered conservatively.** Beyond the cheat/crack regex, download-page bait, the generated "…is a portable Windows x64 utility…" family, and keyword-stuffed comma lists (no punctuation, a repeated word or mostly short fragments) are dropped at scan time; the rules were calibrated against the registry so real repos survive.
- **Models are noted, not fetched.** Model/agent names (claude, gemini, gpt-…, opus, …) come from descriptions already in the search results — no README fetch, no extra API calls.

## Not included (add when needed)
- Running builds or tests automatically (needs a sandbox).
- Awesome-list mining (separate future feature).
