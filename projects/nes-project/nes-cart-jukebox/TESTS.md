PASS

# TESTS: SPEC Part C, model-based tests for the jukebox player and dumper (criteria 27-52)

Sentinel, 2026-12-19. MSVC x64 on Windows 11, Python 3.14.0, Hypothesis 6.177.1. Clean /W4 rebuild in a fresh
build dir, plus `build.ps1` and `python -m pytest -q tests` from the project folder. No app code was changed.

**Verdict: PASS (round 2).** Patch's one-line `parse_dec` fix (FIXES.md 1) is in the built `nesjb_render.exe`, the 4 round-1 regression tests now pass, and every criterion 27-52 passes. Round-1 details are kept below for the record.

## Round 2 re-check (2026-12-19, after FIXES.md round 1)

- `host/nesjb_render.c` (01:06:33) is newer than the round-1 TESTS.md (01:05:06); the exe was rebuilt at 01:06:39. The diff to `parse_dec` is exactly `if (d > hi || v > (hi - d) / 10) return -1;` plus a comment.
- `pwsh -File build.ps1`: exit 0, ctest 1/1 passed.
- `python -m pytest -q tests/test_jukebox_sim.py`: **13 passed** (incl. the 4 `test_c38_rom_index_past_the_rom_list_exits_2` cases).
- `python -m pytest -q tests`: **96 passed in 10.8 s** (limit 60 s).
- Deep profile `--hypothesis-profile deep --hypothesis-show-statistics`: **96 passed in 268 s**; both c40-c45 properties and both c49 properties 5000 passing, 0 failing.
- Boundary probes of every `parse_dec` caller shape, all correct: 4 ROMs `IN 3`/`IN 03` run, `IN 4`/`IN 10`/`IN 4294967296` exit 2 with `bad ROM`; 1 ROM `IN 0`/`IN 00` run, `IN 1` exits 2 (`want 0-0`); `RENDER 9`/`100000` run, `RENDER 0`/`100001` exit 2.
- `firmware/` still untouched (`git diff --stat` and `git status` empty). `jukebox.c` / `cartdump.c` unchanged since the mutation run, so the criterion-50 results below still hold.

## Round 1: the bug (fixed in round 2)

`host/nesjb_render.c:318` `parse_dec` never compares the final value with `hi`. Its per-digit guard
`v > (hi - d) / 10` is correct only when `hi >= d`. When `hi < 9`, `hi - d` underflows to a huge unsigned value,
so any single digit up to 9 is accepted. The only caller with `hi < 9` is the ROM index (`nroms - 1`,
`host/nesjb_render.c:414`), so `IN 4`..`IN 9` (or `IN 1` with one ROM) index past the ROM table.
Exit 0xC0000094 (integer divide by zero), 127 or 139 (segfault), and nothing on stderr. E7 says a bad line exits 2
with a message on stderr.

Suggested fix: in `parse_dec`, add `if (d > hi || v > (hi - d) / 10) return -1;` (or check `v > hi` after the loop).
New regression test: `tests/test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2` (4 cases).

```
FAILED tests\test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2[roms0-4]
FAILED tests\test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2[roms1-7]
FAILED tests\test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2[roms2-9]
FAILED tests\test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2[roms3-1]
E       AssertionError: exit 3221225620, stderr ''
E       assert 3221225620 == 2
4 failed, 92 passed in 11.28s
```
```
$ echo "IN 8 - FF 0" | build/nesjb_render.exe jukebox-sim db.txt demo_nrom.nes demo_mmc1.nes demo_uxrom.nes demo_mmc3.nes
Segmentation fault   (rc 139; IN 4 / IN 7 / IN 255: rc 127, no stderr)
```
The generated Hypothesis events use only ROM 0-3, so the model-based suite never hits this. I found it by probing
the sim with hostile input.

## Results per criterion

| # | Result | Evidence |
|---|---|---|
| 27 | PASS | `build.ps1` exit 0; ctest 1/1. A clean rebuild in a fresh dir printed no warnings. `test_core tests/data`: **1707 passed, 0 failed** (> 177). `CMakeLists.txt` sets `TIMEOUT 300` (new `test_c27_ctest_timeout_300`). |
| 28 | PASS | The original 42 tests (`test_e2e.py`, `test_suggest_entry.py`, unmodified) all pass. Pinned hashes (`8873f0ed…690e9` + Part B) unchanged. Default-profile pytest wall time: **11.5 s** (limit 60 s). |
| 29 | PASS | `git diff --stat -- firmware/` is empty. `gen_cartdb.py carts.json` output equals `firmware/src/cartdb_gen.c` apart from line endings (`test_c48_current_carts_json_unchanged`, `test_c29_firmware_untouched`). |
| 30 | PASS | `hypothesis==6.177.1` and `py65==1.2.0` pinned; `.hypothesis/` in `.gitignore` (`test_c30_pins_and_gitignore`). |
| 31 | PASS | `test_c31_load_and_lookup` (C, fake ops). |
| 32 | PASS | `test_c32_buttons`. |
| 33 | PASS | `test_c33_auto_advance`: exact 172/173 and 861/862 chunk boundaries, silence exactly 3.0 for 1000 chunks with no advance, no-op in PAUSED and INSERT. |
| 34 | PASS | `test_c34_skip_rule`, including all-fail giving exactly 3 starts, then STOP, BEEP ERROR. |
| 35 | PASS | `test_c35_cart_out`, including a second `cart_out` not stopping again and `loaded == 0` at the next dump. |
| 36 | PASS | `test_c36_known_cart_session`: 7 lines, states, `rendered` 2560/0, dump n 16384 crc `82775A7A`, key order. |
| 37 | PASS | `test_c37_pull_before_first_read_and_junk`. |
| 38 | PASS | The five listed cases pass (`test_c38_bad_input_exits_2`). Round 1 failed: an out-of-range ROM index crashed the sim; fixed, `test_c38_rom_index_past_the_rom_list_exits_2` passes (round 2). Other hostile probes all behaved correctly: ROM `-1`, RENDER 0/100001/`x`, PULL/SEED overflow, lowercase OPENBUS, missing or extra fields, a 100 kB line, 17 DB entries, 65 tracks, 9 writes, MAX_SECONDS 0, bad REG, an empty TRACKS item, a truncated .nes, no ROMs, 9 ROMs, a missing ROM file (all exit 2 with a message). CRLF input, blank lines and a missing final newline are accepted. |
| 39 | PASS | `test_c39_reads_are_deterministic`. Existing dumper and `dump-sim` tests unchanged (27-28). |
| 40-45 | PASS | `test_c40_c45_*` (two properties: any event list, and sessions starting with an unpulled demo cart). Every invariant is checked on every line, and model agreement uses the independent `tests/jbmodel.py`. `test_checker_rejects_corrupted_lines` shows the checker isn't vacuous. |
| 46 | PASS | All ten pinned `@example`s (a-j, with h for all three OPENBUS modes) run on the property, and each has its own outcome test `test_c46*`. |
| 47 | PASS | `test_c47_dumper_pulls`: 17 cases × 7 pulls × 3 modes × 2 caps, 0 failed; at most **753,664** bus reads per dump (bound 4,194,304). |
| 48 | PASS | `test_c48_validate_rejects` (15 cases), `test_c48_validate_accepts_bounds_and_default`. |
| 49 | PASS | `test_c49_*` (default 100 examples; deep 5000 each, 0 failing). |
| 50 | PASS | Mutation run below: every mutant fails both test_core and pytest. |
| 51 | PASS | Deep run below. |
| 52 | PASS | README status row (line 22), roadmap firmware item with error beep (lines 145-146), pip install + deep command (lines 31, 35). The `jukebox.c` header names `app_main` / `player_task` and lists the E4 differences. |

## Mutation run (criterion 50)

Tool: `tests/mutation/mutate.py` applies one mutant, builds with `build.ps1 -NoTest`, then runs `test_core` and
`python -m pytest -q tests`, and restores the file (sha1 of `jukebox.c` / `cartdump.c` verified unchanged
afterwards). `tests/mutation/shrunk.py` pulls the falsifying event lists out of the logs. Event lists include the
final `OUT` that `run_and_check` appends.

| Mutant | build | test_core | pytest | Shrunk generated example (session property) | Pinned example that failed (event property) |
|---|---|---|---|---|---|
| M1 PREV `(track-1) % n` | ok | 4 failed (c32, c34) | 4 failed | 3 events: `IN 0 - FF 0`, `PREV`, `OUT`: track out of range | b, 3 events |
| M2 NEXT/PREV keep PAUSED | ok | 1 failed (c32) | 8 failed | **none at the default profile**; deep profile: 4 events `IN 0 - FF 0`, `PLAY`, `NEXT`, `OUT`: model predicts PLAYING, sim says PAUSED | a, 5 events: `IN 0`, `NEXT`, `PLAY`, `NEXT`, `OUT` |
| M3 failed start stays PLAYING | ok | 4 failed (c34) | 4 failed | 2 events: `IN 2 - FF 0`, `OUT`: PLAYING but the most recent START failed | 5 events |
| M4 cart_out skips stop | ok | 4 failed (c35) | 16 failed | 2 events: `IN 0 - FF 0`, `OUT`: bound iff PLAYING/PAUSED | 3 events |
| M5 advance keeps track_samples | ok | 2 failed (c33) | 4 failed | 3 events: `IN 0 - FF 0`, `RENDER 173`, `OUT`: track_samples past max_seconds | c, 4 events |
| M6 lookup ignores prg_size | ok | 1 failed (c31) | 3 failed | 2 events: `IN 3 - FF 0`, `OUT`: track out of range | g, 4 events |
| M7 `cartdump.c` writes `out[out_cap]` | ok | 378 failed (c47 canary) | 20 failed | (n/a, sim counts canary violations) | all |

All M1-M6 falsifying examples have at most 6 events. **Weakness (not a criterion failure):** at the default 100
examples, the generated examples never press NEXT/PREV on a paused box, so M2 is caught only by pinned example (a)
and the C test. An offline count of the default draws found that only 9 of 100 `events`-property examples ever
reach PLAYING and 0 press NEXT/PREV while PAUSED; the session property reaches about 8%. Raising the weight of
`PLAY` followed by a button in `session_st` would let the default run find M2 without the pin.

## Deep run (criterion 51)

`python -m pytest -q tests --hypothesis-profile deep --hypothesis-show-statistics` on the unmutated code
(before the 4 new rom-index tests were added): **92 passed in 265 s (wall 267 s)**.
- `test_c40_c45_..._any_event_sequence`: **5000 passing**, 0 failing, 123 invalid (118 s generate phase)
- `test_c40_c45_..._any_session_with_a_cart_in`: **5000 passing**, 0 failing, 158 invalid (125 s)
- `test_c49_*`: 5000 each, 0 failing

## Tests added by Sentinel

- `tests/test_part_c_meta.py`: c27 ctest TIMEOUT, c29 firmware untouched (tracked and untracked), c30 pins and `.gitignore`.
- `tests/test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2`: failed in round 1, passes after the fix.
- `tests/mutation/mutate.py`, `tests/mutation/shrunk.py`: the mutation-run tooling (not collected by pytest).
