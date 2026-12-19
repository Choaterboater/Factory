"""Run `nesjb_render jukebox-sim` from Python (SPEC Part C, E7/E8).

One process per example: the whole event list goes in on stdin, one JSON line per event comes back.
"""
import json
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
EXE = next((p for p in (ROOT / "build" / "nesjb_render.exe", ROOT / "build" / "nesjb_render") if p.exists()), None)
# ROM 0-3 in every test, in this order.
ROM_KINDS = ("nrom", "mmc1", "uxrom", "mmc3")
ROMS = tuple(FIXTURES / f"demo_{k}.nes" for k in ROM_KINDS)
RATE = 44100
CHUNK = 256


def db_line(e):
    """One DBFILE line from a dict with crc32 (int), prg_size, mapper, init, play (ints), song_reg (0-2 or
    'A'/'X'/'Y'), max_seconds, tracks (list) and bank_writes ([(addr, value), ...])."""
    reg = e["song_reg"] if isinstance(e["song_reg"], str) else "AXY"[e["song_reg"]]
    writes = ",".join(f"{a:04X}={v:02X}" for a, v in e.get("bank_writes", [])) or "-"
    tracks = ",".join(str(t) for t in e["tracks"])
    return (f"{e['crc32']:08X} {e['prg_size']} {e['mapper']} {e['init']:04X} {e['play']:04X} {reg} "
            f"{e['max_seconds']} {tracks} {writes}")


def event_line(ev):
    """An event tuple -> a stdin line. ('IN', rom, pull, openbus, seed) | ('OUT',) | ('PREV',) | ('PLAY',) |
    ('NEXT',) | ('RENDER', chunks). rom is 0-3 or 'junk'; pull is None (never) or a read count."""
    if ev[0] == "IN":
        _, rom, pull, ob, seed = ev
        return f"IN {rom} {'-' if pull is None else pull} {ob} {seed}"
    if ev[0] == "RENDER":
        return f"RENDER {ev[1]}"
    return ev[0]


class SimError(RuntimeError):
    pass


def run_raw(db_text, stdin_text, roms=ROMS):
    """Run the sim with DBFILE text and stdin text; returns the CompletedProcess (no exit-code check)."""
    if EXE is None:
        raise SimError("host build missing: run build.ps1")
    with tempfile.TemporaryDirectory() as d:
        dbfile = pathlib.Path(d) / "db.txt"
        dbfile.write_text(db_text, encoding="ascii")
        return subprocess.run([str(EXE), "jukebox-sim", str(dbfile), *map(str, roms)], input=stdin_text,
                              capture_output=True, text=True, timeout=600, check=False)


def run(entries, events, roms=ROMS):
    """Run the sim on DB entries and event tuples; returns the parsed output lines."""
    db_text = "".join(db_line(e) + "\n" for e in entries)
    stdin_text = "".join(event_line(ev) + "\n" for ev in events)
    proc = run_raw(db_text, stdin_text, roms)
    if proc.returncode != 0:
        raise SimError(f"jukebox-sim exit {proc.returncode}: {proc.stderr.strip()}\nDB:\n{db_text}events:\n{stdin_text}")
    return [json.loads(line) for line in proc.stdout.splitlines()]
