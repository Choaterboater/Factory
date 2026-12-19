PASS

# TESTS: SPEC Part B, mapper playback (MMC1, UxROM, MMC3)

Sentinel, 2026-12-18. Clean rebuild (`build/` deleted first) on MSVC x64, Windows 11.

## Commands run

| Command | Result |
|---|---|
| `pwsh -NoProfile -File build.ps1` (from an empty `build/`) | exit 0, **no compiler warnings** under /W4, ctest 1/1 passed |
| `build/test_core.exe tests/data` (nestest data present) | `nestest: 8991 lines match`, **177 passed, 0 failed** (baseline 62) |
| `python -m pytest -q tests` | **42 passed** (baseline 12) |
| `pio run -e esp32s3` on a temp copy of `firmware/ core/ tools/ carts.json` (`GIT_CEILING_DIRECTORIES=C:/Users/choat`) | SUCCESS in 2:49. Regenerated `cartdb_gen.c` is identical to the committed one |
| `git diff --stat -- firmware/`, `git status --short firmware/` | empty |
| Mutation run: 15 planted bugs in a temp copy, rebuilt, then test_core + pytest | 14 killed, 1 equivalent (see below) |

## Criteria

**Build and regression**
1. PASS. Build exits 0 with no warnings after a full rebuild. ctest 1/1. `test_core` 177 passed, 0 failed (more than 62).
2. PASS. `nestest: 8991 lines match` with the RMW double write in place.
3. PASS. pytest 42 passed. The 12 original tests are all still there; the only removed line is the
   `{"mapper": 4}` → `{"mapper": 5}` reject change that criterion 19 requires.
   `test_full_pipeline_dump_lookup_render_is_deterministic` still pins `8873f0ed…690e9`.
4. PASS. `test_c04_nrom_demo_output_unchanged`: regenerated `demo_nrom.nes/.prg` are byte-identical.
5. PASS. The `firmware/` diff is empty. `test_c05_firmware_cart_table_is_mapper0_only` passes (gen_cartdb output equals
   `firmware/src/cartdb_gen.c` apart from line endings). Not required, but also checked: the firmware still builds
   with the changed `nsf.c`/`nsf.h` (the `#include "mapper.c"` fallback works under ESP-IDF).
6. PASS. `test_c06_nine_argument_cart_form_unchanged`: 9-argument `cart` on `demo_nrom.prg` gives the pinned hash.

**CPU RMW**

7. PASS. `test_c07_rmw_double_write`: INC/ASL/ROR/DCP/ISC abs each write old then new, with `rmw_second`
   0 then 1, and 0 afterwards. A plain STA writes once.

**Mapper model**

8. PASS (`test_c08_power_on_layout`). MMC1/UxROM pages 0-3,12-15; MMC3 8K banks 0,1,6,7.
9. PASS (`test_c09_mmc1_direct`). Serial PRG = 2, $80 reset mid-sequence, mode 2, and mode 0 pair 2/3.
10. PASS (`test_c10_mmc1_rmw_via_cpu`). Stray bit, then INC on a ROM $FF, then 5× STA/LSR gives bank 2, both run
    directly and as INIT. The control case (two plain stores) gives the wrong bank, which shows the test can fail.
11. PASS (`test_c11_mmc1_512k`). CHR0 = $10 gives $8000 = 16K bank 21 (16+5) and $C000 = 16K bank 31.
12. PASS (`test_c12_uxrom_cpu_wins`). Writes over ROM bytes $00 still select bank 2, and $C000 stays on the last bank.
13. PASS (`test_c13_mmc3`). R6 = 5, mode-1 swap, and writes to $A000-$FFFF are ignored.
14. PASS (`test_c14_mapper0_and_nsf_ignore_writes`).
15. PASS (`test_c15_open_errors`). All the listed error and OK size/mapper combinations.
16. PASS (`test_c16_bank_writes`, plus `test_s16_no_bank_writes_while_in_play` and
    `test_s16_bank_writes_before_init_reach_init` for the D5 edge cases: no re-apply mid-PLAY, and writes
    are visible to INIT along with the song register).

**Cross-check**

17. PASS (`test_c17_cross_check_cartsim`). MMC1 128K/512K, UxROM 128K (writes at $FFF0 = $FF), MMC3 128K,
    10,000 seeded writes each, 16 addresses compared after every write. It prints mapper/seed/step on a mismatch.

**Demo carts, DB, CLI**

18. PASS (`test_c18_banked_demo_files`). Also checked the D8 layout by hand: the real tables are in MMC1/UxROM 16K bank 2
    and MMC3 8K bank 5, the decoy is in bank 0 with halved periods, and the other banks are all $FF. The MMC1 fixed bank
    does `INC $C083` (holds $FF) then 5× `STA $E000`. UxROM `banktable` at $C06F holds `00 01 02 03`, so the
    bank write `C071=02` is bus-conflict safe.
19. PASS (`test_c19_*`). Three banked entries are in `carts.json`, and every listed reject case raises `CartDbError`.
20. PASS (`test_c20_banked_round_trip` ×3). dump-sim match, CRC lookup, rms > 1000, ≥ 295 frames, deterministic, pinned hash.
21. PASS (`test_c21_banked_first_note_pitch` ×3). C4 power > 20× C5.
22. PASS (`test_c22_banking_matters` ×2, `test_c22_pinned_hashes_distinct`).
23. PASS (`test_c23_banked_tracks_differ` ×3).
24. PASS (`test_c24_cli_rejects_bad_mapper_or_writes`, 9 bad inputs: exit 2, stderr only, no WAV written;
    plus `test_c24_cli_mapper_defaults_from_ines_header`).

**Docs**

25. PASS. `docs/DISCOVERY.md` "Banked carts (MMC1, UxROM, MMC3)" covers the fixed bank (last 16K at $C000 or last 8K at $E000),
    NMI writes before `JSR play` recorded as `bank_writes`, and the 11-argument verify step. Step 4 no longer says "mapper 0".
26. PASS. The README status table says host 0/1/2/4, firmware NROM-only, and not yet run on a board. Roadmap step 2
    is "Done on the host", and the firmware follow-up list is copied in.

## Can the tests fail? (mutation run)

Each bug was planted in a temp copy (`%TEMP%\sentinel_mut`), rebuilt, and run through test_core and pytest.
An unmodified baseline copy passes both (177 / 42).

| # | Planted bug | Caught by |
|---|---|---|
| 0 | MMC1 no longer ignores `rmw_second` | c10 |
| 1 | RMW dummy write removed | c07 (17 fails) |
| 2 | `rmw_second` never set | c07 |
| 3 | no bank writes before PLAY | c16, s16a |
| 4 | bank writes re-applied while `in_play` | s16a |
| 5 | no mapper reset in `nsf_start_song` | c16 (two renders differ) |
| 6 | MMC3 mode-1 swap missing | c13, c17 |
| 7 | MMC3 decodes $A000+ | c13, c17 |
| 8 | MMC1 $80 doesn't OR control with $0C | c17 |
| 9 | MMC1 mode 0 keeps bank bit 0 | c09 |
| 10 | MMC1 512K outer bank ignored | c11, c17 |
| 11 | MMC1 PRG bit 4 used | **survived: equivalent mutant** (`b % inner` with inner ≤ 16 already drops bit 4) |
| 12 | UxROM fixed bank wrong | c08 and others |
| 13 | size check loosened (16K MMC1 accepted) | c15 |
| 14 | bank writes before INIT dropped | c16, s16b |

## SKIPPED

- Part A 7-9 / "Check on the board": hardware playback of MMC1/UxROM/MMC3 carts, PSRAM dump, play-call timing.
  No board is attached, and the SPEC marks these out of scope for this job. (The firmware *build* was checked
  above and passes.)

## Non-blocking notes

- Mutant 11 can't be caught by any test, because the PRG-bank modulo already removes bit 4. It isn't a gap.
- With no MAPPER argument, a `.nes` whose header mapper isn't 0/1/2/4 (e.g. 3) falls back to mapper 0, so it fails
  later with `NSF_ERR_SIZE` or plays as NROM instead of getting a mapper error. This matches D7's wording ("or 0") and
  is harmless, but a clearer message would help when someone tries a CNROM cart.
