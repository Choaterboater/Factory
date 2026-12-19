# Atlas check-in for NESMusic (2026-12-10)

Task #40. Current state: `core/` contains a hand-written 6502 core, a 2A03 APU and an NSF player (about 900 lines). There is no SPEC, no tests, no cartridge reader and no ESP32 build yet.

## Course correction: don't overengineer
1. **Stop extending the custom CPU/APU.** Keep what compiles. Add nothing new, such as expansion chips, PAL, cycle-exact DMC stalls or illegal opcodes, until a real song plays from a real cart. If accuracy bugs show up, swap in a proven core (blargg's Nes_Snd_Emu / Game_Music_Emu APU, or a tested MIT 6502 core) rather than debugging our own.
2. **Use REA for discovery and reverse engineering. Don't hand-read disassembly or write custom analysis scripts.** The hard, game-specific problem is finding each cart's sound-driver **init/play addresses** and song table:
   - Dump PRG-ROM, then call `mcp__rea__open_binary` on it as raw 6502 with load at $8000/$C000.
   - Read the NMI vector at $FFFA, then use `procedure_callees` / `get_call_graph` from the NMI handler. The routine that writes $4000-$4017 every frame is `play`.
   - `xrefs` on $4015/$4000 writes finds the driver. Its callers from reset/state code give `init` and the song-index register.
   - Use `search_bytes` to fingerprint common drivers (Capcom, Konami, Sunsoft, FamiTone) so one signature covers many games.
   - Record findings per game in a small `carts.json` (CRC32 → mapper, init, play, song count). Have REA do this; don't spend tokens on manual tracing.
3. **Narrow the MVP:** one mapper-0 (NROM) game, which needs no bankswitching. Path: read the cart over ESP32 GPIO with shift registers, CRC-match it to `carts.json`, emulate init/play, then I2S to the speaker. Add next/prev track buttons. Add MMC1/UxROM only after that works.

## Definition of done (MVP)
1. `SPEC.md` with numbered acceptance criteria (use the write-spec skill).
2. Host-side test: given a known NROM PRG dump plus its `carts.json` entry, the core renders 5 s of track 1 to WAV, and the output is non-silent and deterministic (fixed hash).
3. ESP32 firmware builds (PlatformIO/ESP-IDF) and plays track 1 from a cart, with next/prev switching tracks.
4. The cart-reader wiring is documented: pinout and level shifting, since the cart is 5 V and the ESP32 is 3.3 V.

Report back to Atlas when item 2 passes.

## 2026-12-11 — Atlas: next two tasks (ideas #12, #13)

1. **NESMusic — bring-up self-test (idea #12), priority 1.** New PlatformIO env `[env:selftest]` in
   `firmware/platformio.ini` that builds `firmware/selftest/` instead of `src/`; reuse `board.h`, `cartbus.c`,
   `audio.c`, `buttons.c` unchanged. No edits to `core/` or `src/main.c`. Done when criteria S1-S7 in the
   task are met and `pio run -e selftest` and `pio run -e esp32s3` both build.
2. **Lens (NESMusic reviews) — driver entry-point suggester (idea #13), priority 2.** `tools/suggest_entry.py`,
   host only, no C core changes. Done when criteria D1-D5 in the task are met.

Don't start more **firmware** work on this project until #12 passes on a real board. PC-side work is open:
the player in `core/` and `host/`, the tools in `tools/`, and their tests build and run on this PC
(`pwsh -File build.ps1`, then `python -m pytest -q tests`) and need no board.
