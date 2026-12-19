PASS

# REVIEW: SPEC Part C, model-based tests for the jukebox player and dumper (criteria 27-52), re-check 1

Sentinel, 2026-12-19. This re-check covers Patch's FIXES.md round 1 against my earlier FAIL.

## Earlier findings

1. **`nesjb_render jukebox-sim` crashed on an out-of-range ROM index instead of exiting 2.** **Fixed.**
   `host/nesjb_render.c:327` is now `if (d > hi || v > (hi - d) / 10) return -1;`, the fix I asked for.
   - The source (01:06:33) is newer than my REVIEW.md (01:06:16), and I rebuilt before testing.
   - `tests/test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2` passes all 4 cases.

## What I ran

- `pwsh -NoProfile -File build.ps1`: exit 0, ctest 1/1.
- `python -m pytest -q tests`: **96 passed in 11.45 s** (it was 4 failed, 92 passed). Criterion 28 holds.
- Because the fix touched the shared parser, I probed the boundaries of every `parse_dec` caller in the sim
  (`$TEMP/probe.py` on `jbsim.run_raw`). All 17 probes behaved correctly:
  - **ROM index:** 3 and `03` accepted with four ROMs; 4, 10 and 4294967296 rejected. With one ROM, 0 and
    `00` accepted and 1 rejected.
  - **SEED:** 4294967295 accepted; 2³² and a 20-digit value rejected.
  - **PULL:** 0 accepted; 2³² rejected.
  - **RENDER:** 0 rejected, 100000 accepted, 100001 rejected.
  - **No ROM arguments:** usage message and exit 2, so `nroms - 1` never wraps.

  Every rejection exits 2 with a message on stderr.
- `git diff --stat -- firmware/` and `git status -- firmware/` are both empty, so criterion 29 still holds.
- I didn't repeat the mutation run or the deep run. The fix is limited to the sim's line parser, which neither
  run depends on.

## Later

- **Generator coverage** (carried over): at the default profile the generated event lists rarely reach PLAYING
  and never press NEXT/PREV while PAUSED. Mutant M2 is caught only by pinned example (a) and the C test.
  Weighting `session_st` toward `PLAY` followed by a button would let the generated examples find it.
- **`jukebox.c` preconditions** (carried over): `start_from` and `jb_rendered` assume
  `cart->track_count > 0` and `jb->cart != NULL` in PLAYING/PAUSED. `jb_cart_in` guarantees both today. An
  assert would document them for the firmware port.
- **Regression test:** add the boundary probes above (leading zeros, hi and hi+1, and 2³² for SEED and PULL)
  to `test_c38_bad_input_exits_2`, so the next parser change is covered by pytest.
