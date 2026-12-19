"""End-to-end host tests: simulated cart -> dumper -> carts.json lookup -> cart-direct render -> WAV.

Needs the host build (./build.ps1 or cmake). Run: python -m pytest tests -q
"""
import hashlib
import json
import math
import pathlib
import struct
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_cartdb  # noqa: E402
import make_demo_rom  # noqa: E402

EXE = next((p for p in (ROOT / "build" / "nesjb_render.exe", ROOT / "build" / "nesjb_render") if p.exists()), None)
pytestmark = pytest.mark.skipif(EXE is None, reason="host build missing: run build.ps1")

# SHA-256 of the 5 s render of demo cart track 1 (song 0), pinned on MSVC x64 /fp:precise.
# Changing the core's output must be deliberate; other compilers may differ in float rounding.
PINNED_TRACK1_SHA256 = "8873f0eda8664847fd7373c5e3efb18dbb508c3ebc655a81c9cc1ff1984690e9"


def run(*args):
    out = subprocess.run([str(EXE), *map(str, args)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def cartdb():
    entries = gen_cartdb.validate(json.loads((ROOT / "carts.json").read_text(encoding="utf-8")))
    return {e["crc32"]: e for e in entries}


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo")
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_demo_rom.py"), str(d)], check=True, capture_output=True)
    return d


def wav_samples(path):
    data = pathlib.Path(path).read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    n = struct.unpack_from("<I", data, 40)[0] // 2
    return struct.unpack_from(f"<{n}h", data, 44)


def render_track(prg, entry, track_index, out, seconds=5):
    reg = "AXY"[entry["song_reg"]]
    return run("cart", prg, f"{entry['init']:04X}", f"{entry['play']:04X}", reg,
               entry["tracks"][track_index], seconds, out)


def test_demo_rom_matches_cartdb(demo):
    info = run("info", demo / "demo_nrom.nes")
    entry = cartdb().get(int(info["crc32"], 16))
    assert entry is not None, f"demo cart CRC {info['crc32']} missing from carts.json"
    assert entry["prg_size"] == info["prg_size"] and entry["mapper"] == info["mapper"] == 0


def test_full_pipeline_dump_lookup_render_is_deterministic(demo, tmp_path):
    # 1. read the cart through the real dumper against a simulated NROM board
    dump = run("dump-sim", demo / "demo_nrom.nes", tmp_path / "dump.prg")
    assert dump["match"] is True and dump["size"] == 16384
    # 2. identify it
    entry = cartdb()[int(dump["crc32"], 16)]
    # 3. render track 1 twice
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    stats = render_track(tmp_path / "dump.prg", entry, 0, a)
    render_track(tmp_path / "dump.prg", entry, 0, b)
    assert stats["samples"] == 5 * 44100
    assert stats["frames"] >= 295  # ~60 play calls per second
    assert stats["rms"] > 1000, f"output too quiet: {stats}"
    ha, hb = (hashlib.sha256(p.read_bytes()).hexdigest() for p in (a, b))
    assert ha == hb, "render is not deterministic"
    assert ha == PINNED_TRACK1_SHA256, f"render hash changed: {ha}"


def test_tracks_differ(demo, tmp_path):
    entry = cartdb()[int(run("info", demo / "demo_nrom.prg")["crc32"], 16)]
    hashes = set()
    for i in range(len(entry["tracks"])):
        out = tmp_path / f"t{i}.wav"
        render_track(demo / "demo_nrom.prg", entry, i, out, seconds=2)
        hashes.add(hashlib.sha256(out.read_bytes()).hexdigest())
    assert len(hashes) == len(entry["tracks"])


def test_first_note_pitch(demo, tmp_path):
    """Track 1 starts on C4 (period 427): pulse ~261.4 Hz plus the triangle an octave lower."""
    entry = cartdb()[int(run("info", demo / "demo_nrom.prg")["crc32"], 16)]
    out = tmp_path / "p.wav"
    render_track(demo / "demo_nrom.prg", entry, 0, out, seconds=1)
    s = wav_samples(out)[200:200 + 4410]  # 0.1 s inside the first note (8 frames = 133 ms)
    want = 1789773 / (16 * 428)
    # project onto the expected fundamental vs. a detuned one
    def power(f):
        re = sum(x * math.cos(2 * math.pi * f * i / 44100) for i, x in enumerate(s))
        im = sum(x * math.sin(2 * math.pi * f * i / 44100) for i, x in enumerate(s))
        return re * re + im * im
    assert power(want) > 20 * power(want * 1.5)


def test_gen_cartdb_rejects_bad_entries(tmp_path):
    good = json.loads((ROOT / "carts.json").read_text(encoding="utf-8"))["carts"][0]
    for patch in ({"init": "1234"}, {"play": "zz"}, {"mapper": 4}, {"song_reg": "Q"}, {"tracks": []},
                  {"prg_size": 1000}):
        with pytest.raises(gen_cartdb.CartDbError):
            gen_cartdb.validate({"carts": [{**good, **patch}]})
    with pytest.raises(gen_cartdb.CartDbError):
        gen_cartdb.validate({"carts": [good, good]})


def test_gen_cartdb_emits_c(tmp_path):
    out = tmp_path / "cartdb_gen.c"
    assert gen_cartdb.main(["x", str(ROOT / "carts.json"), str(out)]) == 0
    text = out.read_text()
    assert "0x82775A7Au" in text and "0xC017" in text and "0xC034" in text
