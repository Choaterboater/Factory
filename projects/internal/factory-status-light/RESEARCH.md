# RESEARCH: factory status light (ESP32-S3, USB serial)

Scout, 2026-12-18. No code in this file.

## Evidence quality: research/ was empty

`research/SOURCES.md` shows nothing usable: Hacker News, GitHub and Stack Overflow returned 0 items, Reddit
and Bluesky returned 403, and X and Firecrawl were skipped because they have no API keys. Everything below
comes from my own web searches, `gh api` checks on the comparable repos, and a read of the factory's own
`/api/status` handler (`factory/web/app.py`, `factory/taskq.py`). Forum posts are anecdotes, not
specifications; I mark them that way where it matters.

## Who wants this and why

- **Us: the factory operator.** The factory runs agents unattended. Today the only way to see whether it
  is busy, paused, broken or dead is to open the dashboard. A light at the edge of your vision answers
  "should I look?" without switching windows.
- **The wider group: people running coding agents.** In mid-2026 a small wave of "agent status light"
  projects appeared, all solving the same problem: *the agent is working and I can't tell without looking
  at the terminal*. Examples are VibeSignal ([PyPI](https://pypi.org/project/vibesignal/)), Semaphore
  ([awesome.ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fartemy%2Fsemaphore)), CCLight
  ([PyPI](https://pypi.org/project/cclight/)), Code Light ([GitHub](https://github.com/cuihp/code-light-ai)),
  ThinkLight ([GitHub](https://github.com/lichengzhe/thinklight)) and VibeLight
  ([GitHub](https://github.com/ryekee/VibeLight)).
- **The older group: CI build lights.** Build traffic lights have been a thing for over a decade (Jenkins
  and Pi in [Raspberry Pi magazine](https://magazine.raspberrypi.com/articles/build-status-light);
  [RevSpace traffic light](https://revspace.nl/BuildStatusTrafficLight);
  [Adafruit GitHub Actions tower light](https://learn.adafruit.com/github-actions-status-tower-light?view=all)).
  The need is well established; what changes is the data source.

**Skeptic's note on demand:** every agent-light repo I checked is small and new. Code Light has 20★,
ThinkLight 3★, CCLight 1★, VibeLight 1★ and Semaphore 0★, all created between May and July 2026. That shows
many people building their own, not a winning product. It supports building our own (cheap, fits our
setup exactly) rather than adopting one of theirs.

## Top pain points and requests

1. **Opening the serial port resets the board.** This is the biggest technical risk. On Windows, pyserial
   raises DTR and RTS when it opens the port, and on ESP32 auto-reset circuits that reboots the chip or
   puts it in download mode
   ([pyserial #729](https://github.com/pyserial/pyserial/issues/729);
   [Arduino forum: reset on terminal shutdown](https://forum.arduino.cc/t/esp32-reset-at-serial-terminal-shutdown/1391969);
   [esp32.com: reset on open](https://esp32.com/viewtopic.php?p=120229)). The workaround the pyserial
   maintainer suggests is to build `Serial()` without a port, set `dtr=False` and `rts=False`, and only
   then `open()` ([SourceForge pyserial bug 176](https://sourceforge.net/p/pyserial/bugs/176/)). Windows
   can still glitch the lines for about 20 ms, and closing the port can trigger a reset if DTR drops before
   RTS ([pyserial docs](https://fuchsia.googlesource.com/third_party/github.com/pyserial/pyserial/+/38f03280c56fff8af79ef79405e51d446640be94/documentation/pyserial_api.rst)).
   On the S3's *native* USB port (USB-Serial-JTAG) the reset is built into the chip, and one user says
   firmware cannot turn it off ([esp32.com p=119200](https://esp32.com/viewtopic.php?p=119200)).
   PlatformIO users hit the same thing with the monitor
   ([PlatformIO community](https://community.platformio.org/t/esp32s3-esp-idf-platformio-serial-monitor-not-working-on-usb-cdc-interface/36861)).
   *Consequence:* the bridge must open the port once and keep it open, never reopen it every 2 s, and
   must set the line states before opening.
2. **The light must never get in the way of the agent.** Semaphore's hooks have a "soft" mode so a
   missing device doesn't fail the agent
   ([awesome.ecosyste.ms](https://awesome.ecosyste.ms/projects/github.com%2Fartemy%2Fsemaphore)); the agent
   light projects as a group treat the light as best effort
   ([undercodetesting summary](https://undercodetesting.com/claude-code-meets-physical-computing-turn-any-desk-lamp-into-a-real-time-ai-status-indicator-video/)).
   For us that means the bridge survives the board being unplugged, the dashboard being down and the COM
   port changing, and keeps retrying without crashing.
3. **States that tell you what to do, not just "busy".** VibeSignal uses amber for "needs a reply", which
   is a different state from "working" ([PyPI](https://pypi.org/project/vibesignal/)); VibeLight adds
   "compacting" and "waiting for input" ([GitHub](https://github.com/ryekee/VibeLight)). The useful
   question is "do I need to act?", not "what is the process doing?". Older CI lights reached the same
   answer: green, red, and pulsing yellow while building
   ([agilesoftwaredevelopment BuildStatus](https://www.agilesoftwaredevelopment.com/en/projects/buildstatus/)).
4. **A stale light that looks fine is worse than none.** Our spec already has "dim white after 30 s of
   silence", which handles the bridge dying. It does *not* handle the dashboard running while the daemon
   is dead: `/api/status` will still answer, everyone will look idle, and the light will show green. See
   the factory findings below.
5. **Simple text protocol over a COM port.** The closest hardware match, Radig's ESP32-S3 + WS2812 light,
   takes text commands over a COM port ([MakerWorld](https://makerworld.com/sv/models/2955341-radig-status-light));
   the Adafruit tower light uses single-byte commands
   ([Adafruit](https://learn.adafruit.com/github-actions-status-tower-light?view=all)). A readable line
   like ours (`S running=1 paused=0 failed=0`) is easy to type by hand in `pio device monitor`, which is
   also the easiest way to test the board without the bridge.

## What the factory API actually gives us (important)

From `factory/web/app.py:212`, `/api/status` returns `version`, `paused`, `heartbeat` (the daemon's last
beat), `agents[]` (each with `status`: idle / running / paused / waiting), `board` (task counts per
column), and `limited`.

- **`running` is derivable:** `board["running"] > 0`, or any agent with `status == "running"`.
- **`paused` is direct.**
- **`failed` is NOT derivable correctly.** `board["failed"]` counts every top-level *failed or
  cancelled* task among the recent rows (`taskq.py:111-125`, capped at 60). Any factory that has ever
  failed or cancelled a task will report `failed > 0` permanently, so the light would be red forever. A
  cancelled task also counts as failed. "The last build failed" needs a new field: the status of the most
  recently *finished* top-level task, excluding cancelled ones.
- **Daemon death is visible but not specified:** `heartbeat` is a timestamp. If it is older than a few
  minutes, the factory is not doing anything, whatever the agents' rows say.
- **`limited` (rate-limited engines) and agents in `waiting`** are a real state the spec has no colour
  for. It's not an error; it means "nothing will happen for a while, and that's expected".

## Existing tools people use or compare

| Tool | What it is | Strengths | Weaknesses for us |
|---|---|---|---|
| [JnyJny/busylight](https://github.com/JnyJny/busylight) (349★, active since 2020) | Python CLI and web API for commercial USB presence lights from many vendors | Mature, many devices, the base library VibeSignal builds on | Needs a bought HID light (about $30–80); we already own the devkit |
| [VibeSignal](https://pypi.org/project/vibesignal/) | Claude Code / Codex hooks → busylight | Good state design (needs reply vs working vs done) | Hook-driven per session; it doesn't know about our queue, pause or failures |
| [Semaphore](https://awesome.ecosyste.ms/projects/github.com%2Fartemy%2Fsemaphore) (0★) | CLI for a USB-HID traffic light, several agents | Best-effort "soft" hook mode | Custom HID hardware, no traction |
| [CCLight](https://pypi.org/project/cclight/) ([repo](https://github.com/codeskyblue/cclight), 1★) | ESP32-C3 + MicroPython + LED, pip host tool | Closest to our design (ESP32 + host script) | MicroPython, one agent, untested by anyone else; inactive since July |
| [Code Light](https://github.com/cuihp/code-light-ai) (20★) | System tray icon; hooks write JSON the tray polls every 1 s | No hardware | On screen, so it fails the "glance without looking" goal |
| [ThinkLight](https://github.com/lichengzhe/thinklight) (3★) | Uses the Mac camera LED as an on/off light | Clever, no hardware | Mac only, one bit |
| [Radig Status Light](https://makerworld.com/sv/models/2955341-radig-status-light) | XIAO ESP32-S3 + 16 WS2812s, text commands over COM | Same chip and transport as ours | A printable model, not software we can reuse |
| [Adafruit GH Actions tower light](https://learn.adafruit.com/github-actions-status-tower-light?view=all) | Serial-controlled tower light + Python poller | Same poll-then-write-serial design as ours | Bought tower, CH34x driver, CI only |

None of them reads a multi-agent factory's queue, pause flag and failure state, which is what we need.
Building our own is justified; the cost is low because the template already drives the onboard LED
(`src/led.c`, RMT, GPIO48).

## Recommendations: what we must build

1. **Keep one serial connection open and don't reset the board.** `status_bridge.py` builds `Serial()`
   with no port, sets `dtr=False, rts=False`, then opens it, keeps it open across polls, and reconnects
   only after an error (with backoff). Use the devkit's **UART** port (the one the template's README
   already names), and add to the README which port to use and a short note about the reset. Test with the
   fake serial port that the bridge never reopens the port during normal polling, and that it reconnects
   after a write error. Whether the reset is really avoided on our board can only be checked by flashing:
   list it under "needs a board".
2. **Fix the data before the colours.** Add one field to `/api/status`, something like
   `"last_finished": {"id", "status", "finished_at"}` for the newest done-or-failed top-level task
   (ignoring cancelled). The bridge sends `failed=1` only when that status is `failed`. Without this,
   red is either permanent or never shown. This is a small change to the factory, outside this project's
   folder (handed to Bolt below). Until it lands, the bridge should send `failed=0` rather than
   guess from `board["failed"]`.
3. **Send daemon health as well, and give it priority.** Have the bridge compare `heartbeat` with the PC
   clock and send `daemon=0` when it is older than about 2 minutes (the daemon writes `daemon:heartbeat` every
   tick, 15 s by default per `factory/daemon.py:27`; a long tick can delay it, so leave slack). The firmware shows this differently from "bridge silent"
   (for example a slow red blink versus dim white), so "the PC is fine but the factory is dead" is not shown
   as green. When the dashboard itself is unreachable, the bridge sends nothing at all, so the 30 s dim
   white timeout covers it as the spec intends.
4. **Put the priority order in `core/` and test it as a table.** A clear order: no line for 30 s → dim
   white; daemon down → its own pattern; failed → red; paused → amber; running → pulsing blue; else green.
   Write one host test per row plus the conflicts (paused while running, failed while running). Parse
   unknown `key=value` pairs and ignore them, so the bridge can add fields such as `daemon=` and
   `limited=` later without breaking older firmware. Reject lines that are too long or malformed without
   changing the LED.
5. **Optional, worth one more state: rate-limited.** If every engine with queued work is `limited`, show
   a slow amber-to-blue blend or a dimmer blue: it answers "why isn't it doing anything?" without looking.
   Leave it out of the first version if the scope is tight; recommendation 4's extensible parser keeps the
   door open.
6. **Be honest about the board.** The README must list what only a flashed board can confirm: no reset
   when the bridge opens and closes the port, the LED GPIO (48 on DevKitC-1 v1.0, 38 on v1.1, as
   `board.h` already says), that the pulse looks right, and the 30 s timeout firing.

## Out of scope / dismissed

- **Wi-Fi or Home Assistant (VibeLight's approach):** the job rules it out; USB-only also means no
  credentials.
- **Claude Code hooks (VibeSignal, Semaphore):** they show one session, not the factory. The factory API
  already aggregates all agents, so polling it is the better source.
- **Native USB (USB-Serial-JTAG) port:** the reset on DTR/RTS is in the chip and reportedly cannot be
  turned off from firmware ([esp32.com](https://esp32.com/viewtopic.php?p=119200)); the UART port's
  auto-reset circuit can at least be kept quiet from the host.
