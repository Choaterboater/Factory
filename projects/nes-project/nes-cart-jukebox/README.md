# NES Cart Jukebox

Plug an original NES cartridge into an ESP32-S3 box and hear its soundtrack through the built-in speaker.
The box reads the cart's PRG ROM through a real 72-pin slot, recognises the game by CRC32, and runs the
**game's own sound driver** on an emulated 2A03 (6502 CPU + APU). No music or ROM data ships with the box.

It is the NES counterpart of Bird Cartel's Game Boy *Retro Song Bird*. See [docs/RESEARCH.md](docs/RESEARCH.md)
for prior art; no open NES equivalent existed.

```
cart ─► 74HCT595/74LVC8T245 ─► ESP32-S3 ─► dump PRG ─► CRC32 ─► carts.json ─► 6502+APU ─► I2S ─► MAX98357A ─► speaker
```

## Status (host: mappers 0/1/2/4; firmware: NROM only)

| Piece | State |
|---|---|
| 6502 core (`core/src/cpu6502.c`) | passes **nestest**: all 8,991 lines, registers and cycle counts |
| 2A03 APU (`core/src/apu.c`) | 2 pulse, triangle, noise, DMC, frame counter, non-linear mixer. Pitch test within 1 % |
| Player (`core/src/nsf.c`, `core/src/mapper.c`) | NSF files **and** cart-direct mode (raw PRG + init/play from `carts.json`). On the host it plays mappers **0 (NROM), 1 (MMC1), 2 (UxROM) and 4 (MMC3)**: PRG bank switching, the MMC1 RMW-write rule, and per-cart `bank_writes`. Proven with original banked demo carts and cross-checked against the simulated boards. **Not yet run on a board** |
| 6502 RMW writes | INC/DEC/ASL/LSR/ROL/ROR and the unofficial RMW opcodes write the old value, then the new one, as the real CPU does (MMC1 ignores the second). nestest still matches |
| Box state machine (`core/src/jukebox.c`) | insert cart → dump → identify → play, PREV/PLAY/NEXT, auto-advance, cart pulls. **Host-tested** with C unit tests and Hypothesis model-based tests against the real dumper and player. **Not yet used by the firmware**, which still runs its own copy in `main.c`/`audio.c` |
| Cart dumper (`core/src/cartdump.c`) | NROM in the MVP. MMC1, UxROM, CNROM, MMC3, AxROM, MMC2, MMC4, Color Dreams, BxROM and GxROM are implemented and tested against simulated boards with bus conflicts |
| ESP32-S3 firmware (`firmware/`) | PlatformIO + ESP-IDF: slot driver, I2S audio task, PREV/PLAY/NEXT, auto-advance. **Still NROM-only** (32 KiB dump buffer, mapper 0); the mapper player is host-side until bring-up |
| Hardware (`hardware/WIRING.md`) | pinout checked against NESdev, level shifting, BOM, bring-up steps. **Not yet built or tested on a physical board** |
| Game database (`carts.json`) | the four demo carts (NROM, MMC1, UxROM, MMC3). Real games are added with REA ([docs/DISCOVERY.md](docs/DISCOVERY.md)). The firmware table gets the mapper-0 entries only |

## Build and test (host)

```powershell
python -m pip install -r tools/requirements.txt   # py65 + hypothesis==6.177.1 (pinned)
python tools/fetch_test_data.py      # nestest.nes/.log (third-party, not committed)
./build.ps1                          # MSVC + Ninja: builds core, nesjb_render, runs C tests
python -m pytest -q tests            # end-to-end + model-based tests (Hypothesis default profile, 100 examples)
python -m pytest -q tests --hypothesis-profile deep   # the deep run: 5000 examples per property
python tools/make_demo_rom.py tests/fixtures   # regenerate the four demo carts (byte-identical)
```
`test_core` prints `N passed, 0 failed` (nestest is skipped without `tests/data`). The Part B tests are
named after the SPEC criterion they check (`test_c17_*` in C, `test_c20_*` in pytest); Part C tests use
criteria 27-52 (`test_c31_*` … `test_c47_*` in C, `test_c36_*` … `test_c49_*` in pytest).
Linux/macOS: `cmake -B build -G Ninja && cmake --build build && ctest --test-dir build`.

`cart` takes an optional decimal `MAPPER` (0, 1, 2, 4) and a `WRITES` list (`ADDR=VAL,...` in hex, at most
8, address $8000-$FFFF, or `-`). They are applied to the mapper before INIT and before every PLAY. Without
`MAPPER`, a `.nes` with mapper 1/2/4 in its header uses that mapper, and everything else runs as NROM exactly
as before. A bad `MAPPER` or `WRITES` exits with code 2 and a message on stderr.

`nesjb_render` usage:
```
nesjb_render info game.prg                               # size, CRC32, fingerprint
nesjb_render cart game.prg C017 C034 A 0 10 out.wav      # cart-direct: init play reg song seconds
nesjb_render cart mmc3.prg E021 E03E A 0 10 out.wav 4 8000=06,8001=05   # + MAPPER and bank WRITES (or -)
nesjb_render nsf  music.nsf 1 30 out.wav                 # plain NSF player
nesjb_render dump-sim game.nes out.prg                   # run the dumper against a simulated cart
nesjb_render jukebox-sim db.txt a.nes [b.nes ...] < events   # drive core/src/jukebox.c, one JSON line per event
```

### Model-based tests of the box (SPEC Part C)

`core/src/jukebox.c` is the box's state machine (`INSERT`, `PLAYING`, `PAUSED`, `UNKNOWN`, `ERROR`) with every
hardware effect behind function pointers (`dump`, `open`, `start`, `stop`, `beep`). It mirrors
`firmware/src/main.c:app_main` and `audio.c:player_task`, plus four fixes: a track whose start fails is skipped
(all failing → `ERROR` + a distinct error beep, never a silent box), a failed open is an error, NEXT/PREV
unpause, and PLAY with nothing loaded is ignored. `tools/gen_cartdb.py` now rejects track 255 (the player
can't play it) and requires `max_seconds` to be an integer 10-3600 (default 150).

`jukebox-sim` runs that module with the **real** dumper against simulated carts that can be pulled out after K
bus reads (open bus reads `$FF`, random bytes or the last byte), and the **real** player:
```powershell
"82775A7A 16384 0 C017 C034 A 1 0,1,2 -" | Set-Content db.txt   # CRC SIZE MAPPER INIT PLAY REG MAX_S TRACKS WRITES
"IN 0 - FF 0", "RENDER 10", "NEXT", "PLAY", "PREV", "OUT", "IN 0 5000 RAND 7" |
  ./build/nesjb_render.exe jukebox-sim db.txt tests/fixtures/demo_nrom.nes
```
Events: `IN ROM|junk PULL|- FF|RAND|LAST SEED`, `OUT`, `PREV`, `PLAY`, `NEXT`, `RENDER CHUNKS` (256 samples
each). A pulled dump is followed by an automatic `OUT` line. Bad input exits 2.

`tests/test_model_jukebox.py` sends Hypothesis-generated event lists (up to 40 events) through it and checks on
every output line: the track index is in range, the player owns the dump buffer only while playing or paused
(no dump while bound, no canary overwrite), no stuck audio (PLAYING always follows a successful start and
advances at `max_seconds`), every `OUT` returns to "insert cart", and an independent Python model
(`tests/jbmodel.py`) agrees on state, track and samples. Failures shrink to a short event list.

Try the banked demo carts (init/play/writes are the `carts.json` entries):
```powershell
./build/nesjb_render.exe cart tests/fixtures/demo_mmc1.prg  C017 C04D A 0 10 mmc1.wav  1 -
./build/nesjb_render.exe cart tests/fixtures/demo_uxrom.prg C01C C039 A 0 10 uxrom.wav 2 C071=02
./build/nesjb_render.exe cart tests/fixtures/demo_mmc3.prg  E021 E03E A 0 10 mmc3.wav  4 8000=06,8001=05
```

## Test and review results (model-based box tests, SPEC Part C, 2026-12-19)

From [TESTS.md](TESTS.md), [REVIEW.md](REVIEW.md) and [FIXES.md](FIXES.md), all **PASS** after one fix round.
Re-run for this release on Windows 11, MSVC x64, Python 3.14, Hypothesis 6.177.1:

- `./build.ps1`: exit 0, ctest 1/1. `build/test_core.exe tests/data`: **1707 passed, 0 failed** (was 177).
  `python -m pytest -q tests`: **96 passed in 11 s** (was 42). All 26 criteria (27-52) pass.
- The deep run (`--hypothesis-profile deep`) takes **about 4.5 minutes** (TESTS.md: 96 passed in 268 s), so a
  long silent run is normal. Each of the two model-based properties ran 5000 examples with 0 failing.
- Bug found and fixed: `jukebox-sim` crashed (segfault / divide by zero, nothing on stderr) on a ROM index past
  the ROM list, e.g. `IN 4` with four ROMs. `parse_dec` in `host/nesjb_render.c` now rejects it with exit 2.
  Regression test: `tests/test_jukebox_sim.py::test_c38_rom_index_past_the_rom_list_exits_2`.
- Mutation run (`tests/mutation/mutate.py`, logs in the git-ignored `.factory/mut/`): 7 planted bugs in
  `jukebox.c` / `cartdump.c`, **7 caught** by both `test_core` and pytest. Shrunk failing event lists were 2-6
  events long.
- `firmware/` is unchanged; `carts.json` still generates the same `cartdb_gen.c`.
- Skipped: nothing runs on a real board yet. The firmware still uses its own state machine in `main.c`/`audio.c`.

Known limits (REVIEW.md "Later", non-blocking):
- At the default 100 examples the generated event lists rarely reach PLAYING and never press NEXT/PREV while
  PAUSED. That bug class (mutant M2) is caught only by pinned example (a) and the C test `test_c32_buttons`;
  use `--hypothesis-profile deep` when changing button handling.
- `start_from` and `jb_rendered` in `core/src/jukebox.c` assume a loaded cart with `track_count > 0` while
  PLAYING/PAUSED. `jb_cart_in` guarantees this today (`jukebox.c:79`), but there are no asserts; keep it in
  mind when the firmware port calls these directly.
- The `parse_dec` boundary probes from the review (leading zeros, hi/hi+1, 2³² for SEED and PULL) passed by hand
  but aren't yet in `test_c38_bad_input_exits_2`.

## Test and review results (mapper playback, 2026-12-18)

From [TESTS.md](TESTS.md) and [REVIEW.md](REVIEW.md), both **PASS**, re-run for this release:

- Clean `build.ps1`: no warnings under /W4, ctest 1/1. `build/test_core.exe tests/data`: nestest 8,991 lines
  match, **177 passed, 0 failed** (was 62). `python -m pytest -q tests`: **42 passed** (was 12).
- All 26 SPEC Part B criteria pass. NROM output and the 9-argument `cart` form are byte-identical to before;
  `firmware/` is unchanged and still builds (`pio run`, checked on a temp copy).
- The MMC1/UxROM/MMC3 model is cross-checked against the dumper's independent simulated boards: 10,000 seeded
  writes per board, 16 addresses compared after each.
- Mutation run: 15 planted bugs, 14 caught, 1 equivalent (cannot change behaviour).
- Skipped: playback on a real board (no hardware attached; out of scope for this job).
- Review follow-ups, non-blocking: (1) with no `MAPPER` argument, a `.nes` whose header names an unsupported
  mapper (e.g. 3, CNROM) silently runs as mapper 0 instead of reporting it; (2) the firmware gets the mapper
  model via `#include "mapper.c"` in `nsf.c` until `mapper.c` is added to its SRCS; (3) `nsf_player_t` grows by
  ~50 bytes; (4) MMC1's consecutive-write rule is modelled only for RMW double writes.

## Build the firmware

```powershell
pip install platformio
cd firmware; pio run            # build (verified 2026-12-10: ESP-IDF 6.1.1, RAM 11.9 %, flash 24.6 %)
pio run -t upload -t monitor    # flash an ESP32-S3-DevKitC-1 N16R8 and watch the log
```
If configure fails in `grabRef.cmake`, a parent directory of `~/.platformio` is a git repo with no commits.
Set `$env:GIT_CEILING_DIRECTORIES = "$HOME"` before `pio run`.

`carts.json` is compiled into the firmware: `tools/gen_cartdb.py` runs as a pre-build step.

## Layout

```
core/       portable C99 engine (CPU, APU, player, PRG mapper model, dumper). Shared by host and firmware
host/       nesjb_render CLI (incl. jukebox-sim) + simulated cartridges (pullable, three open-bus modes)
firmware/   ESP-IDF app: cartbus.c (slot), audio.c (I2S task), buttons.c, main.c
tools/      make_demo_rom.py (original NROM + MMC1/UxROM/MMC3 test carts), gen_cartdb.py, fetch_test_data.py
tests/      test_core.c (CPU/APU/dumper/mappers/jukebox), test_e2e.py (pipeline + pinned WAV hashes), fixtures/ (demo carts)
            test_model_jukebox.py + jbsim.py + jbmodel.py (Hypothesis model tests), test_jukebox_sim.py, test_cartdb_model.py
            test_part_c_meta.py (pins, ctest timeout, firmware untouched), mutation/ (mutation-run tooling, not collected)
hardware/   WIRING.md
docs/       RESEARCH.md, DISCOVERY.md
SPEC.md     acceptance criteria
```

## Roadmap

1. Build the board and dump a real NROM cart. Add the first real games to `carts.json` via REA.
2. Turn on mappers in the player (MMC1/UxROM/MMC3 first). **Done on the host** (2026-12-18): `core/src/mapper.c`,
   `nsf_open_cart_ex`, `bank_writes` in `carts.json`, banked demo carts. **Firmware part pending** until idea #12
   passes on a real board. Firmware follow-up (owner: Volt, not built yet):
   - `main.c`: dump into PSRAM (`heap_caps_malloc(…, MALLOC_CAP_SPIRAM)`, up to 512 KiB) instead of
     `PRG_MAX 0x8000`. Pick the mapper from the fingerprint or DB entry instead of a hard-coded 0, and call
     `nsf_open_cart_ex` with the entry's bank writes.
   - `cartdb.h` + `render_c` in `tools/gen_cartdb.py`: emit mapper 1/2/4 entries and `bank_writes`.
   - `firmware/src/CMakeLists.txt`: add `../../core/src/mapper.c` to SRCS and pass `-DNESJB_HAVE_MAPPER_C`.
     Until then `nsf.c` compiles the mapper model into itself, so the firmware builds unchanged.
   - Firmware calls `core/src/jukebox.c` instead of its own state in `main.c`/`audio.c`, with a distinct
     error beep (Volt, after #12). The ops wrap `cart_dump_prg`, `nsf_open_cart_ex`, `nsf_start_song`,
     `audio_stop` and `audio_beep`; `stop` must finish before the next dump touches the buffer.
   - On a board: an MMC1, a UxROM and an MMC3 cart each dump with the CRC that `nesjb_render info` gives
     for a known-good dump, play track 1, and NEXT/PREV work. Measure the play-call time from PSRAM
     against the 16.6 ms frame budget.
3. Small OLED for track names, and a dump-to-USB command for unknown carts.
4. Famicom 60-pin adapter, then expansion audio (VRC6, Sunsoft 5B, N163).

## Notes on the mapper player (SPEC Part B)

- Unsupported in the player, by design: CHR banking, PPU, mirroring, MMC3 scanline IRQ (a driver run from
  the IRQ won't play), MMC6 differences, PRG-RAM protect (WRAM is always on), mappers other than 0/1/2/4.
- Power-on state is chosen by the player and restored by every `nsf_start_song`: MMC1 mode 3 (last bank at
  $C000), UxROM bank 0, MMC3 R6=0 R7=1 mode 0. UxROM writes use the CPU value (no bus-conflict AND).
- Where the demo carts differ from SPEC D8, and why:
  - The decoy tables are the real periods **quartered** (two octaves up), not halved. The triangle reads the
    same table and sounds an octave below the pulse, so with halved periods the decoy's triangle sat exactly
    on the real C4 and was louder than its C5 pulse, which made criterion 22 fail. Quartered, the decoy's first
    note has its triangle on C5 (522.7 Hz) and its pulse on C6.
  - Each banked demo plays its own variation of the three songs (notes 2-16 rotated by 1/2/3; first note
    unchanged). Otherwise the UxROM and MMC3 renders were bit-identical to the NROM demo, and criterion 22
    asks for four different hashes.
  - The UxROM bank table holds 00-07, not 00-03, so the dumper's size probe (which writes banks 4 and 5
    where the fixed bank holds those values) avoids bus conflicts, as on a real UNROM game.
