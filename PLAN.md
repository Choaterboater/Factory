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

## App agent (`agent.py`)

An AI agent that builds apps. Describe an app; a Claude agent builds and tests it in Anthropic's sandbox, and the code lands in `apps/<name>/`.

| Step | What happens |
|---|---|
| Setup (once) | `agent.py setup` creates the sandbox environment and the agent (Claude Opus 5.5) and saves their ids to `agent.json`. The sandbox can reach package registries and github.com, nothing else. |
| Build | `agent.py build "<description>"` uploads `registry.json` as the agent's catalog of trending repos, then gives it the task with a checklist (rubric) of what done means. |
| Check | A separate grader scores the work against the checklist; the agent fixes what's missing and is checked again, up to `--rounds` times (default 5). |
| Deliver | The app (`app.tar.gz`, unpacked into `apps/<name>/app/`) and a README with run and test commands are downloaded. |

- **Cost cap:** each build stops at `--budget` US dollars (default 10).
- **Approvals:** sandbox actions the safety policy can't decide are asked at the terminal; with no one there they're denied.
- **Credentials:** `ant auth login`, or set `ANTHROPIC_API_KEY`.

## Autonomous loop (`loop.py`)

Runs without stopping and with no human in the loop. Each round:

1. Rescans GitHub (every 6 hours by default, the top 100 repos for each window).
2. Takes the next job: ideas from `ideas.txt` first, then trending repos, fastest-growing first.
3. Hands it to an AI coding tool from `harnesses.json`: Claude Code, Codex, Gemini CLI, Qwen Code, Aider, OpenCode, Goose, Cursor Agent, or the Claude managed agent (`agent.py`). Tools that aren't installed are skipped. Tools take turns from job to job; if one fails, the next one tries.
4. The tool builds the app in `apps/<name>/`, runs its tests, and writes `STATUS.md` (PASS or FAIL). A job passes only if the tool exits cleanly and reports PASS.
5. Records the result in `builds.json` and `BUILDS.md`.

- `python3 loop.py` runs forever; `--once`, `--max-jobs N`, `--harness NAME`, `--timeout`, `--pause`, `--rescan-hours`, `--list`.
- **Safety:** the tools run with their permission checks off, on whatever machine runs the loop. Run it in a container or VM with nothing you'd mind losing. Repo descriptions go into prompts marked as untrusted data, but an unattended agent can still be misled by a hostile repo.
- **Accounts:** each tool needs its own login or API key; the loop does not manage them.

## Control panel (`gui.py`)

`python3 gui.py`, then open http://127.0.0.1:8765. A sidebar holds the loop controls; five views hold the rest:

- **Sidebar:** Start / Stop the loop, which agents it may use (all ready agents taking turns, or one), an optional job limit, and what it is working on now.
- **Overview:** pass rate, a timeline with one lane per agent and one block per attempt (green passed, red failed, striped blue running), and the live log. Scan GitHub from here.
- **Agents:** controls each agent: on/off, order (first in line tries first, the next takes over on failure), model, time limit, and its pass record. Saved to `harnesses.json`; applies from the next job.
- **Builds:** every finished job, filterable by result, with each attempt ("codex failed, then claude-code passed"), time taken and folder.
- **Trending:** repos by stars per day, filterable by day, week or month; Queue adds one to the ideas list.
- **Ideas:** edit the ideas list.

Design: an Operate surface (built with the impeccable skill's rules). Navy rail, one sans (Red Hat Text) at a fixed scale, dense tables, colour only for running, pass and fail, light and dark with the system. The agent timeline is the one signature element.

It listens on this computer only, and rejects requests from other sites. Quitting it stops the loop.
