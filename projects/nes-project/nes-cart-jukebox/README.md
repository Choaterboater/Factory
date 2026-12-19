# NES Cart Jukebox

Plug an original NES cartridge into an ESP32-S3 box and hear its soundtrack through the built-in speaker.
The box reads the cart's PRG ROM through a real 72-pin slot, recognises the game by CRC32, and runs the
**game's own sound driver** on an emulated 2A03 (6502 CPU + APU). No music or ROM data ships with the box.

It is the NES counterpart of Bird Cartel's Game Boy *Retro Song Bird*. See [docs/RESEARCH.md](docs/RESEARCH.md)
for prior art; no open NES equivalent existed.

```
cart ─► 74HCT595/74LVC8T245 ─► ESP32-S3 ─► dump PRG ─► CRC32 ─► carts.json ─► 6502+APU ─► I2S ─► MAX98357A ─► speaker
```

## Status (MVP: NROM / mapper 0)

| Piece | State |
|---|---|
| 6502 core (`core/src/cpu6502.c`) | passes **nestest**: all 8,991 lines, registers and cycle counts |
| 2A03 APU (`core/src/apu.c`) | 2 pulse, triangle, noise, DMC, frame counter, non-linear mixer. Pitch test within 1 % |
| Player (`core/src/nsf.c`) | NSF files **and** cart-direct mode (raw PRG + init/play from `carts.json`) |
| Cart dumper (`core/src/cartdump.c`) | NROM in the MVP. MMC1, UxROM, CNROM, MMC3, AxROM, MMC2, MMC4, Color Dreams, BxROM and GxROM are implemented and tested against simulated boards with bus conflicts |
| ESP32-S3 firmware (`firmware/`) | PlatformIO + ESP-IDF: slot driver, I2S audio task, PREV/PLAY/NEXT, auto-advance |
| Hardware (`hardware/WIRING.md`) | pinout checked against NESdev, level shifting, BOM, bring-up steps. **Not yet built or tested on a physical board** |
| Game database (`carts.json`) | the demo cart only. Real games are added with REA ([docs/DISCOVERY.md](docs/DISCOVERY.md)) |

## Build and test (host)

```powershell
python tools/fetch_test_data.py      # nestest.nes/.log (third-party, not committed)
./build.ps1                          # MSVC + Ninja: builds core, nesjb_render, runs C tests
python -m pytest tests -q            # end-to-end: simulated cart -> dump -> lookup -> render WAV
```
Linux/macOS: `cmake -B build -G Ninja && cmake --build build && ctest --test-dir build`.

`nesjb_render` usage:
```
nesjb_render info game.prg                               # size, CRC32, fingerprint
nesjb_render cart game.prg C017 C034 A 0 10 out.wav      # cart-direct: init play reg song seconds
nesjb_render nsf  music.nsf 1 30 out.wav                 # plain NSF player
nesjb_render dump-sim game.nes out.prg                   # run the dumper against a simulated cart
```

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
core/       portable C99 engine (CPU, APU, player, dumper). Shared by host and firmware
host/       nesjb_render CLI + simulated cartridges
firmware/   ESP-IDF app: cartbus.c (slot), audio.c (I2S task), buttons.c, main.c
tools/      make_demo_rom.py (original test cart), gen_cartdb.py, fetch_test_data.py
tests/      test_core.c (CPU/APU/dumper), test_e2e.py (pipeline + pinned WAV hash)
hardware/   WIRING.md
docs/       RESEARCH.md, DISCOVERY.md
SPEC.md     acceptance criteria
```

## Roadmap

1. Build the board and dump a real NROM cart. Add the first real games to `carts.json` via REA.
2. Turn on mappers in the player (MMC1/UxROM/MMC3 first). The dumper already supports them. This needs PSRAM for
   the PRG image and bank-switching in the cart-direct memory map.
3. Small OLED for track names, and a dump-to-USB command for unknown carts.
4. Famicom 60-pin adapter, then expansion audio (VRC6, Sunsoft 5B, N163).
