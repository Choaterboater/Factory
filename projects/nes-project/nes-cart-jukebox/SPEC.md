# NES Cart Jukebox: SPEC

An ESP32-S3 box with a 72-pin NES cartridge slot and a speaker. Plug in a cart, and the box reads the
cart's PRG ROM, recognises the game, and plays its soundtrack by running the game's own sound driver
on an emulated 2A03 (6502 CPU + APU). Prior art: Retro Song Bird (Game Boy only, closed). No open NES
equivalent exists; see `docs/RESEARCH.md`.

This file has two parts:
- **Part A:** the MVP (NROM). These criteria are already met and must stay green.
- **Part B:** the current job, README roadmap step 2: mapper playback for MMC1, UxROM and MMC3 in
  the player. Part B is what the builder builds and the tester checks.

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

# Part B: mapper playback (MMC1, UxROM, MMC3)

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

## Task list for the builder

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

## Check on the board (not blocking; after idea #12 passes on real hardware)

The firmware follow-up for a later job, owned by Volt. It isn't built now:
- `main.c`: dump into PSRAM (`heap_caps_malloc(…, MALLOC_CAP_SPIRAM)`, up to 512 KiB) instead of
  `PRG_MAX 0x8000`. Pick the mapper from the fingerprint or DB entry instead of a hard-coded 0, and
  call `nsf_open_cart_ex` with the entry's bank writes.
- `cartdb.h` + `render_c`: emit mapper 1/2/4 entries and `bank_writes`.
- On a board: an MMC1, a UxROM and an MMC3 cart each dump with the CRC that `nesjb_render info` gives
  for a known-good dump, play track 1, and NEXT/PREV work. Measure the play-call time from PSRAM
  against the 16.6 ms frame budget.

## Out of scope (don't ask for these)

- Any change under `firmware/`, a PlatformIO build, PSRAM work, or anything that needs the board.
- CHR banking, PPU emulation, nametable mirroring, the MMC3 scanline IRQ (drivers run from an IRQ are
  unsupported), MMC6 differences, or PRG-RAM enable/protect bits (WRAM stays always on).
- Mappers other than 0, 1, 2 and 4 in the player (the dumper's others stay dump-only). Expansion audio. PAL.
- Making `tools/suggest_entry.py` (py65) mapper-aware.
- Real commercial ROMs in tests or fixtures, and real game entries in `carts.json`.
- CI workflows, PRs and cross-compiler hash pinning (the hashes are MSVC x64, as today).
- Other CPU accuracy work beyond the RMW double write (the core stays frozen otherwise).
