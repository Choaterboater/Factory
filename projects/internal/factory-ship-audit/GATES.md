PASS

# Gates

## test: `cd ../../.. && python -m unittest discover -s tests` -> exit 0 (103.8s)
```
:42,195 INFO [sentinel] #1 Sentinel learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-20 09:04:42,197 INFO [sentinel] #5 Task #5 step queued: reviewer: MCP server that returns the weather
2026-12-20 09:04:42,197 INFO [sentinel] #1 Sentinel started reviewer
2026-12-20 09:04:42,206 INFO [sentinel] #1 Sentinel finished reviewer: FAIL (0.0s)
2026-12-20 09:04:42,211 INFO [patch] #6 Task #6 step queued: fixer: MCP server that returns the weather
2026-12-20 09:04:42,211 INFO [patch] #1 Patch started fixer
2026-12-20 09:04:42,219 INFO [patch] #1 Patch finished fixer: ok (0.0s)
2026-12-20 09:04:42,225 INFO [patch] #1 Patch learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-20 09:04:42,228 INFO [sentinel] #7 Task #7 step queued: tester: MCP server that returns the weather
2026-12-20 09:04:42,229 INFO [sentinel] #1 Sentinel started tester
2026-12-20 09:04:42,238 INFO [sentinel] #1 Sentinel finished tester: PASS (0.0s)
2026-12-20 09:04:42,242 INFO [sentinel] #8 Task #8 step queued: reviewer: MCP server that returns the weather
2026-12-20 09:04:42,243 INFO [sentinel] #1 Sentinel started reviewer
2026-12-20 09:04:42,251 INFO [sentinel] #1 Sentinel finished reviewer: PASS (0.0s)
2026-12-20 09:04:42,254 INFO [herald] #9 Task #9 step queued: shipper: MCP server that returns the weather
2026-12-20 09:04:42,255 INFO [herald] #1 Herald started shipper
2026-12-20 09:04:42,266 INFO [herald] #1 Herald finished shipper: ok (0.0s)
2026-12-20 09:04:42,273 INFO [herald] #1 Herald learned: Scaffold first, then fill in the tool functions | Keep MCP tools small and typed
2026-12-20 09:04:42,277 INFO [herald] #1 Shipped projects/acme/mcp-weather: https://github.com/Choaterboater/Factory/pull/4242
2026-12-20 09:04:42,290 INFO #1 Job PASS: MCP server that returns the weather
2026-12-20 09:04:42,563 INFO #1 Shipped projects/acme/mcp-weather: https://x/pull/7
2026-12-20 09:04:42,613 INFO #1 Task #1 requeued: retrying build #1
.2026-12-20 09:04:42,831 INFO [atlas] #1 Task #1 goal queued: CLI that renames photos
2026-12-20 09:04:42,832 INFO #1 new goal #1: CLI that renames photos
2026-12-20 09:04:42,842 INFO [herald] #2 Task #2 task queued: Write docs
2026-12-20 09:04:42,843 INFO #2 new task #2: Write docs
2026-12-20 09:04:42,901 INFO #2 Task #2 cancelled
2026-12-20 09:04:42,944 INFO Paused all agents (dashboard)
2026-12-20 09:04:43,017 INFO Resumed all agents (dashboard)
2026-12-20 09:04:43,099 INFO [nova] Nova joined the factory
2026-12-20 09:04:43,131 INFO [nova] Nova was edited
2026-12-20 09:04:43,755 INFO [nova-prime] Nova Prime was edited
2026-12-20 09:04:44,220 INFO [nova-prime] #3 Task #3 task queued: Load the CSVs
2026-12-20 09:04:44,259 INFO [atlas] #4 Task #4 goal queued: Invoice reminder bot
2026-12-20 09:04:44,261 INFO [atlas] #4 Atlas turned idea #1 into goal #4
.
----------------------------------------------------------------------
Ran 202 tests in 102.929s

OK (skipped=1)
```

