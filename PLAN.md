# Software Factory: plan

Goal: a pipeline that finds GitHub repos trending daily, weekly and monthly, adds them to a registry,
sizes each one up, and builds them. 

## Pipeline

| Stage | Command | What it does | Status |
|---|---|---|---|
| 1. Discover | `scan` | Search GitHub for repos created in the last 1/7/30 days, most stars first. Skip forks, archived repos and `.github` bait repos. | done (v1) |
| 2. Intake | `add` | Add any repo by name. | done (v1) |
| 3. Profile | `scan` / `add` | Record license, topics, created/pushed dates, and **stars per day** (how fast it is growing). | done (v2) |
| 4. Fetch | `build` | Shallow-clone into `repos/`. | done (v1) |
| 5. Recipe | `build` | Find the build system in the clone (Cargo, npm, Go, Python, Make, CMake, Docker…) and save its build and test commands to the registry. | done (v2) |
| 6. Catalog | `report` | Write `CATALOG.md`: the top repos for each window, fastest-growing first, with language, license and build recipe. | done (v2) |

## Decisions
- **`build` runs untrusted code.** It runs each repo's build (npm scripts, build.rs, Makefiles) with a per-repo timeout and log. Run it in a throwaway machine or container.
- **No new dependencies.** Python standard library and `git` only.
- **No extra API calls per repo.** Profile data comes from the search results already fetched, and recipes come from files in the local clone, so a scan stays within GitHub's unauthenticated limits.

## Not included (add when needed)
- Running tests (recipes record the test command; `build` does not run it).
- A web dashboard (`CATALOG.md` renders on GitHub).
- Better spam detection than the `.github`/fork/archived/keyword filter (keyword-stuffed "portable"/"webui" bait still gets through).
