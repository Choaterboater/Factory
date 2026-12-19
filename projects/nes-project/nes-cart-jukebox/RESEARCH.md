# RESEARCH: model-based tests for the jukebox player and dumper

Scout, 2026-12-19. Job: random sequences of PREV/PLAY/NEXT, auto-advance, cart pulls mid-dump and unknown
CRCs against the host build, with invariants checked after every step (no stuck audio, track index in range,
always back to "insert cart"). Use plain pytest + Hypothesis, not anomalyco/tear. Owners: Sentinel (tests),
Patch (fixes).

(The previous RESEARCH.md, on mapper playback, is in git history at 13ec9f5.)

## Evidence base: research/ is empty, so most of this comes from reading the code

`research/SOURCES.md`: Reddit 403, Bluesky 403, X and Firecrawl skipped, and HN, GitHub and Stack Overflow
returned **0 items** for the topic "model based tests jukebox player dumper". The topic string is the job title.
No community talks about testing this particular box, so an empty 30-day window is expected. Instead I used:

- **This project's code** (most of the findings below), plus one CLI run to confirm a bug.
- **anomalyco/tear**, the demand signal, through `gh api`: README and its 15 most recent issues and PRs.
- **Hypothesis docs** found by web search (stateful testing, settings and profiles), and one write-up on
  driving C from Hypothesis.

## Who wants this and why

- **This project's own pipeline (Sentinel, Patch).** Every test so far checks *outputs*: pinned WAV hashes,
  nestest, dumper against simulated boards (177 C + 42 pytest). **Nothing tests the box's behaviour over time.**
  That covers button presses, auto-advance, a cart pulled mid-dump, an unknown cart, and what happens after
  each. That behaviour lives only in firmware, which nobody can run until bring-up idea #12 passes on a real
  board (`ATLAS-CHECKIN.md`). Host-side model tests are the only way to find state bugs before hardware exists.
- **End users of the box.** A music box with three buttons and no screen fails silently: a dead box and a
  paused box sound the same. The README pitches "plug in and hear it", so any sequence that leaves the box
  silent with a cart in, or not ready for the next cart, is a product bug.
- **Demand for the technique.** [anomalyco/tear](https://github.com/anomalyco/tear) (MIT) now has **2,086★**
  (`gh api`, 2026-12-19), up from the 1.2k in the job text, though it was created on 2026-12-10, so the stars
  aren't proof of real use. Its pitch is our exact need: *"describe the actions a user or client can take, and
  tear runs them in thousands of orders against the real code, checking your invariants after every step...
  Shrinking... Exact replay."* It has **no C or Python host**, only TypeScript, Rust and Swift
  ([#259](https://github.com/anomalyco/tear/issues/259) asks for Go), so it couldn't drive our C core anyway.
  Its README also tells agents to fetch and follow a remote SKILL.md. **Don't**, as our skill notes say.

## The key finding: the state machine is not on the host, and moving it touches held firmware

The job says "send them to the host build". The host build (`CMakeLists.txt`) contains `core/` and `host/`
only. **The player state machine is in `firmware/src/audio.c` (`player_task`) and the box-level loop is in
`firmware/src/main.c` (`app_main`).** Both are mixed in with FreeRTOS queues, `vTaskDelay`, I2S and GPIO, and
neither is compiled on the PC. So there is no host code for the model tests to drive yet.

Check-in rules (ATLAS-CHECKIN, 2026-12-11): *no new firmware work until #12 passes on a real board; `core/`,
`host/`, `tools/` and their tests are open*. Split:

| Allowed now (core / host / tools / tests) | Held until #12 passes (firmware) |
|---|---|
| New pure-C module `core/src/jukebox.c` + `core/include/jukebox.h`: the box and player state machine as `jb_step(state, event)` with no RTOS, I2S or GPIO | Switching `firmware/src/main.c` and `audio.c` to call `jukebox.c` (adding it to `firmware/src/CMakeLists.txt` SRCS) |
| A `nesjb_render jukebox-sim` subcommand (or a test binary) that reads an event script and prints the state after every step | Any change to `buttons.c`, `cartbus.c`, `board.h`, or the firmware's copy of the cart table |
| A cart-pull and open-bus simulated bus in `host/cartsim.h` for the **real** `cart_dump_prg` (already in core) | Fixing the bugs below *inside firmware*. Fix them in `jukebox.c`; the firmware gets the fix when it adopts the module |
| `tools/gen_cartdb.py` validation fixes (host tool, its own tests) | |
| `tests/test_model_*.py` with Hypothesis | |

**Divergence risk:** until the firmware adopts `jukebox.c`, the model tests check a *copy* of the logic, not the
code that will ship. Keep the module a faithful copy of the current `audio.c` and `main.c` behaviour (same
modulo arithmetic, same auto-advance condition, same STOP and START handling), and say in its header comment
that it mirrors `firmware/src/audio.c:player_task` and `main.c:app_main`. Make "firmware calls jukebox.c" the
first firmware item after bring-up (add it to the README roadmap step 2 list).

I also considered compiling the real `audio.c` and `main.c` on the host with stub `freertos/*.h`, `driver/*.h` and
`esp_log.h`. I rejected it: both are `for(;;)` loops that block on `xQueueReceive(portMAX_DELAY)` and
`i2s_channel_write`, so stepping them deterministically needs threads or longjmp hacks in a stub scheduler. That
is fragile, and it still needs firmware edits to become testable.

## Pain points and bugs to target, each with a source

Found by reading the code. Each should become a planted bug or a failing-then-fixed case for the model.

1. **Track 255 is accepted by the DB and rejected by the player. Confirmed.** `tools/gen_cartdb.py:77` allows
   tracks `0..255`. `core/src/nsf.c:139` sets `total_songs = 255` and `nsf.c:219` rejects `song >= 255`.
   `nesjb_render cart demo_nrom.prg C017 C034 A 255 1 x.wav` → `init failed (-4)`, exit 2 (song 254 plays).
   On the box, `audio.c:74/92` set `playing = 0` when a track's init fails, so **auto-advance never fires
   again and the box goes silent with a cart in** until someone presses a button. That is "stuck audio" exactly.
   Two fixes: the DB must reject 255 (or the player must allow it), and the state machine must skip a failed
   track instead of stopping.
2. **`max_seconds` is not validated.** `tools/gen_cartdb.py:82` does `int(e.get("max_seconds", 150))` with no bounds.
   `0` makes `audio.c:90` advance every 256-sample render chunk (about 5.8 ms), cycling tracks forever. A negative
   value or one above 65535 wraps in `cartdb_entry_t.max_seconds` (`uint16_t`). The same class of bug as tear's
   [#255](https://github.com/anomalyco/tear/issues/255) ("u32 wire fields wrap negative via toInt()").
3. **A failed START is silent and unreported.** `audio.c:64`: if `nsf_open_cart` fails, `playing` stays 0 and
   `main.c` is already in its "playing" loop polling buttons. There's no beep, unlike the unknown-cart path
   (`main.c:44-48`). The box looks dead. The invariant to check: *a cart is in and known → either audio is running
   or an error was signalled*.
4. **PAUSE persists across NEXT, PREV and auto-advance.** `audio.c:76` toggles `paused`, and NEXT/PREV restart the
   track but leave `paused = 1`, so pressing NEXT while paused gives silence. That may be intended, but it isn't
   specified. The plan step must pick a rule (recommended: NEXT and PREV unpause) and the model must check it.
5. **Pause while not playing.** PAUSE before START, or after STOP, flips `paused`. START resets it
   (`audio.c:64-67`), but the model should prove no sequence leaves `paused = 1` with nothing to unpause.
6. **Cart pulled mid-dump or mid-play.** `main.c:37` dumps with no insert check during the read. A pull gives
   open-bus garbage. The design says the CRC then won't match, the box beeps and waits for removal
   (`main.c:44-48`), then returns to `wait_insert` (`main.c:20`). Nothing tests this. Also the player keeps a
   **pointer** to the dump buffer (`nsf.c`: `p->data = prg`, no copy), and `main.c:66` only *queues* STOP before
   the next dump overwrites the same buffer. The model should check that **no render happens on a buffer that
   is being dumped into**, which means STOP must be processed before a new dump starts. On the real board the
   timing (at least 350 ms of `wait_insert`) makes this unlikely, but the module should make the ordering
   explicit.
7. **Pulled cart reads.** In `hardware/WIRING.md` only `/ROMSEL` has a pull-up; D0-D7 float when the cart is gone.
   The sim must return **random bytes, $FF, and the last byte read** (three modes), not just $FF. The dumper's
   mapper-size probes (`cart_detect_prg_size`) branch on what they read, so garbage could drive them into odd
   sizes or very long loops. Invariant: `cart_dump_prg` always returns within a bounded number of bus cycles,
   with `n <= out_cap`, and never writes past `out_cap`.

## Existing tools people use or compare

| Tool | Key features | Weaknesses for us |
|---|---|---|
| [anomalyco/tear](https://github.com/anomalyco/tear) | Model tests against the real app, controlled task ordering ("check-then-act races, lost updates"), shrinking, replay tokens, `--plant-bug` to prove a test catches a bug | TS/Rust/Swift only, no C or Python; 9 days old; tells agents to fetch and run a remote skill. Use the ideas, not the tool |
| [Hypothesis stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html) (`RuleBasedStateMachine`, `@rule`, `@invariant`, `@precondition`, `@initialize`) | Mature, shrinks to the shortest failing step list, example database replays failures, `@reproduce_failure` blob. [Rules are a restricted `@given`](https://hypothesis.works/articles/rule-based-stateful-testing/); prefer `@precondition` over `assume` | **Not installed here** (`import hypothesis` fails on Python 3.14). Latest is 6.177.1. Each step that goes through a subprocess is slow, see recommendation 2 |
| Hypothesis + C via FFI ([Paul Khuong's write-up](https://www.pvk.ca/posts/16/)) | Precedent for driving a C library's state from Hypothesis rules ("no backend for C, so drive it from Python") | Uses cffi. A ctypes DLL build under MSVC needs `__declspec(dllexport)` and a second CMake target |
| [Hypothesis settings and profiles](https://hypothesis.readthedocs.io/en/latest/tutorial/settings.html) | `register_profile`/`load_profile`, `--hypothesis-profile` on pytest; [`stateful_step_count` defaults to 50](https://hypothesis.readthedocs.io/en/latest/settings.html) | The default 100 examples × 50 steps is fine for CI; "thousands of orders" belongs in a separate, larger profile |
| This repo's existing pattern (`tests/test_e2e.py`: `subprocess.run(EXE ...)`; cross-check of 10,000 seeded writes per board in `test_core.c`) | Already used for differential checks; no new build target | Seeded loops don't shrink; one process per step would be slow |

## Recommendations: what to build

1. **Extract the state machine into `core/src/jukebox.c` as pure logic (allowed).** State: `INSERT_CART`, `DUMPING`,
   `UNKNOWN_WAIT_REMOVE`, `PLAYING`, `PAUSED`, `ERROR_WAIT_REMOVE`; track index; samples in track. Events: `CART_IN`,
   `CART_OUT`, `DUMP_DONE(n, crc)`, `BTN_PREV/PLAY/NEXT`, `RENDER_CHUNK(silent_secs)`, `TRACK_INIT_RESULT(ok)`. It
   takes its own small cart descriptor (`track_count`, `max_seconds`, `tracks`) so it doesn't include
   `firmware/src/cartdb.h`, which keeps `test_c05_firmware_cart_table_is_mapper0_only` and the committed
   `cartdb_gen.c` unchanged. It calls nothing; it returns *actions* (`START_TRACK i`, `STOP`, `BEEP_UNKNOWN`,
   `BEEP_ERROR`), so the host tests and, later, the firmware can carry them out. Add it to `nesjb_core`.
   Fix bugs 1, 3, 4 and 5 here: skip a track whose init fails (and if every track fails, go to `ERROR_WAIT_REMOVE` with
   a beep), unpause on NEXT/PREV, and ignore PLAY when nothing is loaded.
2. **One process per Hypothesis example, not per step.** Add `nesjb_render jukebox-sim <prg> <cart-json-entry>`,
   which reads one event per line on stdin and prints one JSON line of state per event (`state`, `track`,
   `paused`, `audio_running`, `actions`). It runs the **real** `nsf_start_song`/`nsf_render` for `START_TRACK` and
   `RENDER_CHUNK`, so "no stuck audio" is measured on real output (rms of the chunk, `nsf_silence_seconds`), not
   assumed. In Python, use `st.lists(st.one_of(...events...), max_size=60)`, run the sim once, then check every
   invariant on every output line. Hypothesis still shrinks the event list. A `RuleBasedStateMachine` that talks
   to a persistent subprocess over a pipe is optional. Use it only if the list version misses ordering bugs. No
   ctypes DLL.
3. **Invariants, checked after every step:**
   - `0 <= track < track_count` whenever a cart is loaded;
   - cart known, not paused, state `PLAYING` → the next render chunks are not silent for more than `3 s + 5 s`
     guard before an advance happens (no stuck audio), *and* a failed init is never the end state;
   - `CART_OUT` from any state → `INSERT_CART` within one step (after a STOP action if audio was running);
     `CART_IN` with an unknown or short CRC → `UNKNOWN_WAIT_REMOVE` + beep, then `CART_OUT` → `INSERT_CART`;
   - no `START_TRACK` and no render between a `CART_OUT` and the next `DUMP_DONE` (the buffer-ownership rule from bug 6);
   - the reference model's expected track after any NEXT/PREV/auto-advance sequence equals the C module's
     (Python keeps a tiny model: `track = (track ± 1) % n`, skipping failed tracks).
4. **A dumper model with pulls (allowed, real code).** Add a cart-pull mode to `host/cartsim.h`: after K bus reads
   (Hypothesis chooses K, mapper 0/1/2/3/4/7…, and open-bus mode random/$FF/last-byte), reads return garbage. Drive it
   from a `test_core.c` loop or a `nesjb_render dump-sim --pull-after K --open-bus MODE`. Invariants:
   `cart_dump_prg` terminates within a bounded number of reads, `n <= out_cap`, no write past `out_cap`, and the
   resulting CRC never matches a `carts.json` entry unless K is at least the full dump length.
5. **Harden `tools/gen_cartdb.py` (allowed) and test it with Hypothesis.** Reject track 255 (or set the player's
   `total_songs` to 256; pick one and say which in the SPEC). Bound `max_seconds` to `1..65535`, and plan for a
   minimum of something like 10 s so a bad entry can't machine-gun tracks. `@given(entry=st.fixed_dictionaries(...))`:
   every entry the tool accepts must open and play track 0 in `nesjb_render cart` without `init failed`.
6. **Prove the tests catch bugs, then keep CI fast.** Following tear's `--plant-bug` idea: in TESTS.md, record that
   each invariant fails on a planted mutant (drop the modulo, keep `paused` across NEXT, stop on a failed init,
   skip STOP on `CART_OUT`, dump past `out_cap`) and that Hypothesis shrinks it to 5 steps or fewer. Profiles in
   `tests/conftest.py`: `default` with `max_examples=200, stateful_step_count=50, deadline=None, derandomize=True`
   (deterministic gate; the pytest gate takes 6.8 s today, so keep it under +20 s) and `deep` with
   `max_examples=5000` via `--hypothesis-profile deep` for the "thousands of orders" run, done once and reported in
   TESTS.md. Pin `hypothesis==6.177.1` in `tools/requirements.txt` (not installed yet; run `pip install` first),
   and add `.hypothesis/` to `.gitignore`.

## For the plan step

- **Don't touch `firmware/`.** The test `test_c05_firmware_cart_table_is_mapper0_only` and the committed
  `firmware/src/cartdb_gen.c` must stay byte-identical. If the `gen_cartdb.py` validation change alters the
  generated C for the current `carts.json`, it's wrong; it should only reject more inputs.
- Keep all current tests and pinned hashes passing: 177 C, 42 pytest, and the `8873f0ed…` pipeline hash.
- Write SPEC criteria named for the invariants above (`test_c3x_*`) so TESTS.md can map them one to one.
- Pick and state the PAUSE-on-NEXT rule and the track-255 fix direction in SPEC.md; the model needs a definite answer.
- Add to the README roadmap step 2 firmware list: "firmware calls `core/src/jukebox.c` instead of its own state
  in `main.c`/`audio.c` (Volt, after #12)".
- Sentinel writes the tests; Patch fixes `jukebox.c` and `gen_cartdb.py`. Fixes to firmware wait for the hold to lift.
