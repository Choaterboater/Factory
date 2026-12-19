"""Build original licence-free demo carts whose NMI handler runs a small sound driver.

`demo_nrom.nes` is an NROM-128 "game" laid out like a real one (reset -> init(song) -> enable NMI;
NMI -> play), so the cart-direct player and the REA discovery workflow can both be exercised without
any copyrighted ROM. Three songs, 16 notes each, pulse 1 + triangle.

`demo_mmc1`, `demo_uxrom` and `demo_mmc3` (64 KiB PRG + 8 KiB CHR each) run the same driver from the
fixed bank, but read the song tables from $8000, the switchable window. The real tables sit in one
switchable bank (16K bank 2 / 16K bank 2 / 8K bank 5) and a decoy copy sits in the power-on bank, so a
missing bank switch is audible. The decoy's periods are quartered (two octaves up), not halved: the
triangle shares the table and sounds an octave below the pulse, so with halved periods the decoy's
triangle would land exactly on the real pulse's C4. Quartered, the decoy's first note puts the pulse
on C6 and the triangle on C5 (1789773/(32*107) = 522.7 Hz), and nothing near C4. MMC1 selects the bank in
INIT (INC-on-$FF reset idiom, then 5 serial writes); UxROM and MMC3 select it in the NMI before
`JSR play`, which carts.json reproduces with `bank_writes`. Each banked demo plays its own variation of
the three songs (see song_tables), so the four demo carts all sound, and hash, differently.

usage: python tools/make_demo_rom.py OUT_DIR
writes OUT_DIR/demo_{nrom,mmc1,uxrom,mmc3}.{nes,prg} and prints one JSON line per cart with the driver
addresses (the first line is the NROM cart, unchanged).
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
    ("STA", "abs"): 0x8D, ("JSR", "abs"): 0x20, ("JMP", "abs"): 0x4C, ("INC", "abs"): 0xEE,
    ("LSR", "acc"): 0x4A,
    ("LDA", "absx"): 0xBD, ("LDA", "absy"): 0xB9,
    ("BPL", "rel"): 0x10,
}
SIZE = {"imp": 1, "acc": 1, "imm": 2, "zp": 2, "abs": 3, "absx": 3, "absy": 3, "rel": 2}

SONG, POS, TIMER = 0x00, 0x01, 0x02  # zero-page variables

# period values (NTSC pulse) for a few notes
C4, D4, E4, F4, G4, A4, B4, C5 = 427, 380, 338, 319, 284, 253, 225, 213
SONGS = [
    [C4, E4, G4, C5, G4, E4, C4, G4, F4, A4, C5, A4, G4, B4, D4, G4],      # 0: arpeggios
    [A4, A4, E4, E4, F4, F4, E4, E4, D4, D4, C4, C4, B4, B4, A4, A4],      # 1: descending
    [C4, D4, E4, F4, G4, A4, B4, C5, C5, B4, A4, G4, F4, E4, D4, C4],      # 2: scale
]

INIT_TAIL = [                                             # after the song number is in SONG
    ("LDA", "imm", 0), ("STA", "zp", POS), ("STA", "zp", TIMER),
    ("LDA", "imm", 0x0F), ("STA", "abs", 0x4015),
    ("LDA", "imm", 0xBA), ("STA", "abs", 0x4000),          # duty 50%, constant volume 10
    ("LDA", "imm", 0x08), ("STA", "abs", 0x4001),          # sweep off
    ("LDA", "imm", 0xFF), ("STA", "abs", 0x4008),          # triangle: linear counter max, halt
    ("RTS", "imp"),
]
PLAY = [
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


def make_program(nmi_bank=(), init_bank=()):
    """reset/nmi/irq/init/play. nmi_bank runs before JSR play, init_bank right after init stores A."""
    return [
        ("reset",),
        ("SEI", "imp"), ("CLD", "imp"), ("LDX", "imm", 0xFF), ("TXS", "imp"),
        ("LDA", "imm", 0x00), ("JSR", "abs", "init"),
        ("LDA", "imm", 0x80), ("STA", "abs", 0x2000),      # enable NMI
        ("forever",), ("JMP", "abs", "forever"),
        ("nmi",), *nmi_bank, ("JSR", "abs", "play"), ("RTI", "imp"),
        ("irq",), ("RTI", "imp"),
        ("init",),                                        # A = song number
        ("STA", "zp", SONG), *init_bank, *INIT_TAIL,
        *PLAY,
    ]


PROGRAM = make_program()


def song_tables(decoy=False, variant=0):
    """variant k rotates notes 2-16 of every song by k, so each banked demo has its own tunes (and render
    hash) while every song keeps its first note; the NROM cart is variant 0 (the original songs)."""
    songs = [s[:1] + s[1 + variant:] + s[1:1 + variant] for s in SONGS]
    notes = [p >> 2 if decoy else p for song in songs for p in song]
    return {
        "songbase": bytes([0, 16, 32]),
        "notes_lo": bytes(p & 0xFF for p in notes),
        "notes_hi": bytes(p >> 8 for p in notes),
    }


def link(program, org, data, labels=None):
    """Two-pass assembler: code at org, then the data blobs. Returns (bytes, labels)."""
    labels, pc = dict(labels or {}), org
    for item in program:  # pass 1: addresses
        if len(item) == 1:
            labels[item[0]] = pc
        else:
            pc += SIZE[item[1]]
    for name, blob in data.items():
        labels[name] = pc
        pc += len(blob)

    out = bytearray()
    for item in program:  # pass 2: bytes
        if len(item) == 1:
            continue
        mn, mode, *arg = item
        out.append(OPS[(mn, mode)])
        here = org + len(out) - 1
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
    for blob in data.values():
        out += blob
    return bytes(out), labels


def put_vectors(bank, labels):
    for vec, label in ((len(bank) - 6, "nmi"), (len(bank) - 4, "reset"), (len(bank) - 2, "irq")):
        bank[vec] = labels[label] & 0xFF
        bank[vec + 1] = labels[label] >> 8


def assemble():
    code, labels = link(PROGRAM, ORG, song_tables())
    prg = bytearray([0xFF]) * 0x4000
    prg[: len(code)] = code
    put_vectors(prg, labels)
    return bytes(prg), labels


# Banked demos: 64 KiB PRG. "fixed" = size/org of the bank holding the driver and vectors,
# "real"/"decoy" = (bank size, bank index) holding the tables read at $8000.
TABLES_AT_8000 = {"songbase": 0x8000, "notes_lo": 0x8003, "notes_hi": 0x8003 + 48}
BANKED = {
    "mmc1": {"mapper": 1, "fixed": (0x4000, 0xC000), "real": (0x4000, 2), "decoy": (0x4000, 0), "variant": 1},
    "uxrom": {"mapper": 2, "fixed": (0x4000, 0xC000), "real": (0x4000, 2), "decoy": (0x4000, 0), "variant": 2},
    "mmc3": {"mapper": 4, "fixed": (0x2000, 0xE000), "real": (0x2000, 5), "decoy": (0x2000, 0), "variant": 3},
}


def banked_program(kind):
    if kind == "mmc1":
        # MMC1 reset idiom (INC on a ROM $FF: the $FF write resets, the $00 RMW write is ignored),
        # then PRG register ($E000) = 2, one bit per write, LSB first.
        init_bank = [("INC", "abs", "ff_byte"), ("LDA", "imm", 2)]
        for _ in range(5):
            init_bank += [("STA", "abs", 0xE000), ("LSR", "acc")]
        return make_program(init_bank=init_bank), {"ff_byte": b"\xff"}
    if kind == "uxrom":
        # bus-conflict safe: write 2 where the ROM also holds 2. The table runs 00-07 like a real UNROM
        # game's, so the dumper's size probe (it writes banks 4 and 5 the same way) is safe too.
        return make_program(nmi_bank=[("LDA", "imm", 2), ("STA", "abs", "banktable_2")]), \
            {"banktable": bytes([0, 1]), "banktable_2": bytes([2, 3, 4, 5, 6, 7])}
    # mmc3: R6 (the $8000 window in PRG mode 0) = 8K bank 5
    return make_program(nmi_bank=[("LDA", "imm", 6), ("STA", "abs", 0x8000),
                                  ("LDA", "imm", 5), ("STA", "abs", 0x8001)]), {}


def assemble_banked(kind):
    cfg = BANKED[kind]
    program, data = banked_program(kind)
    fsize, org = cfg["fixed"]
    code, labels = link(program, org, data, TABLES_AT_8000)
    prg = bytearray([0xFF]) * 0x10000
    fixed = bytearray([0xFF]) * fsize
    fixed[: len(code)] = code
    put_vectors(fixed, labels)
    prg[-fsize:] = fixed
    for which, decoy in (("real", False), ("decoy", True)):
        bsize, idx = cfg[which]
        blob = b"".join(song_tables(decoy, cfg["variant"]).values())
        prg[idx * bsize: idx * bsize + len(blob)] = blob
    bank_writes = []
    if kind == "uxrom":
        assert labels["banktable_2"] == labels["banktable"] + 2  # the NMI stores to banktable+2
        bank_writes = [[f"{labels['banktable_2']:04X}", "02"]]
    elif kind == "mmc3":
        bank_writes = [["8000", "06"], ["8001", "05"]]
    return bytes(prg), labels, bank_writes


def ines(prg, mapper):
    header = b"NES\x1a" + bytes([len(prg) // 0x4000, 1, (mapper & 0x0F) << 4, mapper & 0xF0]) + bytes(8)
    return header + prg + bytes(0x2000)


def main() -> int:
    out_dir = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out_dir.mkdir(parents=True, exist_ok=True)
    prg, labels = assemble()
    header = b"NES\x1a" + bytes([1, 1, 0, 0]) + bytes(8)  # 16K PRG, 8K CHR, mapper 0
    (out_dir / "demo_nrom.prg").write_bytes(prg)
    (out_dir / "demo_nrom.nes").write_bytes(header + prg + bytes(0x2000))
    print(json.dumps({"init": f"{labels['init']:04X}", "play": f"{labels['play']:04X}",
                      "nmi": f"{labels['nmi']:04X}", "songs": len(SONGS)}))
    for kind, cfg in BANKED.items():
        prg, labels, bank_writes = assemble_banked(kind)
        (out_dir / f"demo_{kind}.prg").write_bytes(prg)
        (out_dir / f"demo_{kind}.nes").write_bytes(ines(prg, cfg["mapper"]))
        print(json.dumps({"cart": f"demo_{kind}", "mapper": cfg["mapper"], "init": f"{labels['init']:04X}",
                          "play": f"{labels['play']:04X}", "nmi": f"{labels['nmi']:04X}",
                          "bank_writes": bank_writes, "songs": len(SONGS)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
