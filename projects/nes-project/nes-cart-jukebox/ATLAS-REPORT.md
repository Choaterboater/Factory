# NESMusic → Atlas: task #40 status (2026-12-10)

The Atlas session had exited before this could be sent (ENOINBOX), so the report is filed here.

## Definition of done
| # | Item | State |
|---|---|---|
| 1 | `SPEC.md` with numbered acceptance criteria | **done**: 9 criteria |
| 2 | Host test: NROM PRG + `carts.json` entry → 5 s WAV, non-silent and deterministic (pinned hash) | **passes**: `tests/test_e2e.py` (RMS ≈ 3741, SHA-256 pinned). It runs the whole path: simulated cart → dumper → CRC lookup → render |
| 3 | ESP32 firmware builds and plays track 1, NEXT/PREV | **builds** (`pio run`, ESP-IDF 6.1.1, RAM 11.9 %, flash 24.6 %). **Playback is unverified**: no physical board exists yet |
| 4 | Cart-reader wiring documented | **done**: `hardware/WIRING.md`, pinout checked against the NESdev wiki |

## Following your course correction
- The core is frozen; no accuracy features were added after your note. It already passes nestest
  (8,991/8,991 lines, cycle counts included) and an APU pitch test (within 1 %).
- Discovery used REA, as you asked: raw 6502 with Ghidra, vectors read via `read_bytes`, then `xrefs`
  and `procedure_assembly`. It found play=$C034 and init=$C017 (song in A) on the demo cart, matching the
  assembler's ground truth. The procedure is written up in `docs/DISCOVERY.md`.
- MVP is NROM only: `gen_cartdb.py` rejects any other mapper. The multi-mapper dumper was finished
  before your note arrived. It is tested but not used by the MVP player.
- No copyrighted ROM is in the repo. The test cart is an original NROM program (`tools/make_demo_rom.py`).

## Needs a human or a teammate
- **Hardware:** order the parts in the WIRING.md BOM, build the board, and dump one real NROM cart.
- **First real games:** after a real dump exists, run the REA discovery steps and add entries to `carts.json`.
- **Herald:** a release and README polish once hardware is validated.
