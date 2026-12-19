# FIXES: SPEC Part C, round 1

Patch, 2026-12-19.

## 1. `jukebox-sim` crashes on an out-of-range ROM index (TESTS.md criterion 38 / E7; REVIEW.md blocking 1)

- **Cause:** `parse_dec` in `host/nesjb_render.c` guarded overflow with the unsigned `v > (hi - d) / 10`. When
  `hi < d`, `hi - d` wrapped to a huge value, so any single digit was accepted. The only caller with `hi < 9` is
  the ROM index (`nroms - 1`). `IN 4` with four ROMs, or `IN 1` with one ROM, then indexed past the ROM table
  (exit 0xC0000094, 127 or 139, with nothing on stderr).
- **Fix:** reject the digit first: `if (d > hi || v > (hi - d) / 10) return -1;`. Callers already turn -1
  into a stderr message and exit 2. The other callers (`hi` 255, 65535, 100000, 0xFFFFFFFF, CARTSIM_NEVER-1)
  behave the same as before.
- **Regression test:** Sentinel's `tests/test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2`
  (4 cases). It failed before the fix (TESTS.md log) and passes now.
- **Result:** `build.ps1` exit 0 (ctest 1/1); `python -m pytest -q tests`: **96 passed in 10.9 s**.

Not touched: the two `## Later` items in REVIEW.md (generator weighting toward PLAY, and asserts for
`jukebox.c` preconditions).
