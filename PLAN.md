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
3. Sends it down the assembly line in `pipeline.json`, one role per step, all working in `apps/<name>/`:

   | Role | Does | Writes |
   |---|---|---|
   | Researcher | Reads what people said about the topic in the last 30 days (collected by `research.py`, below): who wants it, pain points, requests, rival apps | `RESEARCH.md` |
   | Reverse engineer | Trending-repo jobs only: clones the repo into `ref/` and maps how it works, what's weak, and whether its license lets us copy code | `REVERSE.md` |
   | Planner | Turns the idea or repo into a spec with numbered acceptance criteria, based on the research and the reverse engineering | `SPEC.md` |
   | Builder | Builds the app to the spec | the code, `README.md` |
   | Tester | Tests it against the spec without touching the app's code; PASS or FAIL | `TESTS.md` |
   | Reviewer | Reviews the code for bugs, security holes and skipped features; PASS or FAIL | `REVIEW.md` |
   | Security | Hunts the code for exploitable bugs (injection, XSS, IDOR, SSRF, secrets, weak crypto…), using the claude-bughunter skills when installed; medium+ findings fail the app. PASS or FAIL | `SECURITY.md` |
   | Fixer | Fixes what the tester, reviewer and security hunter found; then they check again, up to `rounds` times (default 3) | the fixes, `FIXES.md` |
   | Shipper | Once the app passes, makes the README accurate and cleans up | `README.md` |

   The researcher and reverse engineer help but aren't required: if no tool can finish them, the line goes on.

4. Each role is done by an AI coding tool from `harnesses.json`: Claude Code, Codex, Gemini CLI, Qwen Code, Aider, OpenCode, Goose, Cursor Agent, or the Claude managed agent (`agent.py`, builder only). A role can name its tool and model; with none named, ready tools take turns between jobs. If a tool crashes, times out or writes no result, the next ready tool takes over that step. Tools that aren't installed are skipped.
5. A job passes when the tester and reviewer both say PASS (with both switched off: when the build finishes). Each step's log goes to `logs/<name>/`, outside the app, so the checkers judge the app and not the builder's account of it.
6. Records every step in `builds.json` and a summary in `BUILDS.md`.

- `python3 loop.py` runs forever; `--once`, `--max-jobs N`, `--harness NAME` (every role uses only that tool), `--timeout` (for roles without their own), `--pause`, `--rescan-hours`, `--list`.
- **Safety:** the tools run with their permission checks off, on whatever machine runs the loop. Run it in a container or VM with nothing you'd mind losing. Repo descriptions go into prompts marked as untrusted data, but an unattended agent can still be misled by a hostile repo.
- **Accounts:** each tool needs its own login or API key; the loop does not manage them.

## Research (`research.py`)

Before the researcher runs, the loop collects the last N days (default 30) of discussion about the job's topic into `apps/<name>/research/`, one markdown file per source plus `SOURCES.md`:

| Source | What it gets | Key |
|---|---|---|
| Reddit | Posts and the top comments of the busiest threads | none |
| Hacker News | Stories and comments (Algolia search) | none |
| X | Recent posts; X's search reaches back 7 days at most | `X_BEARER_TOKEN` |
| Firecrawl | Web search for the topic and for "<topic> alternatives", pages as text | `FIRECRAWL_API_KEY` |
| GitHub | Similar repos, and for repo jobs the original's recent issues and pull requests | `GITHUB_TOKEN` optional |
| Stack Overflow | Questions on the topic | none |
| Bluesky | Posts | none |

A source without its key is skipped, and one that fails (down, rate-limited) is noted while the rest still run. Set keys as environment variables where `gui.py` / `loop.py` run; they are never written to files. Everything collected is marked as untrusted internet content, and the researcher is told to use it as evidence only. Run it by hand with `python3 research.py "notes app" --days 30`.

## Security bug hunt

The **security** role is a code audit of the app the factory just built — our own code, authorized and defensive; it never touches live or external systems. It is strongest with the **claude-bughunter** plugin (MIT, by Sachin Sharma, https://github.com/elementalsouls/Claude-BugHunter), whose 85 skills auto-load by topic in Claude Code and cover the common vulnerability classes. Install it once in the tool that staffs this role:

```text
/plugin marketplace add elementalsouls/Claude-BugHunter
/plugin install claude-bughunter@elementalsouls
```

Without the plugin the role still runs from the tool's own knowledge. Findings rated medium or above fail the app, so the fixer has to resolve them before it ships. Switch the role off in the panel if you only want the reviewer's lighter security pass.

## Publish to GitHub (`github.py`)

Off by default. When switched on (in the panel, or `"publish": {"enabled": true, "owner": "you"}` in `pipeline.json`), the loop publishes each finished job: it commits and pushes the app to its own GitHub repo named `app-<slug>` under your owner, then files a GitHub issue for every tester, reviewer and security finding, deduplicated by title (so a finding repeated across fix rounds is filed once; findings the fixer later resolved are still filed, since each round's report is kept). It needs the `gh` CLI signed in to an account that may create repos, and runs on the machine that runs the loop. Repos are private unless you clear that. Run it by hand on a built app with `python3 github.py apps/<name> --owner you`.

Warning: with this on, an autonomous run creates one repo and many issues per app. Leave it off unless you want that.

## Control panel (`gui.py`)

`python3 gui.py`, then open http://127.0.0.1:8765. A sidebar holds the loop controls; five views hold the rest:

- **Sidebar:** Start / Stop the loop, which tools it may use (as set in the pipeline, or only one), an optional job limit, and the job, role and tool at work now.
- **Overview:** pass rate, a timeline with one lane per role and one block per step (green done or passed, red found problems, grey tool failed, striped blue running), and the live log. Scan GitHub from here.
- **Pipeline:** the assembly line. Research sources (on/off, key status) and how many days to look back sit under it. For each role: on/off (the builder stays on), which tool does it, its model, time limit, record and the instructions it is given, which you can edit; plus the number of fix rounds. Below it, the tools: on/off and the order they step in as backups. Saved to `pipeline.json` and `harnesses.json`; applies from the next job.
- **Builds:** every finished job, filterable by result, with the path it took ("planned by claude-code, built by codex, tests failed, fixed by codex, tests passed, review passed, shipped by codex"), time taken and folder.
- **Trending:** repos by stars per day, filterable by day, week or month; Queue adds one to the ideas list.
- **Ideas:** edit the ideas list.

Design: an Operate surface (built with the impeccable skill's rules). Navy rail, one sans (Red Hat Text) at a fixed scale, dense tables, colour only for running, pass and fail, light and dark with the system. The assembly-line timeline is the one signature element.

It listens on this computer only, and rejects requests from other sites. Quitting it stops the loop.
