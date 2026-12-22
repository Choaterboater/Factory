PASS

# Gates

## install: `python -c "import sys; assert sys.version_info >= (3, 11), sys.version"` -> exit 0 (0.3s)
```

```

## build: `cd ../../.. && python factory.py sync --help` -> exit 0 (0.8s)
```
usage: factory sync [-h] [--dry-run] [--no-pull] [--from FILE] [--push]

options:
  -h, --help   show this help message and exit
  --dry-run    print the report; write nothing, leave git state alone
  --no-pull    merge-only: no fetch, no fast-forward (remote side =
               origin/main as already fetched)
  --from FILE  merge this registry file instead of origin/main (no git)
  --push       commit only registry.json and push main (never forced)
```

## test: `cd ../../.. && python -m unittest discover -s tests` -> exit 0 (103.9s)
```
3:48,495 INFO [sentinel] #1 Sentinel learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-22 07:43:48,513 INFO [sentinel] #5 Task #5 step queued: reviewer: MCP server that returns the weather
2026-12-22 07:43:48,514 INFO [sentinel] #1 Sentinel started reviewer
2026-12-22 07:43:48,524 INFO [sentinel] #1 Sentinel finished reviewer: FAIL (0.0s)
2026-12-22 07:43:48,547 INFO [patch] #6 Task #6 step queued: fixer: MCP server that returns the weather
2026-12-22 07:43:48,548 INFO [patch] #1 Patch started fixer
2026-12-22 07:43:48,576 INFO [patch] #1 Patch finished fixer: ok (0.0s)
2026-12-22 07:43:48,607 INFO [patch] #1 Patch learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-22 07:43:48,611 INFO [sentinel] #7 Task #7 step queued: tester: MCP server that returns the weather
2026-12-22 07:43:48,612 INFO [sentinel] #1 Sentinel started tester
2026-12-22 07:43:48,636 INFO [sentinel] #1 Sentinel finished tester: PASS (0.0s)
2026-12-22 07:43:48,642 INFO [sentinel] #8 Task #8 step queued: reviewer: MCP server that returns the weather
2026-12-22 07:43:48,643 INFO [sentinel] #1 Sentinel started reviewer
2026-12-22 07:43:48,690 INFO [sentinel] #1 Sentinel finished reviewer: PASS (0.0s)
2026-12-22 07:43:48,694 INFO [herald] #9 Task #9 step queued: shipper: MCP server that returns the weather
2026-12-22 07:43:48,695 INFO [herald] #1 Herald started shipper
2026-12-22 07:43:48,729 INFO [herald] #1 Herald finished shipper: ok (0.0s)
2026-12-22 07:43:48,736 INFO [herald] #1 Herald learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-22 07:43:48,738 INFO [herald] #1 Shipped projects/acme/mcp-weather: https://github.com/Choaterboater/Factory/pull/4242
2026-12-22 07:43:48,750 INFO #1 Job PASS: MCP server that returns the weather
2026-12-22 07:43:49,060 INFO #1 Shipped projects/acme/mcp-weather: https://x/pull/7
2026-12-22 07:43:49,243 INFO #1 Task #1 requeued: retrying build #1
.2026-12-22 07:43:49,577 INFO [atlas] #1 Task #1 goal queued: CLI that renames photos
2026-12-22 07:43:49,578 INFO #1 new goal #1: CLI that renames photos
2026-12-22 07:43:49,617 INFO [herald] #2 Task #2 task queued: Write docs
2026-12-22 07:43:49,618 INFO #2 new task #2: Write docs
2026-12-22 07:43:49,710 INFO #2 Task #2 cancelled
2026-12-22 07:43:49,776 INFO Paused all agents (dashboard)
2026-12-22 07:43:49,864 INFO Resumed all agents (dashboard)
2026-12-22 07:43:49,952 INFO [nova] Nova joined the factory
2026-12-22 07:43:50,000 INFO [nova] Nova was edited
2026-12-22 07:43:50,920 INFO [nova-prime] Nova Prime was edited
2026-12-22 07:43:51,833 INFO [nova-prime] #3 Task #3 task queued: Load the CSVs
2026-12-22 07:43:51,956 INFO [atlas] #4 Task #4 goal queued: Invoice reminder bot
2026-12-22 07:43:51,958 INFO [atlas] #4 Atlas turned idea #1 into goal #4
.
----------------------------------------------------------------------
Ran 181 tests in 99.115s

OK (skipped=1)
```

