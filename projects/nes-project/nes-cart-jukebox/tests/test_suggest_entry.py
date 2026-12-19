"""Tests for tools/suggest_entry.py (host only, needs py65 from tools/requirements.txt).

Run: python -m pytest tests/test_suggest_entry.py -q
"""
import json
import pathlib
import sys

import pytest

pytest.importorskip("py65")
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import suggest_entry as se  # noqa: E402

OPC = {v: k for k, v in reversed(list(enumerate(se.OPINFO))) if v[0] != "???"}
SIZE = {"imp": 1, "acc": 1, "imm": 2, "zpg": 2, "zpx": 2, "zpy": 2, "rel": 2, "inx": 2, "iny": 2,
        "abs": 3, "abx": 3, "aby": 3, "ind": 3}


def assemble(program, vectors, org=0xC000):
    """Tiny two-pass assembler: items are ("label",) or (mnemonic, mode[, operand or label])."""
    labels, pc = {}, org
    for it in program:
        if len(it) == 1:
            labels[it[0]] = pc
        else:
            pc += SIZE[it[1]]
    out = bytearray()
    for it in program:
        if len(it) == 1:
            continue
        mn, mode, *arg = it
        here = org + len(out)
        out.append(OPC[(mn, mode)])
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
    prg = bytearray([0xFF]) * 0x4000
    prg[: len(out)] = out
    for off, name in zip((0x3FFA, 0x3FFC, 0x3FFE), vectors):
        prg[off], prg[off + 1] = labels[name] & 0xFF, labels[name] >> 8
    return bytes(prg), labels


# A "real-game-shaped" driver: vblank waits, RAM wipe, song number in X, play nested under a
# frame-update routine and split into per-channel helpers. 4 songs; table-driven note periods.
SONG, POS, TIMER = 0x10, 0x11, 0x12
NESTED = [
    ("reset",), ("SEI", "imp"), ("CLD", "imp"), ("LDX", "imm", 0xFF), ("TXS", "imp"),
    ("vb1",), ("LDA", "abs", 0x2002), ("BPL", "rel", "vb1"),
    ("JSR", "abs", "clear_ram"),
    ("vb2",), ("LDA", "abs", 0x2002), ("BPL", "rel", "vb2"),
    ("LDX", "imm", 2), ("JSR", "abs", "snd_init"),
    ("LDA", "imm", 0x80), ("STA", "abs", 0x2000),
    ("forever",), ("JMP", "abs", "forever"),
    ("clear_ram",), ("LDA", "imm", 0), ("TAX", "imp"),
    ("cr",), ("STA", "zpx", 0x00), ("STA", "abx", 0x0200), ("STA", "abx", 0x0300), ("INX", "imp"),
    ("BNE", "rel", "cr"), ("RTS", "imp"),
    ("nmi",), ("PHA", "imp"), ("TXA", "imp"), ("PHA", "imp"),
    ("JSR", "abs", "update"), ("PLA", "imp"), ("TAX", "imp"), ("PLA", "imp"), ("RTI", "imp"),
    ("irq",), ("RTI", "imp"),
    ("update",), ("JSR", "abs", "ppu_stuff"), ("JSR", "abs", "snd_play"), ("RTS", "imp"),
    ("ppu_stuff",), ("LDA", "imm", 0), ("STA", "abs", 0x2005), ("STA", "abs", 0x2005), ("RTS", "imp"),
    ("snd_init",), ("STX", "zpg", SONG), ("LDA", "imm", 0), ("STA", "zpg", POS), ("STA", "zpg", TIMER),
    ("LDA", "imm", 0x0F), ("STA", "abs", 0x4015), ("LDA", "imm", 0xBA), ("STA", "abs", 0x4000),
    ("STA", "abs", 0x4004), ("LDA", "imm", 0x08), ("STA", "abs", 0x4001), ("STA", "abs", 0x4005),
    ("RTS", "imp"),
    ("snd_play",), ("DEC", "zpg", TIMER), ("BPL", "rel", "sp_done"),
    ("LDA", "imm", 5), ("STA", "zpg", TIMER),
    ("LDA", "zpg", SONG), ("ASL", "acc"), ("ASL", "acc"), ("ASL", "acc"), ("CLC", "imp"),
    ("ADC", "zpg", POS), ("TAY", "imp"),
    ("JSR", "abs", "ch1"), ("JSR", "abs", "ch2"),
    ("INC", "zpg", POS), ("LDA", "zpg", POS), ("AND", "imm", 7), ("STA", "zpg", POS),
    ("sp_done",), ("RTS", "imp"),
    ("ch1",), ("LDA", "aby", "lo"), ("STA", "abs", 0x4002), ("LDA", "imm", 0x08), ("STA", "abs", 0x4003),
    ("RTS", "imp"),
    ("ch2",), ("LDA", "aby", "lo"), ("LSR", "acc"), ("STA", "abs", 0x4006), ("LDA", "imm", 0x08),
    ("STA", "abs", 0x4007), ("RTS", "imp"),
    ("lo",),
]


def nested_prg():
    prog = list(NESTED)
    # 4 songs x 8 notes, appended as raw "instructions" would be awkward: patch bytes after assembly
    prg, labels = assemble(prog, ("nmi", "reset", "irq"))
    prg = bytearray(prg)
    off = labels["lo"] - 0xC000
    for i in range(32):
        prg[off + i] = 0x20 + 5 * i
    return bytes(prg), labels


def test_reg_effects():
    assert se.reg_effects(0x85) == ({"A"}, set())          # STA zp
    assert se.reg_effects(0x86) == ({"X"}, set())          # STX zp
    assert se.reg_effects(0xBD) == ({"X"}, {"A"})          # LDA abs,X
    assert se.reg_effects(0xAA) == ({"A"}, {"X"})          # TAX
    assert se.reg_effects(0x0A) == ({"A"}, {"A"})          # ASL A


def test_demo_cart_matches_carts_json():
    prg = se.load_prg(ROOT / "tests" / "fixtures" / "demo_nrom.prg")
    r = se.suggest(prg, frames=60, songs=4, sweep_frames=40)
    entry = next(e for e in json.loads((ROOT / "carts.json").read_text())["carts"] if e["crc32"] == r["crc32"])
    got = r["carts_json_entry"]
    assert (got["init"], got["play"], got["song_reg"]) == (entry["init"], entry["play"], entry["song_reg"])
    assert got["tracks"] == [0]                                  # the value RESET passes
    assert r["init_candidates"][0]["song_reg_source"] == "dataflow"
    assert r["init_candidates"][0]["sweep"]["distinct_songs"][:3] == [0, 1, 2]


def test_ines_header_is_stripped(tmp_path):
    prg = se.load_prg(ROOT / "tests" / "fixtures" / "demo_nrom.prg")
    assert se.load_prg(ROOT / "tests" / "fixtures" / "demo_nrom.nes") == prg
    bad = tmp_path / "bad.prg"
    bad.write_bytes(bytes(1000))
    with pytest.raises(SystemExit):
        se.load_prg(bad)


def test_nested_driver_song_in_x():
    prg, L = nested_prg()
    r = se.suggest(prg, frames=60, songs=6, sweep_frames=30)
    assert r["play"] == f"{L['snd_play']:04X}"                  # not update, not ch1/ch2
    best = r["init_candidates"][0]
    assert best["init"] == f"{L['snd_init']:04X}"               # not the RAM wipe
    assert best["song_reg"] == "X" and best["song_values_seen"] == [2]
    assert best["sweep"]["distinct_songs"][:4] == [0, 1, 2, 3]
    assert r["carts_json_entry"]["tracks"] == [2]


def test_apu_written_directly_in_nmi_reports_no_play():
    prog = [
        ("reset",), ("LDA", "imm", 0x80), ("STA", "abs", 0x2000), ("f",), ("JMP", "abs", "f"),
        ("nmi",), ("LDA", "imm", 0x0F), ("STA", "abs", 0x4015), ("STA", "abs", 0x4002), ("RTI", "imp"),
    ]
    prg, _ = assemble(prog, ("nmi", "reset", "reset"))
    r = se.suggest(prg, frames=20, songs=2)
    assert r["play"] is None and "carts_json_entry" not in r
    assert r["play_evidence"]["direct_in_handler"] > 0
    assert any("directly in the" in w for w in r["warnings"])


def test_cli_json(tmp_path, capsys):
    out = tmp_path / "s.json"
    rc = se.main([str(ROOT / "tests" / "fixtures" / "demo_nrom.prg"), "--frames", "30", "--songs", "3",
                  "--write-json", str(out)])
    assert rc == 0
    assert json.loads(out.read_text())["carts_json_entry"]["play"] == "C034"
    assert "suggested carts.json entry" in capsys.readouterr().out
