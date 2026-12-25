# RESEARCH: show *how many* builds need you (blink count + BOOT-button acknowledge)

Scout, 2026-12-25. No code in this file. Earlier research is in git history: release 1 (why a status
light at all) in `git show 4856383:projects/internal/factory-status-light/RESEARCH.md`, release 2 (the
magenta "needs you" colour) in `git show de0182f:projects/internal/factory-status-light/RESEARCH.md`.

## Read this first: the dependency, and what today's data says

1. **Release 2 is not on `main`, but it is already on this branch.** Build #17 (release 2, magenta
   `blocked=1`) is `unshipped`: `pr create failed: HTTP 401`. This build, #28, runs on the **same branch**
   `factory/internal-factory-status-light`, which is 2 commits ahead of `origin/main`, and the endpoint
   code release 2 added (`unshipped_count()` and `github_auth()` in `factory/web/app.py`) is in this worktree.
   So the build step can extend release 2 directly; there's nothing to wait for before writing code.
   **Shipping** still depends on #17's fix: `gh auth status` says *"The token in default is invalid"* right
   now, so this build will end `unshipped` too unless someone runs `gh auth login` first. Release 2 and
   release 3 will ship as one PR from this branch. Put that in the README and in the build's notes.
2. **The live count today is 18, so a cap of 9 would show "9".** The branch's `unshipped_count()` run on a
   read-only copy of the live `factory.db` returns **18**. 18 of 22 branches have an `unshipped` newest
   build, and every one has the same error (`HTTP 401`). `github:auth` is `ok: false` (checked
   14:56 UTC). Release 2 would show magenta, and release 3 as specified would blink 9 times, which only
   tells you "lots". Recommendation 1 deals with this.
3. **"Failed" has no source yet.** `/api/status` on the running dashboard (`main`) has only
   `agents, board, heartbeat, limited, paused, version`. There's no `last_finished` (the README's known
   gap: solid red never fires) and no failed count. The `builds.status` values in the DB are `pass`, `fail`,
   `error`, `running`, `unshipped`. Note that it's `fail`, not `failed`, and that `error` is separate.
   Today no branch's newest build is `fail`/`error`, so the failed count would be 0. The build has to
   **define and add** a failed count to the endpoint (Recommendation 4); otherwise half of "unshipped or
   failed" never fires, just like `failed=1`.
4. **The link back from the board already exists but nobody reads it.** UART0 (GPIO43/44, the port
   marked UART) carries status lines in and `ESP_LOG` output out (`src/board.h`, `src/main.c`).
   `tools/status_bridge.py` only writes: no `read`, `readline` or `in_waiting` anywhere. "Send an acknowledge
   over the existing link" therefore means a new line from board to PC, mixed in with the log output, and
   new reading code in the bridge.

## Evidence quality: research/ was empty of anything relevant

`research/SOURCES.md` searched for "show how many builds need user". Hacker News returned 18 items (a
startup workflow tool, nonograms, an iPad notes app, Nvidia), none about status lights, blink codes or
acknowledging alerts. GitHub and Stack Overflow returned 0, Reddit and Bluesky returned 403, and X and
Firecrawl were skipped (no keys). That's the sixth time the query wording has emptied a research folder.
I did three web searches myself (blink-code readability, Raspberry Pi flash codes, PagerDuty
acknowledge semantics) and measured the factory's own DB and endpoint, which is what decides this job.

## Who wants this and why

- **The factory operator (us).** Magenta tells you *that* something waits on you. It doesn't say whether
  that's one build you forgot to ship or the whole factory stuck on a dead token. Those need different
  responses: ship one build from its page, or run `gh auth login`. A count also shows whether you're making
  progress as you ship builds one at a time.
- **The same operator, after acting.** Once you've seen the light and decided to deal with it later, a
  magenta blink in the corner of your eye for hours is noise, and noise teaches you to ignore the light. The
  acknowledge exists so the light stays trustworthy. On-call tools solved the same problem long ago
  (PagerDuty below).

## Pain points and requests (with sources)

| # | Pain point | Evidence |
|---|---|---|
| P1 | One cause (an invalid token) fans out into many blocked builds; a count of 18 says "token", a count of 1 says "this build". | Live DB: 18 newest-of-branch builds `unshipped`, all `pr create failed: HTTP 401`; `gh auth status`; kv `github:auth` `ok: false`. |
| P2 | Long blink counts are hard to read. Products that encode numbers use long+short groups or a fixed pause, not 18 equal flashes. | Raspberry Pi ACT LED: "a number of long flashes … then a number of short flashes … repeat after a 2-second gap" ([itsfoss](https://itsfoss.com/raspberry-pi-status-led/), [PiShop](https://support.pishop.ca/article/33-raspberry-pi-act-led-error-patterns)). A patent on counted blinks suggests a fixed pause between counts and identical timing frames for every indicator ([US 10001513](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/10001513)). |
| P3 | Blinks must be slow enough to count; interpretation needs roughly 10 Hz or less, and different rates need about an octave of separation to avoid confusion. | [US 7782017](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7782017); [US 7264166](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/7264166) prefers 5–10 Hz. |
| P4 | An acknowledge that silences forever hides new problems. On-call tools keep the incident open and **re-trigger** on new events or after a timeout. | PagerDuty: acknowledging "only pauses escalation"; at the acknowledgement timeout the incident returns to triggered ([PagerDuty docs](https://support.pagerduty.com/docs/incidents), [community thread](https://community.pagerduty.com/ask-a-product-question-2/how-to-re-alert-on-acknowedged-alert-after-incident-remains-unresolved-708)); incident.io offers repeating acknowledged escalations ([docs](https://docs.incident.io/on-call/repeating-acknowledged-escalations)). |
| P5 | Phone apps' "acknowledge" that actually only snoozes confuses users: the word must match the behaviour. | [PagerDuty community: "acknowledge button on iOS seems to only snooze"](https://community.pagerduty.com/ask-a-product-question-2/acknowledge-button-on-ios-seems-to-only-snooze-733). |
| P6 | "Failed" isn't wired: the job counts failed builds, but the endpoint has no failed field (README "Known gap"). | `curl /api/status` keys above; README § "Known gap: `failed=1` still can't fire". |

## Existing tools and patterns people use

| Tool / pattern | What it does well | Weakness for us |
|---|---|---|
| **Raspberry Pi ACT LED codes** | Long flashes = tens-like group, short flashes = units, 2 s gap. Encodes up to about 4 long × 8 short reliably. | Needs a lookup table; overkill for a single 1–20 number. |
| **Counted-blink indicators** (patent above, BIOS/POST beep codes, car check-engine codes) | Fixed pause marks the end of a count; same frame timing for every value. | Above about 5 equal blinks people miscount; nobody documents a reliable maximum (search found none). |
| **PagerDuty / incident.io acknowledge** | Ack stops the noise but keeps the incident visible; re-triggers on timeout; a new incident pages again. | Server-side; but the semantics (ack ≠ resolve, re-arm on new events) are exactly what our state machine needs. |
| **Release 2 of this light** (our own) | One slow magenta blink (2 s on, 2 s off), clearly different from the 1 s red blink; `unshipped` already counted with the daemon's newest-20 window and rebuilt branches skipped. | Binary: no count, no way to quiet it. |
| **The dashboard** | Shows every unshipped build and the GitHub banner. | You have to open it, which is what the light is meant to avoid. |

No off-the-shelf firmware or library to reuse: the blink encoder and the ack logic are a few dozen lines of
`core/` C each, and the project's rule is that they live there with host tests.

## Recommendations (what we must build to be worth using)

1. **Send the true count, cap only the display, and make 9 visibly "9 or more".** Add `count=<0..99>`
   (uncapped by the bridge up to 99) to the line; the firmware caps the blinks at 9. Compare acks against
   the **uncapped** count, so 18 → 19 re-arms the light even though both show 9 blinks. Because today's real
   value is 18, give "9 or more" its own look so it can't be misread as exactly 9. Simplest: blinks 1–8
   normal, the 9th blink long (as in Pi codes, long = "more"). The README should say "9+ blinks usually means
   the GitHub login, run `gh auth login`".
2. **Timing that can be counted and still reads as magenta.** Short blinks around 250–300 ms on / 300–400 ms
   off (about 1.5–2 Hz, well under the 10 Hz limit), then a pause of at least 2 s (the Pi's gap) with the
   LED **off**, repeat. Keep blinks faster than the daemon-down red (1 s on/1 s off) so the two still differ
   by rhythm, and keep `count=0` with `blocked=1` (signed out, nothing built yet) as release 2's single slow
   blink so old behaviour stays. Host tests: the encoder's on/off at every ms boundary of one cycle for
   counts 0, 1, 2, 8, 9, 18 and 99, and the 32-bit ms wrap (the acceptance fuzz already has wrap
   machinery to reuse).
3. **The acknowledge is "seen", not "fixed", and it lives on the board.** Put the ack state machine in
   `core/` (inputs: debounced button event, current count, now_ms; output: quiet yes/no). Rules:
   (a) a press while blinking stores the current count and goes quiet; (b) the count **rising** above the
   stored value re-arms (a new build needs you); (c) a **falling** count stays quiet but lowers the stored
   value, so you aren't nagged while shipping builds one by one, and a later rise is still caught. A plain
   "count changed" re-arm, as the job words it, would also re-blink each time a build ships, and after
   rebuilding #17's branch, which drops the count by one; (d) count 0 or `blocked=0` clears the ack;
   (e) STALE and DAEMON_DOWN always show, ack or not. "Quiet" should be **solid dim magenta, no blinks**,
   not the underlying green/blue, so the light never claims "all fine" while 18 builds wait (P4/P5: ack ≠
   resolve). Consider an ack expiry (PagerDuty-style re-trigger, e.g. 4 h) and say in the SPEC whether it
   was chosen. Doing it on the board means no round trip and no bridge change is needed for the light to
   go quiet. A board reboot forgets the ack and blinks again, which fails loud and is acceptable.
4. **Add a failed count to the endpoint, defined like `unshipped`.** `failed` = branches whose **newest**
   build has status `fail` or `error` (both exist in the DB), in the same newest-20 window as
   `unshipped_count()`, rows without a branch counted once. Send `count = unshipped + failed`. Lock the new
   key to the bridge fixture through `tests/test_web.py`, as release 2 did, so this doesn't become a second
   `last_finished`. Root tests use `unittest discover`, so write TestCase classes.
5. **Board → PC acknowledge: one tagged line, read without blocking.** On a press the firmware prints a
   distinctive line, e.g. `ACK count=18`, separate from `ESP_LOG` (which prefixes `I (…) tag:`), so the
   bridge can find it among log output. The bridge reads non-blocking (`in_waiting`) once per poll, logs
   the ack, and ignores every other line. It mustn't stall the 2 s poll or break the existing backoff tests
   (the 303 serial-link tests use a fake serial object, which now needs a read side). Forwarding the ack to
   the dashboard is out of scope; note it as a follow-up.
6. **BOOT button: GPIO0, read only after boot, debounced in core.** GPIO0 is a strapping pin (AGENTS.md):
   holding it **during reset** enters download mode, so document "press after the light is on". Reading it
   at runtime is the normal use of the DevKitC-1's BOOT button: input, internal pull-up, active low. Define
   it in `src/board.h` and `hardware/WIRING.md` in the same change, put the debounce (e.g. 30 ms stable,
   one event per press) in `core/` with tests, and keep a tiny `src/button.c` driver modelled on `led.c`
   using `driver/gpio.h`.

**Protocol budget:** the longest line today is 48 characters; ` count=99` adds 9, giving 57 ≤ 64. Old
firmware ignores the unknown `count` key (release-2 rule), and new firmware reading a line without
`count` should treat it as release 2 (single slow blink), so mixed versions stay safe.

**Still needs a board** (add to README "Check on the board"): blinks countable at a glance from across the
room for 1, 5 and 9+; BOOT press quiets the light and logs `ACK`; the bridge logs the ack; a new unshipped
build re-arms it; holding BOOT through a reset enters download mode (expected, documented).

