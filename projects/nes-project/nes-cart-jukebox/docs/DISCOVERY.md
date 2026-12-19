# Adding a game to `carts.json` (driver discovery with REA)

Every game embeds its own sound driver. To play a cart we need four facts: **init** (address of the
routine that starts a song), **play** (the per-frame routine), which register carries the song number,
and the list of valid song numbers.

## 1. Get the PRG dump
- Insert the cart in the box. The serial log prints `PRG … crc32=XXXXXXXX`. A dump-to-USB command is not
  implemented yet. Until then, dump the cart's PRG with any dumper you trust (INL, OSCR); strip the 16-byte
  iNES header if it has one.
- Check: `build/nesjb_render info game.prg` must print the same CRC32 the box logged.

## 1b. Get a first suggestion (optional, host only)
```
pip install -r tools/requirements.txt          # py65, pinned
python tools/suggest_entry.py game.prg          # --json for machine output, --press-start 60 if music needs Start
```
It boots the PRG from RESET on py65, fires NMI every frame, and records which routine is on the call stack
at every APU write. It prints init/play/song_reg candidates with evidence (frame votes, call sites, the
`LDA/LDX/LDY #n` before the JSR, the register init consumes), a song sweep run the way the core runs carts,
and a draft `carts.json` entry. Treat it as a lead: confirm the addresses in REA (step 2) and by ear (step 3).
`tracks` defaults to the song numbers the game itself passed. The sweep also flags out-of-range numbers that
index past the song table, so listen before adding more. If it says play is `null`, the game writes the APU
directly in its NMI handler. Find the sound routine in REA.

## 2. Find play and init with REA (don't hand-trace)
Use the REA MCP tools (Ghidra provider, NMOS 6502):
1. `open_binary(path=game.prg, format="raw-binary", architecture="6502", entry_point="0xC000")`.
   Use $C000 for a 16 KiB PRG and $8000 for 32 KiB.
2. `read_bytes(0xFFFA, 6)` gives the NMI, RESET and IRQ vectors (little-endian).
3. `list_procedures` / `procedure_callees(<NMI address>)`: the callee that writes `$4000-$4017`
   (check it with `procedure_assembly`) is **play**. Some games write the APU directly inside the NMI handler;
   in that case play is the NMI's sound sub-routine, not the NMI itself, because play must end in `RTS`.
4. `xrefs(<play>)` and `xrefs` on the routine that writes `$4015` with `#$0F`, or that clears the driver's
   zero-page state. Its caller loads the song number just before the `JSR` (`LDA #n` means song_reg A,
   `LDX #n` means X). That routine is **init**.
5. Song numbers: look at the immediate values loaded before every `JSR init` (`xrefs(<init>)`), or find the
   song pointer table that init indexes.
6. `close_binary`.

Worked example (the repo's demo cart, verified 2026-12-10). The vectors were NMI=$C012, RESET=$C000.
`xrefs($C034)` returned only `$C012`, the NMI handler, and $C034 writes $4002/$4003/$400A/$400B,
so play=$C034. `xrefs($C017)` returned `$C007`, inside RESET right after `LDA #$00`, so init=$C017
with song_reg A. Result: the `carts.json` entry `82775A7A`.

## 3. Verify on the host
```
build/nesjb_render cart game.prg <init> <play> A <song> 10 out.wav
```
Listen to `out.wav`. If init times out, the driver probably waits on game state (some games call init
only after a fade-out). Try the next routine up the call chain.

## 4. Add the entry
Append it to `carts.json` (crc32, title, mapper (0, 1, 2 or 4), prg_size, init, play, song_reg, tracks,
max_seconds, discovered_with, and `bank_writes` for a banked cart), then run `python -m pytest tests -q`.
The firmware build regenerates `firmware/src/cartdb_gen.c` automatically. It still holds only the mapper-0
entries: the host player handles mappers 1, 2 and 4, but the firmware stays NROM-only until the board
bring-up is done.

## Banked carts (MMC1, UxROM, MMC3)
On a banked cart only part of the PRG is visible at a time, so the addresses in `carts.json` are CPU
addresses **with the banks the game had mapped when it called the driver**. The steps above still apply,
with these changes:

1. **Open the fixed bank in REA**, not the whole dump. The reset/NMI vectors and (almost always) the NMI
   handler live in the bank that never moves:
   - MMC1 (mapper 1) and UxROM (mapper 2): the **last 16 KiB** of the PRG, at `$C000`. Cut it out
     (`prg[-0x4000:]`) and `open_binary(..., entry_point="0xC000")` with base `$C000`.
   - MMC3 (mapper 4): the **last 8 KiB**, at `$E000` (`prg[-0x2000:]`, base `$E000`).
2. **Find the bank switch in the NMI handler before `JSR play`.** Read the NMI handler from the vector at
   `$FFFA` and list the stores to `$8000-$FFFF` that run before the `JSR` to the sound routine. Those
   are the mapper writes that bring the driver (or its data) into view. Record them in order as
   `bank_writes`: `[["addr_hex", "value_hex"], ...]`, at most 8, each address `$8000-$FFFF`.
   - UxROM: usually `LDA #n; STA table+n` (the game writes where the ROM already holds `n`, to avoid a
     bus conflict). Record `[["<table+n>", "0n"]]`.
   - MMC3: `LDA #6; STA $8000; LDA #b; STA $8001` (R6, the `$8000` window) or `#7` (R7, `$A000`).
     Record both writes, select first: `[["8000", "06"], ["8001", "0b"]]`. Check bit 6 of the select
     value: it swaps which window R6 controls.
   - MMC1: five `STA $E000` (one bit each, LSB first, usually with `LSR A` between them) select a 16 KiB
     bank. Record all five writes with values `0`/`1`. If a routine does it, read the bank number from
     the caller's `LDA #n` and write out the five bits.
   - If play itself is in a switchable bank, take the bank number from those writes and load that bank
     in a second REA session at `$8000` (MMC1/UxROM: 16 KiB, MMC3: 8 KiB at `$8000` or `$A000`) to read it.
   - No writes before `JSR play` (driver and data in the fixed bank, or INIT selects the bank itself, as
     in the MMC1 demo): leave `bank_writes` out or `[]`.
   The player applies `bank_writes` straight to the mapper after its power-on reset (before INIT) and
   before every new PLAY call. It doesn't restore anything after the call. Bank switches that INIT or
   PLAY do themselves run on the emulated mapper as normal, including the MMC1 "INC on a ROM $FF" reset.
3. **Verify with the 11-argument form** of `nesjb_render cart`, which takes the mapper and the writes:
   ```
   build/nesjb_render cart game.prg <init> <play> A <song> 10 out.wav 4 8000=06,8001=05
   build/nesjb_render cart game.prg <init> <play> A <song> 10 out.wav 1 -
   ```
   `MAPPER` is decimal (0, 1, 2 or 4) and `WRITES` is `ADDR=VAL,...` in hex, or `-` for none. Try the
   same command with `-` as well: if the bank writes matter, the two renders should sound different.
   Note that `tools/suggest_entry.py` is not mapper-aware, so its addresses are only a hint on banked carts.

Worked examples: the repo's banked demo carts (`tests/fixtures/demo_mmc1.nes`, `demo_uxrom.nes`,
`demo_mmc3.nes`, built by `tools/make_demo_rom.py`). Their drivers sit in the fixed bank and read song
tables from the `$8000` window. A decoy table two octaves higher sits in the power-on bank, so a missing
bank switch is easy to hear. Their `carts.json` entries show the three shapes of `bank_writes`: none
(MMC1, INIT switches), one write to a bank table (UxROM `C071=02`), and select + data (MMC3).
