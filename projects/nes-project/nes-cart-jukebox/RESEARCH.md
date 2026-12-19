# RESEARCH: mapper playback in the jukebox player (MMC1, UxROM, MMC3)

Date: 2026-12-18. Author: Scout. Covers README roadmap step 2.

## Evidence base: research/ came back empty, so I searched the web

`research/SOURCES.md` shows nothing useful. Reddit and Bluesky returned 403, X and Firecrawl were skipped
because no keys are set, and Hacker News, GitHub and Stack Overflow found 0 items for "mapper playback jukebox
player readme roadmap". That query is about our own roadmap, so the empty result says nothing about demand.
I searched the web myself (NESdev wiki and forums, emulator sources, product coverage) and read this
project's code. The code turned out to be the most useful source.

## Who wants this and why

- **Cart owners who want to hear their games' music.** The only product in this space is Retro Song
  Bird, and it plays **Game Boy** carts: "a speaker with a cartridge slot and an emulator that lets you play
  the soundtracks of over 1,900 supported titles", $79 on Kickstarter, shipping late 2026
  ([Notebookcheck](https://notebookcheck.net/Retro-Song-Bird-turns-Game-Boy-cartridges-into-music-cassettes.1451743.0.html),
  [Retro Dodo](https://retrododo.com/retro-song-bird-is-a-game-boy-cartridge-music-player-for-cool-nerds/)).
  I found no NES equivalent. The closest products are a file player
  ([Fisher NES Music Box, NSF/VGM, Tindie](https://www.tindie.com/products/denjhang/fisher-nes-music-box-2a03-nsfvgm-player/))
  and a synth that accepts carts but doesn't play their soundtracks
  ([NES-SY2.0](https://korben.info/en/nes-sy2-synthesizer-plays-nintendo-cartridges.html)).
- **Why mappers matter.** Most of the NES library uses a mapper, and NROM is a small minority. One ESP32
  NES emulator says mappers 0, 1, 2, 3, 4 and 69 together cover "around 79% of the entire NES game catalogue"
  ([Anemoia-ESP32 via Hackster](https://www.hackster.io/news/relive-the-8-bit-era-with-this-diy-esp32-handheld-project-f9e99f6ebe1f)).
  MMC1, UxROM and MMC3 are most of that figure. Retro Song Bird's appeal is its 1,900-title list. A
  jukebox that plays NROM only covers so few games that most owners would find nothing to play.

## Where the project stands (from the code, not the web)

| Piece | State | Gap |
|---|---|---|
| `core/src/cartdump.c` | Dumps mappers 1, 2, 4 (and 3, 7, 9, 10, 11, 34, 66), detects PRG size, and fingerprints. Tested against `host/cartsim.h`. | None for this job. |
| `host/cartsim.h` | **Already models PRG banking** for MMC1 (serial shift register, modes 0-3, SUROM outer bank), UxROM and MMC3 ($8000/$8001, PRG mode bit 6). | It's test-side only and starts in a deliberately odd state. |
| `core/src/nsf.c` `nsf_open_cart` | Rejects anything other than 16 or 32 KiB (`NSF_ERR_SIZE`). `nsf_mem_write` **drops every write at $8000+**, so a game's bank switches do nothing. | This is the whole job. |
| `nsf_player_t.bank[8]` | 8 × 4 KiB slots, `int16_t`, already used by NSF banking. | MMC1 16/32 KiB, UxROM 16 KiB and MMC3 8 KiB banks are all whole multiples of 4 KiB, so **all three mappers can be expressed as writes into these same 8 slots**. Reading ROM (`rom_byte`) doesn't change. |
| `firmware/src/main.c` | `PRG_MAX 0x8000` in internal RAM, `cart_dump_prg(&bus, 0, …)` hard-coded to mapper 0. | Needs PSRAM (the board is an N16R8 with 8 MB OPI PSRAM, and `CONFIG_SPIRAM_USE_MALLOC=y` is already set). **Blocked:** ATLAS-CHECKIN says no more firmware work until #12 passes on a real board. |
| `carts.json` / DISCOVERY.md | One entry for each of `init`, `play` and `song_reg`. Discovery assumes raw 6502 loaded at $8000/$C000. | A bank-switched driver often lives in a switchable bank. An address with no bank number is ambiguous. |
| `tests/fixtures` | Only `demo_nrom.nes` (original, from `tools/make_demo_rom.py`). | No banked test ROM exists to prove playback. |

## Pain points and pitfalls, each with a source

1. **MMC1 ignores the second of two writes on consecutive cycles.** Read-modify-write instructions (INC/ASL on
   ROM) write twice, and games depend on this: "Bill & Ted's Excellent Adventure does a reset by using INC on a
   ROM location containing $FF and requires that the $00 write on the next cycle is ignored"
   ([NESdev wiki: MMC1](https://www.nesdev.org/wiki/MMC1)). Nestopia's board code carries a comment saying
   "AD&D Hillsfar" and "Bill & Ted" break without this protection
   ([NstBoardMmc1.cpp](https://sources.debian.org/src/nestopia/1.49-2/source/core/board/NstBoardMmc1.cpp)).
   Sound drivers rarely do RMW on mapper registers, but a reset done with INC runs through the same write
   path. *We need a way to tell that a write is the dummy RMW write. Check what `cpu6502.c` emits.*
2. **MMC1's power-on mode is not reliable.** "Some revisions of the MMC1 IC might power up in a mode other
   than fixed-$C000" ([Programming MMC1](https://www.nesdev.org/wiki/Programming_MMC1)). Tests disagree
   ([MMC1 wiki](https://nesdev.org/wiki/MMC1)). *For a player this is good news: we choose the start state
   (mode 3, last bank at $C000). Games already cope with that state because they set the mapper up
   themselves.*
3. **UxROM bus conflicts.** Emulators disagree. Nestopia, Nintendulator and BizHawk ignore conflicts on
   mapper 2, and FCEUX ANDs the written value with the ROM byte
   ([NESdev forum survey](https://nesdev.nes.science/f3/t13191.xhtml)). The wiki says games "all work around
   this in software" by writing a value that already matches the ROM byte, and that emulators let "the CPU
   win" ([UxROM](https://nesdev.org/wiki/UxROM), [Bus conflict](https://www.nesdev.org/wiki/Bus_conflict)).
   *So CPU-wins is the safe choice for playback. Our dumper already ANDs on the hardware side, which is
   correct there.*
4. **MMC3 has more registers than PRG banking.** $A001 controls PRG-RAM protection, and its bit meaning
   is disputed across revisions. One report says FCEUltra "ignored $A001 for mapper 4 entirely"
   ([Talk:MMC3](https://www.nesdev.org/wiki/Talk:MMC3)). MMC6 (StarTropics) behaves differently
   ([MMC6](https://www.nesdev.org/wiki/MMC6)). *Ignore $A001 and keep $6000-$7FFF always read/write, as
   `wram` already does. The scanline IRQ ($C000-$E001) needs a PPU we don't have, so make it a no-op.
   Sound normally runs from NMI, and that's what our discovery method looks for.*
5. **The driver may sit in a switchable bank.** In NSF terms, a ripper has to pick which banks are mapped
   at INIT; the NSF header's 8 bank bytes exist for that reason
   ([NESdev wiki: NSF](https://nesdev.org/wiki/NSF)). A game's NMI normally switches to the sound bank,
   calls the driver, and switches back. Our player calls `play` directly instead of NMI, so it has to set
   that bank itself before every call, or it will run whatever code happens to be mapped.
6. **PRG size and speed on the ESP32.** Banked carts reach 256-512 KiB (`max_prg 0x80000` in cartdump.c),
   which is far over internal SRAM. ESP32 NES emulators run MMC3 games at full speed: about 59.6 FPS for Kirby's
   Adventure is self-reported by Anemoia-ESP32, and Hackster measured about 51 FPS for the full emulator
   ([Hackster](https://www.hackster.io/news/relive-the-8-bit-era-with-this-diy-esp32-handheld-project-f9e99f6ebe1f)).
   For S3 builds, "the OPI PSRAM setting is the most critical setting"
   ([ESP32-S3 NES tutorial](https://www.hackster.io/dsnindustries/how-i-build-working-esp32-based-nes-emulator-in-2026-688b38)).
   A sound-only player does a small fraction of that work, so ROM reads from cached PSRAM should be fine.
   Measure it before adding a bank cache.

## Existing tools people use or compare

| Tool | Key features | Weakness for us |
|---|---|---|
| [Retro Song Bird](https://notebookcheck.net/Retro-Song-Bird-turns-Game-Boy-cartridges-into-music-cassettes.1451743.0.html) | Cart slot, emulated sound, about 1,900 titles, Wi-Fi track browser, ROM/save backup, open API. | Game Boy only, closed source. Its title count shows that **per-title coverage is the product**. |
| NSF players ([nsfplay](https://github.com/bbbradsmith/nsfplay), Game_Music_Emu) | Accurate 2A03 plus expansion chips, NSF 4 KiB bank model. | They need ripped NSF files (copyrighted code) and can't play a cart. Their $5FF8 model is the one our core already uses, and we can reuse it. |
| Mesen / Nestopia / FCEUX | Reference mapper behaviour (MMC1 RMW, bus conflicts). | Full emulators, far more than we need. Use them as a behaviour reference and to check a dump, not as code. |
| [OSCR cartreader](https://github.com/sanni/cartreader) | Dumps many NES mappers. | Doesn't play. Our dumper already covers its part. |
| [Fisher NES Music Box](https://www.tindie.com/products/denjhang/fisher-nes-music-box-2a03-nsfvgm-player/) | Real 2A03 hardware, plays NSF/VGM. | Plays files, not carts. |
| [Cartridge](https://www.github.com/connornishijima/Cartridge), pretendo | APU on ESP32. | They need pre-extracted VGM or APU logs. |

## Recommendations: what to build (core and host only, plus tests)

1. **Put a small PRG mapper model in `core/`, and make it work by writing into the existing `bank[8]` 4 KiB
   slots.** Add `mapper` to `nsf_player_t`, route writes at $8000-$FFFF in `nsf_mem_write` (when
   `cart_mode`) to a `mapper_write()`, and have each register change recompute the 8 slots. `rom_byte` and
   the NSF path stay unchanged. Get the PRG decoding from `host/cartsim.h`: move the shared logic into a core
   file that both the player and cartsim use, so the dumper tests and the player can't drift apart. MMC1:
   shift register, bit-7 reset, ignore the second of two consecutive-cycle writes, modes 0-3, SUROM outer
   bank via CHR0 bit 4. UxROM: a 16 KiB bank at $8000 with the last bank fixed, and the CPU value wins (no
   bus-conflict AND). MMC3: $8000/$8001 R6/R7, PRG mode bit 6, second-last bank fixed, IRQ and $A001
   ignored. Start state: MMC1 mode 3 with the last bank at $C000, UxROM bank 0, MMC3 R6=0 R7=1 mode 0.
2. **Let `nsf_open_cart` take a mapper and any power-of-two PRG size up to 512 KiB.** Keep the current
   signature working for mapper 0, so the existing tests and the `demo_nrom` hash stay byte-identical. That
   gives a regression check for free.
3. **Add an optional bank field to carts.json and apply it before INIT and before every PLAY.** For example,
   `"init_bank"`/`"play_bank"` gives the value that the cart's own NMI writes to the mapper before
   `JSR play`. The `discovered_with` note should record that write. Default: no write, which works when the
   driver is in the fixed bank (common on UxROM and MMC1). Bump `"schema"` only if the loader rejects unknown
   keys. Update DISCOVERY.md so REA loads the **fixed** bank at $C000 (or $E000 on MMC3) and records the bank
   write found in the NMI handler.
4. **Prove it with original banked test ROMs, not commercial dumps.** Extend `tools/make_demo_rom.py` to
   build an MMC1, a UxROM and an MMC3 demo. Put the driver code in the fixed bank and the note and song data
   in a **switchable** bank, so playback only makes sound if bank switching works, and put a decoy bank
   holding different data. Add an MMC1 reset done with `INC` on a ROM $FF byte to cover the RMW quirk. Tests:
   each ROM renders non-silent, the output hash is fixed, and it **differs** from the output when banking is
   turned off. The full round trip (cartsim dump → CRC → carts.json → play) runs in `test_e2e.py`. Use the
   `model-based-state-testing` skill for a Hypothesis test that compares random mapper-register write
   sequences against `cartsim.h`'s address decoding.
5. **Don't do the firmware part now.** `main.c` still needs a mapper-aware dump into PSRAM
   (`heap_caps_malloc(…, MALLOC_CAP_SPIRAM)`, replacing `PRG_MAX 0x8000` and the hard-coded mapper 0). The
   2026-12-11 check-in blocks new firmware work until #12 passes on a real board, and the original check-in
   said "Add MMC1/UxROM only after [an NROM cart plays]". Do the core, host and tests now, and write down the
   firmware diff as a follow-up for after bring-up. Don't add the CHR side, the PPU, MMC3 IRQ timing,
   expansion audio or other mappers: they don't affect sound.

## For the plan step

- Files to touch: `core/include/nsf.h`, `core/src/nsf.c`, a new `core/src/mapper.c`/`.h` (shared with
  `host/cartsim.h`), `host/nesjb_render.c` (pass the iNES mapper to `cart` mode; `prg_of` already parses it),
  `tools/make_demo_rom.py`, `tests/test_core.c`, `tests/test_e2e.py`, `carts.json`, `docs/DISCOVERY.md`,
  README status table.
- Build and test commands (from the check-in): `pwsh -File build.ps1`, then `python -m pytest -q tests`.
  Run `python -P` for the tools (py65 is in user site-packages).
- Checked: `cpu6502.c` does **not** do the RMW dummy write. INC/DEC/ASL/LSR/ROL/ROR (lines 234-248) and the
  illegal RMW ops (287-299) call `WR(ea, new)` once. So `INC $8xxx` on a ROM $FF byte writes only $00 to
  MMC1 and never resets it, which is the opposite of real hardware. Smallest fix: write the original value
  first (`WR(ea, old); WR(ea, new)`) in those cases, which is what the real 6502 does, and have MMC1 ignore a
  write that follows another write in the same instruction (e.g. a flag the CPU sets for the second RMW
  write). This edits the frozen CPU core, so keep it to those lines and confirm the `demo_nrom` hash stays the
  same. The demo only uses RMW on zero page, so it should.
- Open risk: real carts whose sound runs from the MMC3 IRQ instead of NMI won't work under recommendation 1.
  Note this as unsupported for now and don't build around it.
