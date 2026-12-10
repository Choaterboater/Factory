# Software Factory

A small pipeline that finds GitHub repos trending daily/weekly/monthly, keeps them in a
registry, profiles them (stars/day, license, capability tags, models mentioned), shallow-clones
them and records how to build them. Design notes: [PLAN.md](PLAN.md).

## Install

Python 3.9+ and `git` only — no other dependencies.

Run straight from a checkout:

    python factory.py scan
    python factory.py report

Or install the `factory` command. Data files (`registry.json`, `CATALOG.md`, `repos/`) live
wherever `FACTORY_HOME` points; without it they default to next to the script, so set it when
installing:

    pip install .          # or `pip install -e .` while developing
    # Windows:  set FACTORY_HOME=C:\path\to\factory
    # other:    export FACTORY_HOME=/path/to/factory
    factory scan --topics reverse-engineering,mcp
    factory list --period weekly

`GITHUB_TOKEN` is optional: it lifts the search rate limit from 10 to 30 requests/min.

## Commands

| Command | What it does |
|---|---|
| `scan [--period daily\|weekly\|monthly\|all] [--limit N] [--language L] [--topics t1,t2]` | Search GitHub for repos created in the window, most stars first, skipping forks/archived/`.github` bait. `--topics` adds a topic-qualified pass per window so niche tools surface despite mega-repo star counts. |
| `add owner/repo ...` | Add any repo by name. |
| `list [--period P]` | Registry entries, stars first, with capability tags (reverse-engineering, app-building, ai-agent, mcp, skill-pack, cli, devtool, model-provider). |
| `build [--period P] [--max N] [--max-mb MB] [--run] [--timeout-secs S]` | Shallow-clone into `repos/` and record build recipes — recorded by default, never run. With `--run`, execute the recorded build+test on the host (per-repo timeout), then record outcome (ok/failed/timeout), test results and produced artifacts (dist/, build/, target/release, .exe/.jar/.whl/.apk) into the registry. Builds are unvetted code running on your machine; the env gets `CI=1` to avoid interactive hooks. |
| `report [--top N]` | Write `CATALOG.md`: per-window tables plus "Reverse engineering" and "App building" sections sorted by stars/day, with a Models column. |
| `serve [--port 8765]` | Local web dashboard (stdlib `http.server`, no external assets): searchable/filterable table of the whole registry with the same columns as the catalog, plus a guarded "Refresh" button that re-runs scan+report. Prints the URL (e.g. http://127.0.0.1:8765) and honors `FACTORY_HOME`. |

## Automation

`.github/workflows/factory.yml` runs the tests, scans, writes the catalog and commits
`registry.json` + `CATALOG.md` every day.