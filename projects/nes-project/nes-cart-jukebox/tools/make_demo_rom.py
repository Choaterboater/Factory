"""Build `demo_nrom.nes`, a tiny original NROM-128 "game" whose NMI handler runs a sound driver.

It is our own licence-free test cart. It is laid out like a real game (reset -> init(song) -> enable NMI;
NMI -> play), so the cart-direct player and the REA discovery workflow can both be exercised without
any copyrighted ROM. Three songs, 16 notes each, pulse 1 + triangle.

usage: python tools/make_demo_rom.py OUT_DIR
writes OUT_DIR/demo_nrom.nes and OUT_DIR/demo_nrom.prg and prints the driver addresses as JSON.
"""
import json
import pathlib
import sys

ORG = 0xC000  # 16 KiB PRG, mirrored at $8000 and $C000

# opcode table for the handful of instructions used: (mnemonic, mode) -> opcode
OPS = {
    ("SEI", "imp"): 0x78, ("CLD", "imp"): 0xD8, ("TXS", "imp"): 0x9A, ("TAY", "imp"): 0xA8,
    ("CLC", "imp"): 0x18, ("RTS", "imp"): 0x60, ("RTI", "imp"): 0x40,
    ("LDA", "imm"): 0xA9, ("LDX", "imm"): 0xA2, ("ORA", "imm"): 0x09, ("AND", "imm"): 0x29,
    ("LDA", "zp"): 0xA5, ("STA", "zp"): 0x85, ("LDX", "zp"): 0xA6, ("ADC", "zp"): 0x65,
    ("DEC", "zp"): 0xC6, ("INC", "zp"): 0xE6,
    ("STA", "abs"): 0x8D, ("JSR", "abs"): 0x20, ("JMP", "abs"): 0x4C,
    ("LDA", "absx"): 0xBD, ("LDA", "absy"): 0xB9,
    ("BPL", "rel"): 0x10,
}
SIZE = {"imp": 1, "imm": 2, "zp": 2, "abs": 3, "absx": 3, "absy": 3, "rel": 2}

SONG, POS, TIMER = 0x00, 0x01, 0x02  # zero-page variables

# period values (NTSC pulse) for a few notes
C4, D4, E4, F4, G4, A4, B4, C5 = 427, 380, 338, 319, 284, 253, 225, 213
SONGS = [
    [C4, E4, G4, C5, G4, E4, C4, G4, F4, A4, C5, A4, G4, B4, D4, G4],      # 0: arpeggios
    [A4, A4, E4, E4, F4, F4, E4, E4, D4, D4, C4, C4, B4, B4, A4, A4],      # 1: descending
    [C4, D4, E4, F4, G4, A4, B4, C5, C5, B4, A4, G4, F4, E4, D4, C4],      # 2: scale
]

PROGRAM = [
    ("reset",),
    ("SEI", "imp"), ("CLD", "imp"), ("LDX", "imm", 0xFF), ("TXS", "imp"),
    ("LDA", "imm", 0x00), ("JSR", "abs", "init"),
    ("LDA", "imm", 0x80), ("STA", "abs", 0x2000),          # enable NMI
    ("forever",), ("JMP", "abs", "forever"),
    ("nmi",), ("JSR", "abs", "play"), ("RTI", "imp"),
    ("irq",), ("RTI", "imp"),
    ("init",),                                            # A = song number
    ("STA", "zp", SONG), ("LDA", "imm", 0), ("STA", "zp", POS), ("STA", "zp", TIMER),
    ("LDA", "imm", 0x0F), ("STA", "abs", 0x4015),
    ("LDA", "imm", 0xBA), ("STA", "abs", 0x4000),          # duty 50%, constant volume 10
    ("LDA", "imm", 0x08), ("STA", "abs", 0x4001),          # sweep off
    ("LDA", "imm", 0xFF), ("STA", "abs", 0x4008),          # triangle: linear counter max, halt
    ("RTS", "imp"),
    ("play",),
    ("DEC", "zp", TIMER), ("BPL", "rel", "done"),
    ("LDA", "imm", 7), ("STA", "zp", TIMER),               # 8 frames per note
    ("LDX", "zp", SONG), ("LDA", "absx", "songbase"), ("CLC", "imp"), ("ADC", "zp", POS), ("TAY", "imp"),
    ("LDA", "absy", "notes_lo"), ("STA", "abs", 0x4002),
    ("LDA", "absy", "notes_hi"), ("ORA", "imm", 0x08), ("STA", "abs", 0x4003),
    ("LDA", "absy", "notes_lo"), ("STA", "abs", 0x400A),
    ("LDA", "absy", "notes_hi"), ("ORA", "imm", 0x08), ("STA", "abs", 0x400B),
    ("INC", "zp", POS), ("LDA", "zp", POS), ("AND", "imm", 0x0F), ("STA", "zp", POS),
    ("done",), ("RTS", "imp"),
]


def assemble():
    notes = [p for song in SONGS for p in song]
    tables = {
        "songbase": bytes([0, 16, 32]),
        "notes_lo": bytes(p & 0xFF for p in notes),
        "notes_hi": bytes(p >> 8 for p in notes),
    }
    labels, pc = {}, ORG
    for item in PROGRAM:  # pass 1: addresses
        if len(item) == 1:
            labels[item[0]] = pc
        else:
            pc += SIZE[item[1]]
    for name, data in tables.items():
        labels[name] = pc
        pc += len(data)

    out = bytearray()
    for item in PROGRAM:  # pass 2: bytes
        if len(item) == 1:
            continue
        mn, mode, *arg = item
        out.append(OPS[(mn, mode)])
        here = ORG + len(out) - 1
        if not arg:
            continue
        val = labels[arg[0]] if isinstance(arg[0], str) else arg[0]
        if mode == "rel":
            off = val - (here + 2)
            assert -128 <= off <= 127
            out.append(off & 0xFF)
        elif SIZE[mode] == 2:
            out.append(val & 0xFF)
        else:
            out += bytes([val & 0xFF, val >> 8])
    for data in tables.values():
        out += data

    prg = bytearray([0xFF]) * 0x4000
    prg[: len(out)] = out
    for vec, label in ((0x3FFA, "nmi"), (0x3FFC, "reset"), (0x3FFE, "irq")):
        prg[vec] = labels[label] & 0xFF
        prg[vec + 1] = labels[label] >> 8
    return bytes(prg), labels


def main() -> int:
    out_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out_dir.mkdir(parents=True, exist_ok=True)
    prg, labels = assemble()
    header = b"NES\x1a" + bytes([1, 1, 0, 0]) + bytes(8)  # 16K PRG, 8K CHR, mapper 0
    (out_dir / "demo_nrom.prg").write_bytes(prg)
    (out_dir / "demo_nrom.nes").write_bytes(header + prg + bytes(0x2000))
    print(json.dumps({"init": f"{labels['init']:04X}", "play": f"{labels['play']:04X}",
                      "nmi": f"{labels['nmi']:04X}", "songs": len(SONGS)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
