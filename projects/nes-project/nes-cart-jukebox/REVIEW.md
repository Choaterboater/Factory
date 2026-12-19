PASS

# REVIEW: SPEC Part B, mapper playback (MMC1, UxROM, MMC3)

Sentinel, 2026-12-18. Reviewed the working-tree diff against SPEC.md Part B (D1-D8, criteria 1-26).

## What I ran

- Clean rebuild (`build/` deleted), `pwsh -NoProfile -File build.ps1`: exit 0, no warnings in `core/` or `host/`, ctest 1/1.
- `build/test_core.exe tests/data`: `nestest: 8991 lines match`, `177 passed, 0 failed` (baseline was 62).
- `python -m pytest -q tests`: 42 passed (baseline 12).
- `git diff --stat -- firmware/`: empty. `gen_cartdb.py carts.json` output equals `firmware/src/cartdb_gen.c`
  apart from line endings ("4 cart(s) valid, 1 emitted").
- TESTS.md already records a 15-mutant run (14 killed, 1 equivalent), so I did not repeat it.

## Blocking problems

None.

## Checked against the decisions

- **D1** `core/src/mapper.c` + `mapper.h`, added to `nesjb_core` (`CMakeLists.txt:17`). It writes `p->bank[8]`,
  and `rom_byte` is unchanged. `host/cartsim.h` is untouched, so the F5 cross-check stays independent.
- **D2** `core/src/nsf.c:85`: writes at $8000+ go to the mapper only when `cart_mode && mapper != 0`. NSF mode
  and NROM are unchanged.
- **D3** MMC1 shift register with a sentinel bit (`mapper.c:74-85`), $80 reset ORs control with $0C, `outer`
  only at 512 KiB, the mode 0/1/2/3 layouts match the spec formulas. UxROM stores the raw CPU value, with no
  AND (`mapper.c:88`). MMC3 decodes only $8000-$9FFF, R6/R7 `& 0x3F % nb8`. Power-on state matches.
  RMW: every memory RMW case in `cpu6502.c` (official and the unofficial DCP/ISC/SLO/RLA/SRE/RRA) uses
  `RMW_WR`, which writes the old value, then sets `rmw_second` around the new one. MMC1 drops the second
  write (`nsf.c:87`). nestest still passes.
- **D4** `nsf_open_cart_ex` checks the mapper, the count, the size and the addresses in the spec's order and
  with its return codes. It copies the bank writes into the player. `nsf_open_cart` is a thin wrapper.
- **D5** `apply_bank_writes` runs after the reset in `map_initial_banks` (before INIT) and before each new
  PLAY only when `!in_play` (`nsf.c:261-264`). It goes straight to `mapper_write`, so the RMW flag does not
  apply.
- **D6/D7/D8** `gen_cartdb.py` validates mappers {0,1,2,4}, the size rules and `bank_writes`, and emits
  mapper 0 only. The CLI takes optional MAPPER/WRITES with strict parsing and exits 2 on bad input. The
  demo carts and fixtures are present, and the NROM output is byte-identical (pytest).

## Later

1. `host/nesjb_render.c:192`: with no MAPPER argument, an iNES file whose header names an unsupported
   mapper (e.g. 3) silently runs as mapper 0, not "the iNES header's mapper" as D7 says. This is deliberate
   so that 9 arguments behave as before, and the NROM size check still rejects most such files. Consider
   a stderr note when the header mapper is not 0/1/2/4.
2. `core/src/nsf.c:8`: the firmware build gets the mapper model through `#include "mapper.c"` because
   `firmware/src/CMakeLists.txt` lists only `nsf.c`. It works and keeps `firmware/` untouched, as D6
   requires. In the firmware follow-up, add `mapper.c` to the component's SRCS and define
   `NESJB_HAVE_MAPPER_C` there, so the include trick can be removed.
3. `nsf_player_t` grows by the `mapper_t` and 8 bank writes (about 50 bytes). This doesn't matter on the
   host. Note it for the PSRAM/firmware follow-up.
4. MMC1 consecutive-write rule only covers RMW double writes, as D3 specifies. Real MMC1 also ignores
   writes on back-to-back cycles from other sources. No ordinary driver does this, and it is out of scope.
