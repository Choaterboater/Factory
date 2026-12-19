"""`nesjb_render jukebox-sim` (SPEC Part C, criteria 36-39)."""
import json
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import jbsim

ROOT = jbsim.ROOT
sys.path.insert(0, str(ROOT / "tools"))
import gen_cartdb

pytestmark = pytest.mark.skipif(jbsim.EXE is None, reason="host build missing: run build.ps1")


def carts_db(max_seconds=1):
    """carts.json as sim DB entries, each with the given max_seconds (ROM 0-3 = nrom, mmc1, uxrom, mmc3)."""
    entries = gen_cartdb.validate(json.loads((ROOT / "carts.json").read_text(encoding="utf-8")))
    return [dict(e, max_seconds=max_seconds) for e in entries]


def db_text(entries):
    return "# carts.json, max_seconds 1\n\n" + "".join(jbsim.db_line(e) + "\n" for e in entries)


def test_c36_known_cart_session():
    lines = jbsim.run(carts_db(), [("IN", 0, None, "FF", 0), ("RENDER", 10), ("NEXT",), ("PLAY",), ("RENDER", 5),
                                   ("PREV",), ("OUT",)])
    assert len(lines) == 7
    assert [ln["state"] for ln in lines] == ["PLAYING", "PLAYING", "PLAYING", "PAUSED", "PAUSED", "PLAYING", "INSERT"]
    assert [ln["ev"] for ln in lines] == ["IN", "RENDER", "NEXT", "PLAY", "RENDER", "PREV", "OUT"]
    assert lines[0]["track"] == 0 and lines[2]["track"] == 1 and lines[5]["track"] == 0
    assert lines[1]["rendered"] == 2560 and lines[1]["track_samples"] == 2560
    assert lines[4]["rendered"] == 0
    assert "STOP" in lines[6]["actions"]
    assert lines[0]["dump"]["n"] == 16384 and lines[0]["dump"]["crc32"] == "82775A7A"
    assert lines[0]["dump"]["pulled"] is False
    assert lines[0]["actions"] == ["DUMP", "OPEN ok", "START 0 ok"]
    assert all(ln["violations"] == 0 for ln in lines)
    assert [ln["step"] for ln in lines] == list(range(7))
    assert list(lines[0]) == ["step", "ev", "auto", "state", "track", "song", "tracks", "track_samples", "silence",
                              "bound", "audio", "rendered", "actions", "violations", "dump"]
    assert "dump" not in lines[1]


def test_c37_pull_before_first_read_and_junk():
    lines = jbsim.run(carts_db(), [("IN", 1, 0, "FF", 0)])
    assert len(lines) == 2
    assert lines[0]["dump"]["pulled"] is True and lines[0]["state"] == "UNKNOWN"
    assert lines[0]["actions"] == ["DUMP", "BEEP UNKNOWN"]
    assert lines[1] == dict(lines[1], ev="OUT", auto=True, state="INSERT", step=1)
    lines = jbsim.run(carts_db(), [("IN", "junk", None, "FF", 7), ("OUT",)])
    assert [ln["state"] for ln in lines] == ["UNKNOWN", "INSERT"]
    assert lines[0]["dump"]["pulled"] is False and lines[0]["dump"]["n"] > 0


GOOD = "82775A7A 16384 0 C017 C034 A 1 0,1,255 -"


@pytest.mark.parametrize("db,stdin", [
    ("82775A7A 16384 0 C017 C034 A 1 0,1\n", "OUT\n"),             # too few fields
    ("82775A7G 16384 0 C017 C034 A 1 0,1 -\n", "OUT\n"),           # bad hex CRC
    ("82775A7A 16384 0 C017 C034 A 1 0,256 -\n", "OUT\n"),         # TRACKS item 256
    (GOOD + "\n", "JUMP\n"),                                       # unknown event
    (GOOD + "\n", "RENDER 0\n"),                                   # CHUNKS out of range
])
def test_c38_bad_input_exits_2(db, stdin):
    proc = jbsim.run_raw(db, stdin)
    assert proc.returncode == 2
    assert proc.stderr.strip()
    if stdin == "OUT\n":
        assert proc.stdout == ""   # a malformed DBFILE prints nothing


def test_c38_db_accepts_entries_the_player_rejects():
    # INIT below $8000 and song 255 must parse; the box then reports ERROR, not a parse failure.
    lines = jbsim.run([], [("OUT",)])
    assert lines[0]["state"] == "INSERT"
    proc = jbsim.run_raw("82775A7A 16384 0 7000 C034 A 65535 255 -\n", "IN 0 - FF 0\n")
    assert proc.returncode == 0
    assert json.loads(proc.stdout.splitlines()[0])["actions"] == ["DUMP", "OPEN err -3", "BEEP ERROR"]


def test_c39_reads_are_deterministic():
    a = jbsim.run(carts_db(), [("IN", 0, None, "FF", 0)])
    b = jbsim.run(carts_db(), [("IN", 0, None, "FF", 0)])
    assert a[0]["dump"]["reads"] == b[0]["dump"]["reads"] > 0
    assert a == b


@pytest.mark.parametrize("roms,rom", [(jbsim.ROMS, 4), (jbsim.ROMS, 7), (jbsim.ROMS, 9), (jbsim.ROMS[:1], 1)])
def test_c38_rom_index_past_the_rom_list_exits_2(roms, rom):
    # E7: ROM is a 0-based index into the ROM args; any other value is a bad line -> exit 2, message on stderr.
    # (Sentinel, 2026-12-19: single-digit indexes past the list were accepted and the sim crashed.)
    proc = jbsim.run_raw(GOOD + "\n", f"IN {rom} - FF 0\n", roms)
    assert proc.returncode == 2, f"exit {proc.returncode}, stderr {proc.stderr!r}"
    assert proc.stderr.strip() and proc.stdout == ""
