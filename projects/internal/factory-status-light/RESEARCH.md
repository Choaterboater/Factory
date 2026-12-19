# RESEARCH: a "needs you" colour (`blocked=1`) for the factory status light

Scout, 2026-12-19. No code in this file. The first release's research (who wants a status light at all,
CI build lights, the agent-light wave) is in git history: `git show 4856383:projects/internal/factory-status-light/RESEARCH.md`.

## Evidence quality: research/ was thin, and the real evidence is in our own database

`research/SOURCES.md` searched for the literal phrase "needs you colour". Hacker News returned 40 items
about football video, pixel art and politics, none of them relevant. Stack Overflow returned 0. Reddit and
Bluesky returned 403, and X and Firecrawl were skipped (no keys). Only GitHub returned anything useful: 4
"similar repo" hits, two of them on topic (see Existing tools). I added two web searches and `gh api`
checks on those repos.

What decides this job is the factory itself. I read `factory/web/app.py`, `factory/daemon.py`,
`factory/pipeline.py` and `factory/state.py`, and queried the live `D:/factory/factory.db` and
`http://127.0.0.1:8765/api/status` at about 14:30 UTC today.

## Who wants this and why

- **The factory operator (us).** The light exists so you don't have to open the dashboard. Its colours
  cover "the factory is doing something" (blue), "nothing to do" (green) and "it broke" (red). Nothing
  covers "it finished the work, but it is waiting on **you**". That gap is the most expensive one. Today
  Herald's GitHub token went invalid, every finished build became `unshipped`, and the light would have
  shown blue or green the whole time. The daemon will reship all of them by itself once someone runs
  `gh auth login` (`factory/daemon.py:216-223`), so the fix takes one command. The light just never said so.
- **The wider group, people running coding agents unattended.** Jevzza/status-colors (below) has a
  "Blocked" state defined as *"cannot go on until you act outside the chat, for example a permission it
  needs or a sign-in"*. That matches our case exactly and shows the need isn't unique to us.

## What the live system shows (the most important section)

| Check | Result | What it means for this job |
|---|---|---|
| `curl /api/status` keys | `agents, board, heartbeat, limited, paused, version` | **No `github:auth`, no builds, no `last_finished`.** The bridge only reads `/api/status`, so it can't compute `blocked=1` from today's response. |
| kv `github:auth` | `{"ok": false, "detail": "- The token in default is invalid.", "checked": "2026-12-19T14:29:55+00:00"}` | The "needs you" condition is true **right now**. |
| `builds` by status | `unshipped` 9, `pass` 5, `fail` 1, `error` 1, `running` 1 | 9 builds (#8 to #16) are waiting, all with `pr create failed: HTTP 401`. |
| `python tools/status_bridge.py --once --dry-run` | `S running=1 paused=0 failed=0 daemon=1` | The light shows a blue pulse while the factory is blocked. |

**The same trap already caught `failed=1`.** The bridge reads `last_finished` (`tools/status_bridge.py:88`).
The SPEC said adding it to `/api/status` was "a separate factory task for Bolt" (SPEC.md:76, :211), but
nobody did it. So `failed=1` has **never** fired in production. The tests pass only because the mocked
payloads include a `last_finished` that the real endpoint doesn't send. If `blocked=1` is built the same way,
with a hand-written mock and no server change, it will pass CTest and pytest and still never light up.
The job asks for tests "with a mocked `/api/status`", so **the plan must pin the mock to a shape the real
endpoint actually returns, and add that shape to the endpoint in the same change.**

Other facts from the code that the plan needs:

- **`github:auth` shape** (`factory/github.py:32-37`, `daemon.py:211-213`): `{"ok": bool, "detail": str,
  "checked": iso}`. It is checked every 600 s (`GITHUB_CHECK_SECS`). A **missing** key means "not checked
  yet". The daemon treats missing as OK (`was.get("ok", True)`), and the bridge should too, or a fresh
  install would start out blocked.
- **Build statuses** (`pipeline.py:32-33`): `pass`, `pass-with-notes`, `unshipped`, `fail`, `error`,
  `running`. Note the spelling: builds use `fail`, while tasks and the board use `failed`.
- **`unshipped` has two causes** (`pipeline.py:570-572` and `:634-636`): GitHub refused (401, push
  rejected), **or** shipping was skipped (`out["skipped"]`, for example shipping turned off in config).
  The second kind never clears on its own, so the light would stay magenta until someone ships or deletes
  the build. That is the same "red for ever" problem SPEC [R2] avoided for `board.failed`.
- **Duplicates and superseded rows.** Builds #14 and #16 share the branch
  `factory/internal-spam-filter-into-scanner`. Build #13 is the `unshipped` retry of build #6 (`error`) on
  the same branch. A later successful ship of one row doesn't touch the others. The dashboard has no
  "dismiss" action for an unshipped build (grep of `factory/web/` finds none). So "any build is
  `unshipped`" can stay true after the user has fixed things.
- **The daemon only auto-reships the newest 20 unshipped builds** (`list_builds(limit=20, status="unshipped")`).
  The endpoint should use the same window, so the light and the auto-fix agree.
- **Line length is fine.** `S running=1 paused=1 failed=1 daemon=1 blocked=1` is 48 characters, and the
  limit is 64.
- **Old firmware ignores unknown keys** (`core/src/status.c:61`), so a new bridge with old firmware is
  safe. A new firmware with an old bridge gets `blocked` defaulting to 0. Rolling out in either order is safe.
- **Tests that will break on purpose.** `test_c20_*` in `tools/tests/test_status_bridge.py` and
  `test_acceptance_cli.py` assert the exact 4-field line. They need the 5th field, not deletion.
  `host/test_core.c` test_08 uses `limited=1` as its "unknown key" example, which is still valid.
- **CI.** `.github/workflows/internal-factory-status-light.yml` runs on `ubuntu-latest`, path-filtered to
  this project. A change to `factory/web/app.py` triggers `factory.yml` (no path filter) instead, which runs
  `tests/test_web.py`. That test only checks that `/api/status` returns 200, so the new fields need their
  own assertion there.

## Top pain points and feature requests

1. **"Idle" or "working" while it's actually waiting on me.** That is the job's own case: 5 hours of green
   or blue with 7 (now 9) builds stuck. Source: live `factory.db`, and the job text. Status Colors gives
   the same reason for its Blocked state ([README](https://github.com/Jevzza/status-colors)).
2. **A failed push or ship must not look like "done".** Status Colors: *"A push that was refused or
   failed does not [go inactive]: it stays Ready, so you see it."*
   ([README](https://github.com/Jevzza/status-colors)). For us, `unshipped` has to count as attention.
3. **Colour only when something needs attention.** agents-statusline's pitch is *"colour only when
   something needs attention"* ([repo](https://github.com/hybrid2102/agents-statusline)). An alert that
   never clears trains you to ignore it, which is why superseded and skipped unshipped rows matter.
4. **A "which session needs you" signal on an ambient device.** larrylamp shows *"live ring colour, which
   Claude Code session needs you"* on a physical lamp
   ([repo](https://github.com/nixfred/larrylamp.omarchy)). It's a tiny repo (0★), but it is the same
   idea on hardware.
5. **Don't rely on colour alone.** Red/magenta and red/green confusion affect roughly 8% of men. Use the
   blink pattern as a second cue ([application note, low authority](https://industrialmonitordirect.com/blogs/knowledgebase/ws2812b-led-status-indication-voltage-level-shifting-and-implementation)).
   That matters here because "daemon stopped" is already a red blink, and magenta is red plus blue.

## Existing tools people use or compare

| Tool | What it does well | Weakness for us |
|---|---|---|
| [Jevzza/status-colors](https://github.com/Jevzza/status-colors) (5★, TS, created 2026-12-06) | 15 states, a clear "Blocked = act outside the chat" rule, documented precedence ("a question always wins over Blocked"), attention colours pulse for 2 min and then can be marked seen | Screen strip only, per Claude Code session. Infers "blocked" from reply wording, not from system state. Uses red for Blocked, Error and Usage limit alike, which is hard to tell apart |
| [hybrid2102/agents-statusline](https://github.com/hybrid2102/agents-statusline) (1★) | Colour only when attention is needed | Terminal status line, about budget and context, not shipping |
| [nixfred/larrylamp.omarchy](https://github.com/nixfred/larrylamp.omarchy) (0★, QML) | A physical lamp ring for "needs you" | Desktop widget for one setup; nothing to reuse |
| [BuildBlink](https://www.github.com/brettswift/BuildBlink) (blink(1)) and BuildStatus (BlinkStick), via [web search](https://awesome.ecosyste.ms/projects/github.com%2Fbrettswift%2Fbuildblink) | The classic build light: green, red, yellow/pulsing for building, "police lights" for a newly failed build | CI pass/fail only; no "waiting on a human" state |
| The factory dashboard banner (`base.html:66`, uses `gh_auth`) | Already says "Finished builds wait as unshipped and ship on their own once it works" | You have to be looking at the dashboard, which is the problem the light solves |

None of these define a standard "needs you" colour; each project picks its own
([search summary](https://microsoft.github.io/devicescript/developer/status-light) and the above). So
magenta is a free choice. It just has to be documented and different from the red blink.

## Recommendations (what we must build for this to be worth having)

1. **Put the data in `/api/status` in the same change, and test it there.** Without this, `blocked=1`
   never fires, just like `failed=1` today. Add a small additive field to `factory/web/app.py:213`, for
   example:
   `"github": {"ok": <bool|null>, "checked": <iso|null>}` (`null` when the key is missing) and
   `"unshipped": <int>`. The count should be unshipped builds in the newest 20, collapsed to one per
   `branch`, ignoring a row when a newer build on the same branch has a `pr_url`. Assert both fields in
   `tests/test_web.py`. The project's pytest mock must use exactly that shape, copied from a real
   response. Strongly consider adding `last_finished` in the same edit (one query) so `failed=1`
   finally works too. If the plan decides not to touch `factory/`, it must say in the README that
   `blocked` (and `failed`) are inert until the endpoint changes, not claim the feature works.
2. **Bridge rule: `blocked = (github.ok is False) or unshipped > 0`.** A missing or `null` `github`
   means "unknown", which is **not** blocked (the daemon uses the same default). A non-number, a negative
   or a bool `unshipped` counts as 0 (reuse `_is_positive_number`). Always send the 5th field:
   `S running=.. paused=.. failed=.. daemon=.. blocked=..`. Tests: the job's case
   (`ok:false` with 9 unshipped gives `blocked=1`), each half alone, `ok:true` with 0, a missing key, junk
   types, and the exact 5-field idle line.
3. **Firmware: parse `blocked`, new mode `APP_MODE_BLOCKED` between `DAEMON_DOWN` and `FAILED`.** Order:
   STALE > DAEMON_DOWN > BLOCKED > FAILED > PAUSED > RUNNING > IDLE. Missing defaults to 0, and
   `blocked=2` or `blocked=` is rejected like the other known keys. Add a CTest case per row of the new
   priority table, plus parser cases for `blocked=1` and `blocked=0`, the missing-key default, and the
   reject values. `app_mode_name` returns `"BLOCKED"`.
4. **Make "slow magenta blink" clearly different from "red blink" in timing as well as colour.** Daemon
   down is 1 s on and 1 s off (2 s period). Use a clearly slower rhythm for blocked, such as 2 s on and
   2 s off (4 s period, a new `APP_BLOCKED_PERIOD_MS`), with magenta about `(120,0,120)` (about the same
   brightness as red `(150,0,0)`). Test the on/off edges at 0, 1999, 2000 and 3999 ms and the 32-bit
   wrap-around, the same way the existing blink is tested. Add a "Check on the board" item (B8): magenta
   blink vs red blink, both distinguishable at a glance, including by someone with red-weak vision if
   possible.
5. **Keep it from turning into "magenta for ever".** If recommendation 1's per-branch collapse is
   skipped, at least write down in the README how to clear the light: run `gh auth login`, then wait up to
   10 minutes for the daemon's next check and auto-reship, or ship from the build page. Also note that
   a build whose shipping was *skipped* by config will keep it magenta. Blocked outranks the blue
   "running" pulse, so the light won't show that agents are working while it's blocked. That is the
   intended trade-off (you need to act), and the README table should say so.
6. **Report honestly.** Done means: CTest passes, `pytest tools` passes, `tests/test_web.py` passes
   with the new fields, `pio run` builds, and `python tools/status_bridge.py --once --dry-run` against the
   live dashboard prints `blocked=1` (it should today, while the token is invalid). Nothing about the
   colour on the LED is verified until someone flashes the board.

## Sources

- Live checks: `GET http://127.0.0.1:8765/api/status`, `D:/factory/factory.db` (`builds`, `kv`), `tools/status_bridge.py --once --dry-run`, all on 2026-12-19
- Code: `factory/web/app.py:212-219`, `factory/daemon.py:28,206-223`, `factory/github.py:32-37`, `factory/pipeline.py:32-33,570-572,634-636`, `factory/state.py:234-238`, `tools/status_bridge.py:88`, `core/src/status.c`, `SPEC.md:73-76,211`
- [Jevzza/status-colors](https://github.com/Jevzza/status-colors) · [hybrid2102/agents-statusline](https://github.com/hybrid2102/agents-statusline) · [nixfred/larrylamp.omarchy](https://github.com/nixfred/larrylamp.omarchy)
- [BuildBlink](https://www.github.com/brettswift/BuildBlink) · [BuildBlink on awesome.ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fbrettswift%2Fbuildblink) · [DeviceScript status light](https://microsoft.github.io/devicescript/developer/status-light) · [WPILib status light reference](https://docs.wpilib.org/en/latest/docs/hardware/hardware-basics/status-lights-ref.html)
- [WS2812B status indication and colour-blindness note](https://industrialmonitordirect.com/blogs/knowledgebase/ws2812b-led-status-indication-voltage-level-shifting-and-implementation) (low-authority blog)
