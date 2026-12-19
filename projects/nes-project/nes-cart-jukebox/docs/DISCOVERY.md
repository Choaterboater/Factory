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
Append it to `carts.json` (crc32, title, mapper 0, prg_size, init, play, song_reg, tracks, max_seconds,
discovered_with), then run `python -m pytest tests -q`. The firmware build regenerates
`firmware/src/cartdb_gen.c` automatically.
