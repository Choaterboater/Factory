# NES Cart Jukebox: SPEC

An ESP32-S3 box with a 72-pin NES cartridge slot and a speaker. Plug in a cart, and the box reads the
cart's PRG ROM, recognises the game, and plays its soundtrack by running the game's own sound driver
on an emulated 2A03 (6502 CPU + APU). Prior art: Retro Song Bird (Game Boy only, closed). No open NES
equivalent exists; see `docs/RESEARCH.md`.

This file has three parts:
- **Part C:** the current job: model-based tests for the jukebox player and dumper. The builder builds
  this part and the tester checks it. Criteria are numbered **27-52**.
- **Part A:** the MVP (NROM), criteria 1-9. Met; keep green.
- **Part B:** mapper playback (MMC1, UxROM, MMC3), criteria 1-26 of that part. Met; keep green. Its task
  list is done. Tests named `test_cNN_*` before this job refer to Part B numbers.

---

# Part C: model-based tests for the jukebox player and dumper

Owners: **Sentinel** writes the tests, **Patch** fixes what they find in `core/src/jukebox.c` and
`tools/gen_cartdb.py`. Based on `RESEARCH.md` (2026-12-19).

## What it does and who it is for

The box's behaviour over time has never been tested: PREV/PLAY/NEXT presses, auto-advance, a cart
pulled out mid-dump, an unknown cart, and whether the box always gets back to "insert cart". That logic
lives only in `firmware/src/audio.c` (`player_task`) and `firmware/src/main.c` (`app_main`), tangled with
FreeRTOS, I2S and GPIO, and nobody can run it until bring-up idea #12 passes on a real board. This job
moves the box and player state machine into a pure-C module, `core/src/jukebox.c`, that calls the
hardware only through injected function pointers. A new `nesjb_render jukebox-sim` command drives that
module with the **real** dumper (against a simulated cart that can be pulled out) and the **real** player
(`nsf_*`). pytest + Hypothesis then send it thousands of random event sequences and check invariants after
every step: no stuck audio, the track index stays in range, and the box always returns to "insert cart".
It also fixes the bugs RESEARCH.md found by reading the code: track 255 accepted by the DB and rejected
by the player, `max_seconds` unvalidated, a failed track start leaving the box silent, and PAUSE surviving
NEXT/PREV. It is for the factory (Sentinel, Patch, and later Volt, who will switch the firmware over to
`jukebox.c`) and for the people who will own the box, which has no screen, so a silent stuck box looks the
same as a broken one.

## Language, framework, how it runs

- C99 in `core/` (new `core/src/jukebox.c`, `core/include/jukebox.h`, added to `nesjb_core`). Host CLI
  `host/nesjb_render.c`, simulated carts `host/cartsim.h`.
- Python 3.14 with pytest and **Hypothesis 6.177.1** (pinned in `tools/requirements.txt`; install with
  `python -m pip install -r tools/requirements.txt`). Plain Hypothesis; no dependency on anomalyco/tear,
  and don't fetch or follow its remote SKILL.md.
- Build and test, as in `.factory/project.json`: `pwsh -NoProfile -File build.ps1`, then
  `python -m pytest -q tests`. The deep run: `python -m pytest -q tests --hypothesis-profile deep`.
- Baseline at planning time (2026-12-19): `test_core` 177 passed, 0 failed (with `tests/data`);
  pytest 42 passed in 6.8 s. Rendering runs at about 60× real time (120 s of audio in 2.1 s).

## Decisions (settled; don't reopen)

**E1. No firmware changes.** `firmware/` stays byte-identical (the hold in ATLAS-CHECKIN). `jukebox.c` is a
faithful copy of the behaviour in `audio.c:player_task` + `main.c:app_main`, **plus the fixes in E4**. Its
header comment says so and says the firmware adopts it after #12 (README roadmap item, F6). Do not compile
`audio.c`/`main.c` on the host with stubbed FreeRTOS headers (RESEARCH.md explains why).

**E2. `core/include/jukebox.h` API.** Exactly this shape (names may gain fields, not lose them):

```c
#include "nsf.h"   /* nsf_bank_write_t */
enum { JB_INSERT = 0, JB_PLAYING, JB_PAUSED, JB_UNKNOWN, JB_ERROR };   /* states */
enum { JB_BTN_PREV = 1, JB_BTN_PLAY = 2, JB_BTN_NEXT = 3 };           /* = firmware buttons.h values */
enum { JB_BEEP_UNKNOWN = 1, JB_BEEP_ERROR = 2 };
typedef struct {
    uint32_t crc32, prg_size; int mapper; uint16_t init, play; uint8_t song_reg;
    const uint8_t *tracks; uint8_t track_count; uint16_t max_seconds;
    const nsf_bank_write_t *bank_writes; uint8_t n_bank_writes;
} jb_cart_t;
typedef struct {
    void *ctx;
    long (*dump)(void *ctx, uint32_t *crc_out);               /* bytes dumped (>0) or <0 error */
    int  (*open)(void *ctx, const jb_cart_t *cart, size_t prg_len); /* NSF_OK or an NSF_ERR_* */
    int  (*start)(void *ctx, int song);                       /* NSF_OK or an NSF_ERR_* */
    void (*stop)(void *ctx);
    void (*beep)(void *ctx, int kind);
} jb_ops_t;
typedef struct {
    jb_ops_t ops; const jb_cart_t *db; unsigned db_count; uint32_t rate;
    int state; const jb_cart_t *cart; int track; uint32_t track_samples; int loaded;
} jb_t;
void jb_init(jb_t *jb, const jb_ops_t *ops, const jb_cart_t *db, unsigned db_count, uint32_t rate);
void jb_cart_in(jb_t *jb);
void jb_cart_out(jb_t *jb);
void jb_button(jb_t *jb, int btn);
int  jb_audio_running(const jb_t *jb);                        /* 1 only in JB_PLAYING */
void jb_rendered(jb_t *jb, uint32_t n_samples, float silence_seconds);
```
`jukebox.c` includes nothing from `firmware/` and calls no `nsf_*` function itself; all effects go through
`ops`. `track` is the index into `cart->tracks` (−1 when no cart is loaded); the song number is
`cart->tracks[track]`.

**E3. The state machine.** `loaded` is 1 between a successful `open` and the next `stop`.
- `jb_cart_in`: only in `JB_INSERT` (ignored with no `ops` call in any other state). Calls `dump` once.
  The cart is **known** iff `n > 0` and a DB entry has `crc32 == crc` **and** `prg_size == n` (first match).
  Unknown → `JB_UNKNOWN`, one `beep(JB_BEEP_UNKNOWN)`. Known → `open(cart, n)`; if that fails, or
  `track_count == 0` → `JB_ERROR`, one `beep(JB_BEEP_ERROR)`. Otherwise start at track 0 (the start rule).
- **Start rule** (initial load, NEXT, PREV, auto-advance), with direction `d` (+1, or −1 for PREV) and
  target `t`: try `start(tracks[t])`; on failure try `t+d`, wrapping modulo `track_count` (use
  `(t + d + n) % n`), up to `track_count` attempts in total. The first success → `JB_PLAYING`, `track` =
  that index, `track_samples = 0`. All fail → `stop()`, `loaded = 0`, `JB_ERROR`, one
  `beep(JB_BEEP_ERROR)`. Never stays in PLAYING on a failed start.
- `jb_button`: only in `JB_PLAYING`/`JB_PAUSED`; ignored with no `ops` call in the other states.
  PLAY toggles PLAYING ↔ PAUSED with no `ops` call. NEXT → start rule with `t = track+1`, `d = +1`.
  PREV → `t = track−1` (wrapping, so track 0 → `track_count−1`), `d = −1`. NEXT and PREV **unpause**:
  from PAUSED they end in PLAYING (or ERROR).
- `jb_rendered(n, sil)`: ignored unless `JB_PLAYING`. `track_samples += n`; then if
  `(sil > 3.0f && track_samples > 5*rate) || track_samples > max_seconds*rate` → start rule with
  `t = track+1`, `d = +1`. (Same condition as `audio.c`.)
- `jb_cart_out`: from any state → if `loaded`, `stop()` once; then `JB_INSERT`, `cart = NULL`,
  `track = −1`, `track_samples = 0`. In `JB_INSERT` it does nothing.

**E4. Bugs fixed and rules chosen** (RESEARCH.md pain points 1-6): a failed start skips forward/back
instead of going silent; all-fail and open-fail go to `JB_ERROR` with a new error beep instead of a
silent dead box; NEXT/PREV unpause; PLAY outside PLAYING/PAUSED is ignored; `stop` always happens before
the next `dump` (buffer ownership). **Track 255:** the DB rejects it (tracks are `0..254`); the player is not
changed. **`max_seconds`:** `gen_cartdb.validate` requires an `int` (not `bool`) in `10..3600`, default 150.

**E5. `gen_cartdb.validate` raises only `CartDbError`** for any JSON-shaped input (dict/list/str/int/float/
bool/None at any position): a non-dict top level or entry, `mapper`/`prg_size`/`tracks` items that are
`bool` or `float`, `max_seconds` of the wrong type, and so on. For the current `carts.json` its output and
`render_c` text are unchanged (Part B criterion 5 must still hold).

**E6. `host/cartsim.h` pull model.** Add to `cartsim_t`: `uint32_t reads` (count of `sim_read` calls since
init), `uint32_t pull_after` (`0xFFFFFFFF` = never), `int open_bus` (`CARTSIM_OB_FF`, `_RAND`, `_LAST`),
`uint32_t rng`, `uint8_t last`. Read number `k` (0-based) with `k >= pull_after` returns open bus: `$FF`; the
next xorshift32 byte of `rng` (a seed of 0 is replaced by 1); or the last byte the bus returned. Writes
after the pull are ignored. `pulled` = `pull_after < reads` once the dump returns. With `pull_after` never
set, behaviour and all existing dumper tests are unchanged.

**E7. `nesjb_render jukebox-sim DBFILE ROM0.nes [ROM1.nes ... ROM7.nes]`.** Dispatch it **before** the
generic `load_file(argv[2])` in `main` (argv[2] is a text file here). ROMs are iNES files; the dump uses the
mapper from the header (standing in for the firmware's future fingerprint lookup). The dump buffer is
512 KiB with 64 canary bytes after it.
- **DBFILE**: one entry per line, `#` lines and blank lines ignored, at most 16 entries:
  `CRC32HEX PRG_SIZE MAPPER INITHEX PLAYHEX REG MAX_SECONDS TRACKS WRITES`, e.g.
  `82775A7A 16384 0 C017 C034 A 1 0,1,255 -`. `TRACKS` is comma-separated decimal 0-255 (1-64 items),
  `WRITES` uses the `cart` command's `ADDR=VAL,...` / `-` syntax (reuse `parse_writes`). No range checks
  on INIT/PLAY/MAX_SECONDS (1-65535) beyond parsing: the sim must accept entries the player will reject.
  A malformed line → exit 2, message on stderr, no stdout.
- **stdin**: one event per line: `IN ROM PULL OPENBUS SEED` (`ROM` = 0-based index into the ROM args, or
  `junk` = 32 KiB of xorshift32 bytes from `SEED`, mapper 0; `PULL` = reads before the cart is pulled, or
  `-`; `OPENBUS` = `FF`|`RAND`|`LAST`; `SEED` = decimal), `OUT`, `PREV`, `PLAY`, `NEXT`,
  `RENDER CHUNKS` (1-100000; each chunk: if `jb_audio_running`, `nsf_render` 256 samples, then
  `jb_rendered(256, nsf_silence_seconds())`; if not running, the chunk renders nothing). A bad line → exit
  2, message on stderr.
- **ops**: `dump` runs `cart_dump_prg` (mapper from the header, size auto) on a fresh `cartsim` with the
  event's pull settings and returns `crc32_buf`; `open` calls `nsf_open_cart_ex` on the dump buffer;
  `start` calls `nsf_start_song`; `stop` unbinds; `beep` records. The sim keeps `bound` (1 after a good
  `open`, 0 after `stop`) and counts **violations**: `dump` while bound, `start` or a render while not
  bound, or a canary byte changed. Each violation also prints one line to stderr.
- **stdout**: exactly one JSON line per event, plus one extra line with `"auto": true` and `"ev": "OUT"`
  right after an `IN` whose dump was pulled (the sim calls `jb_cart_out` itself, as `cartbus_inserted()`
  would report). Keys, in this order: `step` (0-based, counts output lines), `ev` (`IN`, `OUT`, `PREV`,
  `PLAY`, `NEXT`, `RENDER`), `auto` (bool), `state` (`INSERT`, `PLAYING`, `PAUSED`, `UNKNOWN`, `ERROR`),
  `track` (int, −1 if none), `song` (int, −1 if none), `tracks` (int, 0 if none), `track_samples`,
  `silence` (3 decimals), `bound` (bool), `audio` (bool), `rendered` (samples rendered in this event),
  `actions` (list of strings in call order: `DUMP`, `OPEN ok`/`OPEN err -3`, `START 1 ok`/`START 255 err -4`
  with the song number, `STOP`, `BEEP UNKNOWN`, `BEEP ERROR`), `violations` (running total), and for `IN`
  events only `dump`: `{"n": 65536, "crc32": "15571CD0", "pulled": false, "reads": 70123}`.
  At EOF exit 0.

**E8. Python side.** `tests/jbsim.py`: writes a DBFILE from entries, runs the sim once per example with
the whole event list on stdin (one process per example, not per step), parses the lines. `tests/jbmodel.py`:
an independent pure-Python reference of E3 that, given the DB and the event list, predicts `state`,
`track`, `track_samples` for every output line. It learns only the dump result (`n`, `crc32`, `pulled`)
from the sim output. It predicts `open` fails iff the entry's init or play is below `$8000`, and `start`
fails iff the song is 255 (the only failing song the test DBs use; songs 0-2 start on all four demos).
`tests/conftest.py` registers Hypothesis profiles: `default` (`max_examples=100, deadline=None,
derandomize=True, suppress_health_check=[HealthCheck.too_slow]`, loaded by default) and `deep`
(`max_examples=5000`, same otherwise). Don't use the function-scoped `tmp_path` fixture inside `@given`
(Hypothesis health check); use `tmp_path_factory` or `tempfile`. Add `.hypothesis/` to `.gitignore`.

**E9. The Hypothesis strategies** (in `tests/test_model_jukebox.py`):
- DB: for each of the four demo `.nes` fixtures draw `present` (bool), `tracks` (1-4 items from
  `[0, 1, 2, 255]`), `max_seconds` from `[1, 2]`, `size_ok` (bool; false writes `prg_size` × 2),
  `open_ok` (bool; false writes INIT `7000`). Init/play/reg/writes come from `carts.json`.
- Events: `st.lists(event, max_size=40)`, event = one of `IN` (ROM `0-3` or `junk`; PULL `None` or
  `0..70000`; OPENBUS from the three; SEED `0..2**31`), `OUT`, `PREV`, `PLAY`, `NEXT`, `RENDER 1..200`.
  `max_seconds` ≤ 2 means the time limit always fires before the 5 s silence rule, so the model can predict
  `track_samples` exactly; the silence rule is proven in C (criterion 33).

## Features

- **F1. `core/src/jukebox.c`:** the state machine of E2-E4, in `nesjb_core`, with C unit tests on fake ops.
- **F2. Pullable simulated cart + `jukebox-sim`:** E6 and E7.
- **F3. Model-based pytest suite:** E8-E9, the invariants below, pinned `@example`s, both profiles.
- **F4. Dumper under pulls (C):** a seeded `test_core` loop over every dumper mapper with pulls and canaries.
- **F5. `gen_cartdb.py` hardening + a Hypothesis test for it:** E4, E5.
- **F6. Docs and proof:** README (status row, roadmap firmware item), TESTS.md mutation and deep-run record.

## Acceptance criteria

Run from the project folder. "build" = `pwsh -NoProfile -File build.ps1`, "pytest" =
`python -m pytest -q tests`, after `python -m pip install -r tools/requirements.txt`. "The sim" =
`build/nesjb_render.exe jukebox-sim`. New C tests print a criterion tag (`c33`) in their failure text; new
pytest tests are named `test_c<N>_*`.

**Build and regression**
27. build exits 0 with no new /W4 warnings in `core/`, `host/` or `tests/`; ctest 1/1. `test_core` reports
    `0 failed` and more than 177 passed (with `tests/data`). `CMakeLists.txt` sets a ctest `TIMEOUT` of 300 s
    on the `core` test.
28. pytest passes, including all 42 tests that existed before, with the NROM hash `8873f0ed…690e9` and the
    three Part B pinned hashes unchanged. The default-profile pytest run takes under 60 s wall time on
    this machine (record the time in TESTS.md).
29. `git diff --stat -- firmware/` is empty. `python tools/gen_cartdb.py carts.json <tmp>.c` produces the
    same text as `firmware/src/cartdb_gen.c` apart from line endings.
30. `tools/requirements.txt` pins `hypothesis==6.177.1` (and keeps `py65==1.2.0`); `.gitignore` has
    `.hypothesis/`.

**jukebox.c unit tests (F1)**: `test_core` cases using fake ops that record calls and return scripted results:
31. Load and lookup: a dump returning a DB CRC with the matching size → calls `DUMP, OPEN, START tracks[0]`
    in that order, state PLAYING, track 0. Same CRC with a different size, or `n <= 0` → UNKNOWN with exactly
    one `BEEP UNKNOWN` and no `open`. `open` failing → ERROR, one `BEEP ERROR`, no `start`, no `stop`.
    `jb_cart_in` in PLAYING, PAUSED, UNKNOWN or ERROR → no call, state unchanged.
32. Buttons, 3 tracks: NEXT ×3 from track 0 visits 1, 2, 0; PREV from 0 → 2. PLAY → PAUSED (no call);
    NEXT from PAUSED → PLAYING on the next track; PREV from PAUSED → PLAYING. Any button in INSERT, UNKNOWN
    or ERROR → no call, state unchanged.
33. Auto-advance boundaries at rate 44100, chunks of 256: `max_seconds = 1` → no advance after 172 chunks
    (44,032 samples), advance after the 173rd (44,288 > 44,100). With `max_seconds = 60` and silence 3.01:
    no advance after 861 chunks (220,416), advance after the 862nd (220,672 > 220,500); with silence exactly
    3.0 for 1,000 chunks, no advance. After an advance `track_samples` is 0. `jb_rendered` in PAUSED or
    INSERT changes nothing.
34. Skip rule, tracks `[a, b, c]`: start of `a` fails → plays `b` (actions `START a err, START b ok`).
    PREV from `c` with `b` failing → plays `a`. Auto-advance from `c` with `a` failing → plays `b`. All three
    failing on load → exactly 3 `start` calls, then `STOP`, `BEEP ERROR`, state ERROR, `loaded` 0.
35. Cart out: from PLAYING and from PAUSED → exactly one `stop`, state INSERT, track −1. From UNKNOWN,
    ERROR and INSERT → no `stop`. After `jb_cart_out`, a new `jb_cart_in` calls `dump` with `loaded` 0.

**Simulator (F2)**
36. With a DBFILE built from `carts.json` (max_seconds 1) and the four demo fixtures in the order
    nrom, mmc1, uxrom, mmc3 (ROM 0-3 in every test), stdin `IN 0 - FF 0`, `RENDER 10`, `NEXT`, `PLAY`,
    `RENDER 5`, `PREV`, `OUT` gives 7 lines with states PLAYING (track 0), PLAYING (`rendered` 2560),
    PLAYING (track 1), PAUSED, PAUSED (`rendered` 0), PLAYING (track 0), INSERT (`STOP` in actions); the `IN` line's `dump` has `n` 16384, `crc32` `82775A7A`, `pulled` false; `violations` 0 on every line.
37. `IN 1 0 FF 0` (pulled before the first read) gives an `IN` line with `pulled` true and state UNKNOWN
    and `BEEP UNKNOWN`, followed by an `auto` OUT line with state INSERT. `IN junk - FF 7` → UNKNOWN; then
    `OUT` → INSERT.
38. A DBFILE line with too few fields, a bad hex CRC, or a TRACKS item of 256, and a stdin line `JUMP` or
    `RENDER 0`, each exit with code 2 and a message on stderr.
39. Without any pull settings, every existing `dump-sim` output and dumper test is unchanged (covered by
    criteria 27-28); the `reads` value for `IN 0 - FF 0` is the same on two runs.

**Model-based suite (F3)**: `tests/test_model_jukebox.py`, default profile. Every invariant is checked on
**every** output line of every example; a failure message prints the event list and the line.
40. **Track in range:** in PLAYING/PAUSED `0 <= track < tracks` and `song == db tracks[track]`; otherwise
    `track == -1`.
41. **Ownership:** `bound == (state in {PLAYING, PAUSED})`, `audio == (state == PLAYING)`, and
    `violations == 0` on every line.
42. **No stuck audio:** in PLAYING, the most recent `START` action is `ok`;
    `track_samples <= max_seconds * 44100`; and not (`silence > 3.0` and `track_samples > 220500`). A
    RENDER event that starts and ends in PLAYING has `rendered == 256 * CHUNKS`.
43. **Back to insert cart:** every `OUT` line (manual or auto) has state INSERT, with `STOP` in its actions
    iff the previous line's state was PLAYING or PAUSED. A pulled dump is always followed by an auto OUT
    line. For every generated sequence, the sim run on that sequence plus a final `OUT` ends in INSERT.
44. **Dump results:** an `IN` that was handled has exactly one `DUMP`; with PULL `-` on ROM `i`, `n` and
    `crc32` equal the fixture's PRG size and `zlib.crc32` of its PRG. If `pulled` is true and the CRC is
    not the fixture's true CRC, the state is UNKNOWN. UNKNOWN entries carry exactly one `BEEP UNKNOWN`,
    ERROR entries exactly one `BEEP ERROR`. An `IN` outside INSERT has no actions and no state change.
45. **Model agreement:** `state`, `track` and `track_samples` equal `tests/jbmodel.py`'s prediction on
    every line.
46. **Pinned examples:** the property test carries `@example`s that always run: (a) known cart, NEXT,
    PLAY, NEXT (unpause); (b) PREV from track 0; (c) RENDER past `max_seconds` on the last track (wrap);
    (d) tracks `[255, 0]` (skip); (e) tracks `[255, 255]` (ERROR); (f) `open_ok` false (ERROR);
    (g) `size_ok` false (UNKNOWN); (h) pull at read 1000 with each OPENBUS mode; (i) `junk`;
    (j) IN, OUT, IN on the same ROM (STOP before the second DUMP).

**Dumper under pulls (F4)**
47. A `test_core` loop over the 17 existing dumper cases (mapper and size, as in `test_dumper`) × PULL in
    {0, 1, 100, 4096, size/2, size−1, never} × the three OPENBUS modes, with `out_cap` = 512 KiB and also
    `out_cap` = 16 KiB, into a buffer followed by 64 canary bytes: `cart_dump_prg` returns; the result is
    `<= out_cap` (or a negative error); no canary changes; `reads <= 4,194,304` (8× the 512 KiB maximum; if an unpulled dump already needs
    more, report it instead of raising the bound); with PULL never and
    `out_cap` 512 KiB the dump equals the ROM. It prints mapper, size, pull, mode and cap on failure.

**Cart DB (F5)**
48. pytest: `validate` rejects a track 255, `max_seconds` of 9, 3601, `"120"`, `true` and `null`, `mapper`
    `true` and `1.0`, a `tracks` item `true`, an entry that is a list, and a top-level list, each with
    `CartDbError`. It accepts `max_seconds` 10 and 3600, and a missing `max_seconds` gives 150.
49. Hypothesis (default profile): for any JSON value as the whole DB, and for a valid `carts.json` entry with
    one field replaced by any JSON value (`st.recursive` over None/bool/int/float/str, lists and dicts),
    `validate` either returns or raises `CartDbError`, never another exception. Every accepted entry has
    tracks in `0..254`, `max_seconds` in `10..3600`, an int mapper in {0, 1, 2, 4}.

**Proof and docs (F6)**
50. **Mutation run** recorded in TESTS.md: the tester applies each mutant to `jukebox.c` (or `cartdump.c`
    for M7), rebuilds, runs build + pytest, records the result, and reverts. M1 PREV computes `(track-1) %
    n` without `+ n`; M2 NEXT/PREV keep PAUSED; M3 a failed start leaves state PLAYING; M4 `jb_cart_out`
    skips `stop`; M5 auto-advance doesn't reset `track_samples`; M6 lookup ignores `prg_size`; M7
    `cart_dump_prg` writes one byte past `out_cap`. Each mutant makes build or pytest fail. For M1-M6 the
    shrunk Hypothesis falsifying example has at most 6 events (quoted in TESTS.md).
51. **Deep run:** `python -m pytest -q tests --hypothesis-profile deep` passes; TESTS.md records its wall
    time and the number of examples run for the jukebox property.
52. README: the status table has a row for `core/src/jukebox.c` (host-tested state machine, not yet used by
    the firmware); roadmap step 2's firmware list gains "firmware calls `core/src/jukebox.c` instead of its
    own state in `main.c`/`audio.c`, with a distinct error beep (Volt, after #12)"; the build section shows
    the `pip install -r tools/requirements.txt` step and the deep-profile command. `jukebox.c`'s header
    comment names the firmware functions it mirrors and the E4 differences.

## Task list for the builder

1. `core/include/jukebox.h`, `core/src/jukebox.c` per E2-E4; add to `nesjb_core`. Fake-ops tests in
   `test_core.c` (criteria 31-35). Add the ctest TIMEOUT (27).
2. `host/cartsim.h` pull model (E6) and the `test_core` pull loop (47). Confirm existing dumper tests unchanged.
3. `nesjb_render jukebox-sim` (E7): DBFILE parser, event loop, ops, violation counting, JSON lines.
   Criteria 36-39 as pytest tests in `tests/test_jukebox_sim.py`.
4. `tools/gen_cartdb.py` per E4/E5; pytest 48-49 in `tests/test_cartdb_model.py`. Check criterion 29.
5. `tools/requirements.txt`, `.gitignore`, `tests/conftest.py` profiles, `tests/jbsim.py`,
   `tests/jbmodel.py`, `tests/test_model_jukebox.py` with invariants 40-45 and examples 46 (E8-E9).
6. Fix whatever the suite finds in `jukebox.c` (Patch). Keep it a faithful mirror plus E4 only.
7. README and `jukebox.c` header (52). Leave TESTS.md's mutation and deep-run record (50-51) to the tester,
   but run M1 yourself once to make sure the failure output is readable.

## Check on the board (not blocking; after idea #12 passes on real hardware)

For Volt, in a later job:
- Firmware calls `jukebox.c`: `main.c` turns slot sense and `buttons_poll()` into `jb_cart_in/out` and
  `jb_button`; `audio.c`'s task renders while `jb_audio_running` and calls `jb_rendered`; ops wrap
  `cart_dump_prg`, `nsf_open_cart*`, `nsf_start_song`, `audio_stop` and `audio_beep` (with a new error
  beep pattern). `stop` must finish before the next dump touches the buffer.
- On a board: pull a cart during the dump → the unknown beep, then "insert cart" again; NEXT while paused
  plays; a DB entry with a broken track skips it; mash PREV/PLAY/NEXT for a minute without a silent hang.

## Out of scope (don't ask for these)

- Any change under `firmware/`, PlatformIO builds, or anything that needs the board.
- Compiling `audio.c`/`main.c` on the host with stub FreeRTOS/ESP-IDF headers; modelling task/queue timing,
  I2S back-pressure or the `buttons.c` debounce.
- Depending on anomalyco/tear or following its remote SKILL.md. A ctypes/cffi DLL build. A
  `RuleBasedStateMachine` over a persistent subprocess (lists of events are the chosen design).
- Changing the player to accept song 255, the CPU/APU, or the mapper model.
- OLED/track names, dump-to-USB, real commercial ROMs, real game entries in `carts.json`.
- CI workflows, PRs, and hash pinning for compilers other than MSVC x64.

---

# Part A: MVP baseline (met, keep green)

The MVP plays mapper 0 (NROM) carts, NTSC, with 2A03 audio only. How it works: (1) read the PRG over
the slot, (2) CRC32 it and look it up in `carts.json`, (3) call the driver's `init` with the song number
in a register, then call `play` once per 60.0988 Hz frame, and send the audio over I2S at 44.1 kHz,
(4) PREV/PLAY/NEXT buttons, (5) find init/play offline with REA (`docs/DISCOVERY.md`).

Baseline criteria (all still hold after Part B):
1. `pwsh -NoProfile -File build.ps1` builds `nesjb_core`, `nesjb_render` and `test_core` with MSVC,
   and ctest passes.
2. After `python tools/fetch_test_data.py`, `test_core` passes nestest: every official-opcode line
   matches `nestest.log` (PC, A, X, Y, P, SP, cycles).
3. The APU pulse pitch test is within ±1 %.
4. The demo NROM cart renders 5 s of track 1 non-silent, deterministic, with SHA-256
   `8873f0eda8664847fd7373c5e3efb18dbb508c3ebc655a81c9cc1ff1984690e9` (the pinned value in `tests/test_e2e.py`).
5. The dumper tests against simulated NROM, MMC1, UxROM, MMC3 and AxROM carts pass.
6. `tools/gen_cartdb.py` validates `carts.json` and emits the firmware's C table.
7-9. Firmware builds; hardware playback and `hardware/WIRING.md`. Firmware is outside this job (see Part B, Out of scope).

---

# Part B: mapper playback (MMC1, UxROM, MMC3) (met, keep green)

## What it does and who it is for

Cart owners who plug a game into the jukebox want to hear its music. Most NES games use a mapper, and
NROM is a small minority (RESEARCH.md, "Why mappers matter": mappers 0-4 plus 69 cover about 79 % of the
library). The dumper in `core/src/cartdump.c` already reads MMC1, UxROM and MMC3 boards. The player in
`core/src/nsf.c` can't run them: `nsf_open_cart` rejects any PRG that isn't 16 or 32 KiB, and
`nsf_mem_write` drops every write at $8000+, so a game's bank switches do nothing. This job adds a small
PRG-only mapper model to the player for mappers 1, 2 and 4, plus a way to say in `carts.json` which bank
the sound driver needs. It proves the result on the PC with original banked demo carts that only play
the right notes when bank switching works. Everything is host-side (core, CLI, tools and tests). The
firmware change is written down as a follow-up and not built (RESEARCH.md recommendation 5).

## Language, framework, how it runs

- C99 in `core/` (portable, shared with the firmware later). The host CLI is `host/nesjb_render.c`.
  Python 3 for `tools/` and the pytest end-to-end tests.
- Build and test: `pwsh -NoProfile -File build.ps1` (MSVC + Ninja + ctest), then
  `python -m pytest -q tests`. Both are in `.factory/project.json`.
- Baseline at planning time (2026-12-18): `test_core` reports 62 passed, 0 failed (nestest skipped
  without data), and pytest reports 12 passed.

## Decisions (settled; don't reopen)

These are the rules that would otherwise be argued about in review.

**D1. Mapper model lives in the player and writes the existing `bank[8]` slots.** Every bank size
(MMC1 16/32 KiB, UxROM 16 KiB, MMC3 8 KiB) is a multiple of 4 KiB. A register change recomputes
`p->bank[0..7]` (4 KiB slots at $8000 + i·$1000), and `rom_byte` stays unchanged (RESEARCH.md table row
`nsf_player_t.bank[8]`). Put the model in a new `core/src/mapper.c` with `core/include/mapper.h`, and add
it to `nesjb_core` in `CMakeLists.txt`. `host/cartsim.h` keeps its own independent decoding, so the
two implementations can be cross-checked (feature F5). Don't make cartsim call the new code.

**D2. Write routing.** In cart mode, every CPU write to $8000-$FFFF goes to the mapper. In NSF mode
(`!cart_mode`), writes to $8000+ stay ignored. For mapper 0, writes to $8000+ are ignored, so the
NROM path is unchanged.

**D3. Register behaviour, PRG side only.**
- **MMC1 (mapper 1).** Writes with bit 7 set clear the shift register and OR the control register
  with $0C. Otherwise, shift in bit 0, LSB first, and on the 5th write store the value in the register
  selected by address bits 13-14 ($8000 control, $A000 CHR0, $C000 CHR1, $E000 PRG). PRG mode is
  control bits 2-3, and the PRG bank is register bits 0-3 (bit 4 is ignored, and WRAM stays enabled).
  Let `inner = min(prg_len/16K, 16)`. For 512 KiB (SUROM) only, `outer = (CHR0 >> 4) & 1` selects a
  256 KiB half, and otherwise outer = 0. Modes 0/1: 32 KiB at $8000 = 16 KiB banks
  `outer·16 + ((bank & ~1) % inner)` and the next one. Mode 2: $8000 = `outer·16 + 0`, and
  $C000 = `outer·16 + bank % inner`. Mode 3: $8000 = `outer·16 + bank % inner`, and
  $C000 = `outer·16 + inner − 1`. This matches `sim_off` in `host/cartsim.h` exactly.
- **MMC1 RMW quirk.** MMC1 ignores a write that comes on the cycle right after another write
  (RESEARCH.md pitfall 1). It is implemented like this:
  (a) In `core/src/cpu6502.c`, every **memory** read-modify-write instruction (INC, DEC, ASL, LSR, ROL,
  ROR in all memory modes, plus the unofficial DCP, ISC, SLO, RLA, SRE, RRA cases) writes the
  **unmodified value first**, then the new value, as the real 6502 does.
  (b) Add `uint8_t rmw_second;` to `cpu6502_t`. It is 1 only for the duration of the second write.
  (c) MMC1 ignores a CPU write while `p->cpu.rmw_second` is 1. Nothing else in `cpu6502.c` changes.
  Direct `nsf_mem_write` calls (tests) and injected bank writes (D5) never set the flag.
- **UxROM (mapper 2).** Any write at $8000+ sets the bank to `value % (prg_len/16K)`. $8000-$BFFF holds
  that 16 KiB bank, and $C000-$FFFF holds the last bank. The **CPU value wins**: no bus-conflict AND in
  the player (RESEARCH.md pitfall 3). The dumper keeps its AND.
- **MMC3 (mapper 4).** Only $8000-$9FFF is decoded. An even address sets bank-select, and an odd address
  stores into R[select & 7]. Let `nb8 = prg_len/8K`. PRG mode is select bit 6. Mode 0: $8000 = R6,
  $A000 = R7, $C000 = nb8−2, $E000 = nb8−1. Mode 1: $8000 = nb8−2, $A000 = R7, $C000 = R6,
  $E000 = nb8−1. R6/R7 are taken `& 0x3F` then `% nb8`. Writes to $A000-$FFFF (mirroring, $A001
  PRG-RAM protect, IRQ registers) are accepted and ignored (RESEARCH.md pitfall 4).
- **Power-on state** (the player picks it; RESEARCH.md pitfall 2). MMC1: control $0C (mode 3), CHR0 0,
  PRG 0, shift empty. UxROM: bank 0. MMC3: select 0, R6 0, R7 1. `nsf_start_song` resets the mapper to
  this state on every call, so each track's render doesn't depend on the previous one.

**D4. API.** Keep `nsf_open_cart(...)` with its exact current signature and behaviour (mapper 0). Add:
```c
typedef struct { uint16_t addr; uint8_t value; } nsf_bank_write_t;
#define NSF_MAX_BANK_WRITES 8
typedef struct {
    int mapper;                 /* 0, 1, 2 or 4 */
    uint16_t init_addr, play_addr;
    uint8_t song_reg;           /* NSF_SONG_REG_A/X/Y */
    const nsf_bank_write_t *bank_writes; /* may be NULL */
    uint8_t n_bank_writes;      /* 0..NSF_MAX_BANK_WRITES */
} nsf_cart_cfg_t;
int nsf_open_cart_ex(nsf_player_t *p, const uint8_t *prg, size_t prg_len,
                     const nsf_cart_cfg_t *cfg, uint32_t sample_rate);
```
`nsf_open_cart` becomes a wrapper that calls it with mapper 0 and no bank writes. The player **copies**
the bank writes into `nsf_player_t`, so the caller's array can go away. Return codes: new
`NSF_ERR_MAPPER = -6` for a mapper other than 0/1/2/4, or for more than 8 bank writes. `NSF_ERR_SIZE`
for a bad size. `NSF_ERR_ADDR` for init/play below $8000 or a bank-write address below $8000.
Valid sizes: mapper 0 = 16 or 32 KiB. Mappers 1, 2, 4 = a power of two from 32 KiB to 512 KiB.

**D5. Bank writes (`carts.json` field `bank_writes`).** This is an ordered list of mapper writes the
game's own NMI does before `JSR play`, so a driver that lives in a switchable bank is mapped in
(RESEARCH.md pitfall 5). The player applies the list **straight to the mapper** (not through the CPU,
not subject to the MMC1 RMW rule) after the power-on reset and before INIT, and again before every
**new** PLAY call. It does not apply them when PLAY is still running from the previous frame
(`in_play`). It doesn't restore any state after the call. JSON form:
`"bank_writes": [["8000", "06"], ["8001", "05"]]`, an array of `[addr_hex, value_hex]` pairs.
`addr` is in $8000-$FFFF, `value` is in $00-$FF, there are at most 8 pairs, and the field is optional
(missing or `[]` means no writes). A field that is present must be a list.

**D6. carts.json and the firmware table.** `gen_cartdb.validate` accepts mappers {0, 1, 2, 4} with the
D4 size rules, and validates `bank_writes`. `render_c` (the firmware table) emits **only mapper-0
entries** and keeps its current struct and format, because the firmware is NROM-only until board
bring-up (ATLAS-CHECKIN 2026-12-11). Nothing under `firmware/` changes. `"schema"` stays 1.

**D7. CLI.** Change `nesjb_render cart` to
`cart PRG INIT PLAY REG SONG SECONDS OUT.wav [MAPPER [WRITES]]`.
- `MAPPER` is decimal. If it is left out, use the iNES header's mapper, or 0 for a raw `.prg`.
- `WRITES` is a comma list `ADDR=VAL` in hex (e.g. `8000=06,8001=05`), or `-` for none.
- With 9 arguments it behaves byte-for-byte as today.
- `info` and `dump-sim` are unchanged.
- A bad `MAPPER` or bad `WRITES` prints an error to stderr and exits with code 2.

**D8. Demo carts are ours, not commercial.** `tools/make_demo_rom.py` also writes `demo_mmc1`,
`demo_uxrom` and `demo_mmc3` (`.nes` and `.prg`), each 64 KiB PRG plus 8 KiB CHR, with an iNES header
whose mapper is 1, 2 and 4. The NROM output stays byte-identical. Shared layout:
- The driver code (reset, nmi, init, play) and the vectors sit in the **fixed** bank (MMC1/UxROM:
  last 16 KiB at $C000; MMC3: last 8 KiB at $E000). The driver logic is the existing one, with
  `songbase`, `notes_lo` and `notes_hi` read from **$8000** (the switchable window).
- The **real** tables are in one switchable bank: MMC1 16 KiB bank 2, UxROM 16 KiB bank 2, MMC3
  8 KiB bank 5.
- A **decoy** bank with the same table layout sits at the power-on bank (MMC1/UxROM bank 0, MMC3
  8 KiB bank 0). Its notes are the real periods halved (one octave up), so a missing bank switch is
  audible and measurable instead of silent. Every other bank is filled with $FF.
- How each demo selects the real bank:
  - **MMC1:** INIT stores the song number (A) to zero page first, then selects the bank with CPU
    writes: first `INC` on a fixed-bank ROM byte that holds $FF
    (the MMC1 reset idiom), then 5× `STA $E000` / `LSR A` with A = 2. No `bank_writes`.
  - **UxROM:** the NMI does `LDA #2; STA banktable+2` before `JSR play`, where `banktable` is the bytes
    00 01 02 03 in the fixed bank (bus-conflict safe). `carts.json` gets
    `bank_writes: [["<banktable+2>", "02"]]`.
  - **MMC3:** the NMI does `LDA #6; STA $8000; LDA #5; STA $8001` before `JSR play`. `carts.json` gets
    `bank_writes: [["8000","06"],["8001","05"]]`.

Commit the generated demo files to `tests/fixtures/` next to `demo_nrom.*`, and add a `carts.json`
entry for each one (CRC from `nesjb_render info`, init/play from the script's JSON output, tracks
[0, 1, 2]).

## Features

- **F1. Mapper model** (`core/src/mapper.c`). MMC1, UxROM and MMC3 PRG banking per D3, writing
  `bank[8]`, with the D3 power-on state. Mapper 0 is a no-op.
- **F2. Player integration** (`core/src/nsf.c`, `nsf.h`, `cpu6502.c/h`). `nsf_open_cart_ex` (D4),
  write routing (D2), bank writes before INIT and each new PLAY (D5), and the RMW double write and
  flag (D3).
- **F3. Banked demo carts and cart DB** (`tools/make_demo_rom.py`, `carts.json`, `tools/gen_cartdb.py`).
  The D8 demos, the D6 validation and mapper-0-only C emission.
- **F4. CLI and end-to-end tests** (`host/nesjb_render.c`, `tests/test_e2e.py`). D7, and the full round
  trip simulated cart → dumper → CRC lookup → render for each mapper.
- **F5. Cross-check against cartsim** (`tests/test_core.c`). Seeded random register-write sequences
  sent to the player's mapper and to `host/cartsim.h`, compared after every write. This uses the
  model-based-state-testing idea in C (no Hypothesis; it isn't installed and the code under test is C).
- **F6. Docs.** `docs/DISCOVERY.md` gets a section for banked carts, the README status and roadmap are
  updated, and the firmware follow-up is written down (below).

## Acceptance criteria

Run from the project folder. "build" = `pwsh -NoProfile -File build.ps1`, and "pytest" =
`python -m pytest -q tests`. Pinned hashes are for MSVC x64, like the existing one.

**Build and regression**
1. build exits 0 with no new compiler warnings in `core/` or `host/` (/W4). ctest reports 1/1 passed.
   `test_core` reports `0 failed`, and its pass count is above the 62 baseline.
2. After `python tools/fetch_test_data.py`, `build/test_core.exe tests/data` reports the nestest check
   passing (0 mismatches) with the RMW double write in place.
3. pytest passes, including all 12 tests that exist today.
   `test_full_pipeline_dump_lookup_render_is_deterministic` still asserts the unchanged NROM hash
   `8873f0ed…690e9`.
4. `python tools/make_demo_rom.py <dir>` writes a `demo_nrom.nes` and `demo_nrom.prg` that are
   byte-identical to `tests/fixtures/demo_nrom.*`.
5. `git diff --stat -- firmware/` is empty. `python tools/gen_cartdb.py carts.json <tmp>.c` produces
   the same text as `firmware/src/cartdb_gen.c` apart from line endings (mapper-0 entries only).
6. `nesjb_render cart` with 9 arguments on `demo_nrom.prg` (C017 C034 A 0 5) gives the same WAV
   hash as before.

**CPU RMW (F2)**
7. A `test_core` case on flat memory: `INC $0300` with $0300 = $FF records exactly two writes to $0300,
   $FF then $00, and `rmw_second` is 0 during the first and 1 during the second. The same holds for at
   least one shift opcode (e.g. `ASL abs`) and one unofficial RMW (e.g. `DCP abs`). `rmw_second` is 0
   after the instruction.

**Mapper model (F1, F2)**: `test_core` cases that build a PRG in C and call `nsf_open_cart_ex`,
`nsf_mem_write` and `nsf_mem_read`:
8. Every mapper, 64 KiB PRG filled so each 4 KiB page starts with its page number: right after
   `nsf_start_song`, reads of $8000/$9000/…/$F000 give the D3 power-on layout
   (MMC1 = 16K banks 0 and 3, UxROM = 0 and 3, MMC3 8K banks 0, 1, 6, 7).
9. MMC1: five direct writes of bit 0 of value 2 to $E000 give $8000 = 16K bank 2 and $C000 = bank 3.
   A $80 write partway through a sequence resets it, and the next five writes complete normally.
   Writing control = $08 (mode 2) gives $8000 = bank 0 and $C000 = the PRG bank. Control = $00
   (mode 0) with PRG bank 3 gives the 32 KiB pair 2/3.
10. MMC1 RMW via the CPU: first put one stray bit in the shift register with a direct
    `nsf_mem_write($E000, 1)`. Then run an INIT that does `INC` on a ROM byte holding $FF, then
    5× `STA $E000`/`LSR A` with A = 2. It must end with $8000 = 16K bank 2. The test only passes if
    the dummy $FF write resets the shift register **and** the following $00 write is ignored. With
    either half missing, the sequence is misaligned and the bank isn't 2.
11. MMC1 512 KiB: CHR0 = $10 moves both windows into the upper 256 KiB (mode 3: $C000 = 16K bank 31,
    $8000 = 16 + bank).
12. UxROM: writing 2 to any address in $8000-$FFFF maps 16K bank 2 at $8000, even when the ROM byte at
    that address is $00 (the CPU wins). $C000 always shows the last bank.
13. MMC3: select = $06, R6 = 5 gives $8000 = 8K bank 5. Select = $46 swaps it, giving $8000 = nb8−2
    and $C000 = 5. A write to $A001, $C000, $C001, $E000 or $E001 changes no mapping.
14. Mapper 0 and NSF mode: a write to $8000 changes no read. An `nsf_open` (NSF file) player ignores
    $8000+ writes as before.
15. `nsf_open_cart_ex` returns `NSF_ERR_MAPPER` for mapper 3 or 5 and for 9 bank writes, and
    `NSF_ERR_SIZE` for mapper 1 at 16 KiB, mapper 4 at 48 KiB, mapper 2 at 1 MiB and mapper 0 at
    64 KiB. Mappers 1/2/4 at 32, 128 and 512 KiB return `NSF_OK`.
16. Bank writes: an MMC3 player opened with `[(8000,06),(8001,05)]` shows $8000 = bank 5 after
    `nsf_start_song`. If a play routine (test PRG) maps R6 = 0, the next frame's play call starts with
    bank 5 again. Calling `nsf_start_song` twice gives identical render output (the reset in D3 works).

**Cross-check (F5)**
17. For each of mappers 1, 2 and 4, at 128 KiB and (MMC1 only) at 512 KiB, with a random PRG
    (`fill_random`), cartsim's fields are set to the player's power-on state, and 10,000 seeded random
    writes go to both. Addresses are random in $8000-$FFFF. For UxROM, writes go to $FFF0, which the
    test sets to $FF so the cartsim bus-conflict AND has no effect. After **every** write, all
    eight addresses $8000 + i·$1000 + k (for k = 0 and $0FFF) read the same from `nsf_mem_read` and
    `sim_read`. On failure it prints the mapper, the seed and the step index. Fixed seeds, so the run
    is deterministic.

**Demo carts, DB and CLI (F3, F4)**
18. `make_demo_rom.py <dir>` also writes `demo_mmc1`, `demo_uxrom` and `demo_mmc3` `.nes`/`.prg` files.
    `nesjb_render info` reports mapper 1/2/4 and prg_size 65536 for each, and each file is
    byte-identical to its copy in `tests/fixtures/`.
19. `carts.json` has one entry per banked demo, and `gen_cartdb.validate` accepts it. pytest checks
    that `validate` rejects: mapper 3; mapper 1 with prg_size 16384; mapper 4 with prg_size 49152;
    `bank_writes` with an address below $8000, a value above $FF, a non-hex string, 9 pairs, or a
    non-list. The existing `{"mapper": 4}` reject case is changed to `{"mapper": 5}`.
20. For each banked demo, pytest runs the full round trip: `dump-sim` on the `.nes` gives
    `match: true` and size 65536. The CRC finds the entry in `carts.json`, and rendering 5 s of track 1
    from the dumped `.prg` with the entry's mapper and bank writes gives `rms > 1000`, at least 295
    frames, the same SHA-256 on two runs, and a SHA-256 equal to a value pinned in `test_e2e.py`
    (one per mapper).
21. Per banked demo, a first-note pitch test (same method as `test_first_note_pitch`): track 1's first
    note has more than 20× the power at the C4 fundamental (1789773/(16·428) ≈ 261.4 Hz) than at the
    decoy's C5 fundamental (1789773/(16·214) ≈ 522.7 Hz).
22. Banking matters. For UxROM and MMC3, rendering the same track with `WRITES` = `-` gives a hash that
    differs from the pinned one, and its first note has more power at the decoy's C5 than at C4.
    (MMC1 selects its bank in INIT, so criteria 10 and 21 cover it.) The three pinned hashes and the
    NROM hash are four different values.
23. The three tracks of each banked demo render to three different hashes (2 s each).
24. CLI: `cart … OUT.wav 9` and `cart … OUT.wav 4 8000=zz` exit with code 2 and a message on stderr.

**Docs (F6)**
25. `docs/DISCOVERY.md` has a "Banked carts (MMC1, UxROM, MMC3)" section that covers: open the
    **fixed** bank in REA (the last 16 KiB at $C000 for MMC1/UxROM, the last 8 KiB at $E000 for MMC3);
    find the writes to $8000-$FFFF in the NMI handler before `JSR play` and record them as
    `bank_writes`; and verify with the 11-argument `nesjb_render cart` form. Step 4's "mapper 0" wording
    is updated.
26. The README status table says the player handles mappers 0/1/2/4 on the host, that the firmware
    is still NROM-only, and that this hasn't been seen on a board. Roadmap step 2 is marked as done
    on the host, with the firmware part pending.

## Part B task list for the builder (done)

1. `core/include/mapper.h` + `core/src/mapper.c`: state struct, `mapper_reset`, `mapper_write`,
   `mapper_apply` (fills `bank[8]`) per D3. Add it to CMake. Tests for criteria 8, 9, 11, 12 and 13.
2. `cpu6502.c/h`: RMW double write plus the `rmw_second` flag, and nothing else. Run the criterion 7
   test, nestest (criterion 2), and confirm the NROM hash is unchanged (criterion 3).
3. `nsf.h/nsf.c`: `nsf_cart_cfg_t`, `nsf_open_cart_ex`, the wrapper, write routing, the mapper reset in
   `nsf_start_song`, and bank writes before INIT and each new PLAY. Criteria 10, 14, 15 and 16.
4. `test_core.c`: the cartsim cross-check (criterion 17).
5. `make_demo_rom.py`: the three banked demos per D8, with the NROM output unchanged. Write the
   fixtures, add the `carts.json` entries, and update `gen_cartdb.py` (D6). Criteria 4, 5, 18 and 19.
6. `nesjb_render.c`: optional MAPPER/WRITES (D7). Criteria 6 and 24.
7. `test_e2e.py`: round trip, pitch, banking-matters and track tests. Pin the three hashes from the
   first green MSVC run. Criteria 20-23.
8. Docs: DISCOVERY.md and README (criteria 25-26), plus a "Firmware follow-up" note in the README
   roadmap that copies the list below.

## Part B check on the board (not blocking; after idea #12 passes on real hardware)

The firmware follow-up for a later job, owned by Volt. It isn't built now:
- `main.c`: dump into PSRAM (`heap_caps_malloc(…, MALLOC_CAP_SPIRAM)`, up to 512 KiB) instead of
  `PRG_MAX 0x8000`. Pick the mapper from the fingerprint or DB entry instead of a hard-coded 0, and
  call `nsf_open_cart_ex` with the entry's bank writes.
- `cartdb.h` + `render_c`: emit mapper 1/2/4 entries and `bank_writes`.
- On a board: an MMC1, a UxROM and an MMC3 cart each dump with the CRC that `nesjb_render info` gives
  for a known-good dump, play track 1, and NEXT/PREV work. Measure the play-call time from PSRAM
  against the 16.6 ms frame budget.

## Part B out of scope

- Any change under `firmware/`, a PlatformIO build, PSRAM work, or anything that needs the board.
- CHR banking, PPU emulation, nametable mirroring, the MMC3 scanline IRQ (drivers run from an IRQ are
  unsupported), MMC6 differences, or PRG-RAM enable/protect bits (WRAM stays always on).
- Mappers other than 0, 1, 2 and 4 in the player (the dumper's others stay dump-only). Expansion audio. PAL.
- Making `tools/suggest_entry.py` (py65) mapper-aware.
- Real commercial ROMs in tests or fixtures, and real game entries in `carts.json`.
- CI workflows, PRs and cross-compiler hash pinning (the hashes are MSVC x64, as today).
- Other CPU accuracy work beyond the RMW double write (the core stays frozen otherwise).
