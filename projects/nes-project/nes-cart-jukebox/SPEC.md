# NES Cart Jukebox — SPEC (MVP)

An ESP32-S3 box with a 72-pin NES cartridge slot and a speaker. Plug in a cart, and the box reads the
cart's PRG ROM, recognises the game, and plays its soundtrack by running the game's own sound driver
on an emulated 2A03 (6502 CPU + APU). Prior art: Retro Song Bird (Game Boy only, closed). No open NES
equivalent exists; see `docs/RESEARCH.md`.

## Scope

- **MVP:** mapper 0 (NROM) carts, NTSC, 2A03 audio only.
- **Later (not MVP):** MMC1, UxROM, MMC3 and the other mappers the dumper already knows; Famicom 60-pin
  adapter; expansion audio; NSF-from-SD fallback.

## How it works

1. **Read.** The ESP32 drives CPU-bus A0-A14, /ROMSEL, M2 and R/W through 5 V level shifting, and
   reads D0-D7. Its output is the PRG ROM image held in PSRAM.
2. **Identify.** It CRC32s the whole PRG image and looks the value up in `carts.json`. Each entry holds:
   mapper, PRG size, the sound driver's `init` and `play` addresses, the song-number register, and the
   track list.
3. **Play.** It maps the PRG at $8000-$FFFF (16 KiB images mirror), calls `init` with the track number
   in the configured register, then calls `play` once per 60.0988 Hz frame. APU output is resampled to
   44.1 kHz mono int16 and sent over I2S to a MAX98357A amp and speaker.
4. **Controls.** Three buttons: PREV, PLAY/PAUSE, NEXT. A track auto-advances after 3 s of silence or
   after `max_seconds`.
5. **Discovery** (offline, per game). Open the PRG dump in REA as raw 6502. Follow the NMI vector to the
   routine that writes $4000-$4017 each frame (`play`), and from there back to its setup routine (`init`).
   Record the result in `carts.json`.

## Acceptance criteria

1. `cmake` builds `nesjb_core` (C99) and the host CLI `nesjb_render` with MSVC and with GCC/Clang.
2. The CPU core passes nestest.nes in automation mode. PC, A, X, Y, P, SP and the cycle count must match
   `nestest.log` for every official-opcode line.
3. The APU renders a pulse tone at the expected pitch, ±1 %, from a synthetic NSF.
4. Cart-direct mode: given an NROM PRG image plus its `carts.json` entry, `nesjb_render` renders 5 s of
   track 1 to WAV. The output is **non-silent** (RMS above a threshold) and **deterministic** (the same
   SHA-256 on every run, pinned in the test).
5. The dumper, run against a simulated NROM cart (16 KiB and 32 KiB), returns a byte-identical PRG and
   detects the size correctly. The simulated MMC1, UxROM, MMC3 and AxROM carts also dump identically,
   bus conflicts included. These are supporting tests, not MVP gates.
6. `tools/gen_cartdb.py` turns `carts.json` into a C table that the firmware compiles in. It rejects
   entries with a missing or invalid init/play address.
7. The ESP32-S3 firmware (PlatformIO, ESP-IDF) builds with no errors.
8. On hardware, the firmware plays track 1 from an inserted NROM cart, and NEXT/PREV switch tracks.
   This needs the physical board and is checked manually.
9. `hardware/WIRING.md` documents the slot pinout, the level shifting (5 V cart, 3.3 V ESP32), the BOM
   and the GPIO map.

## Non-goals

- The box ships no copyrighted music or ROM data. `carts.json` holds only addresses and CRCs.
- No video, no gameplay.
