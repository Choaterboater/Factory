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
# Same, for the banked demo carts (SPEC Part B criterion 20), rendered from the dumped .prg with the
# carts.json entry's mapper and bank_writes. First green MSVC x64 run, 2026-12-18.
PINNED_BANKED_SHA256 = {
    "mmc1": "8f51fb2d63b11b15a54ae234ee518b717b1873b38d51196540b8d16761e017f7",
    "uxrom": "60f786bc1395ebdc65f1331557d6612803e1544a33885cd02372f4038c805c91",
    "mmc3": "c0273313caec0ea42074231861c19e2acdb1181991a0ef9999778fef855a5914",
}
BANKED = {"mmc1": 1, "uxrom": 2, "mmc3": 4}
FIXTURES = ROOT / "tests" / "fixtures"
C4_HZ = 1789773 / (16 * 428)   # real first note (pulse period 427)
C5_HZ = 1789773 / (16 * 214)   # the decoy bank's first note sits here (its triangle, period 106)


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
    for patch in ({"init": "1234"}, {"play": "zz"}, {"mapper": 5}, {"song_reg": "Q"}, {"tracks": []},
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


# ---------------------------------------------------------------------------------------------------
# SPEC Part B: mapper playback (MMC1, UxROM, MMC3). Test names carry the criterion number (c04 = 4).
# ---------------------------------------------------------------------------------------------------

def writes_arg(entry):
    return ",".join(f"{a:04X}={v:02X}" for a, v in entry["bank_writes"]) or "-"


def render_banked(prg, entry, track_index, out, seconds=5, writes=None):
    reg = "AXY"[entry["song_reg"]]
    return run("cart", prg, f"{entry['init']:04X}", f"{entry['play']:04X}", reg, entry["tracks"][track_index],
               seconds, out, entry["mapper"], writes_arg(entry) if writes is None else writes)


def power(s, f):
    re = sum(x * math.cos(2 * math.pi * f * i / 44100) for i, x in enumerate(s))
    im = sum(x * math.sin(2 * math.pi * f * i / 44100) for i, x in enumerate(s))
    return re * re + im * im


def first_note(path):
    return wav_samples(path)[200:200 + 4410]  # 0.1 s inside the first note, as in test_first_note_pitch


def entry_for(kind):
    info = run("info", FIXTURES / f"demo_{kind}.prg")
    return cartdb()[int(info["crc32"], 16)]


def sha(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def test_c04_nrom_demo_output_unchanged(demo):
    for ext in ("nes", "prg"):
        assert (demo / f"demo_nrom.{ext}").read_bytes() == (FIXTURES / f"demo_nrom.{ext}").read_bytes()


def test_c05_firmware_cart_table_is_mapper0_only(tmp_path):
    out = tmp_path / "cartdb_gen.c"
    assert gen_cartdb.main(["x", str(ROOT / "carts.json"), str(out)]) == 0
    norm = lambda t: t.replace("\r\n", "\n")  # noqa: E731
    want = (ROOT / "firmware" / "src" / "cartdb_gen.c").read_text(encoding="utf-8")
    assert norm(out.read_text(encoding="utf-8")) == norm(want)


def test_c06_nine_argument_cart_form_unchanged(tmp_path):
    out = tmp_path / "n.wav"
    run("cart", FIXTURES / "demo_nrom.prg", "C017", "C034", "A", 0, 5, out)
    assert sha(out) == PINNED_TRACK1_SHA256


@pytest.mark.parametrize("kind", BANKED)
def test_c18_banked_demo_files(demo, kind):
    for ext in ("nes", "prg"):
        built = demo / f"demo_{kind}.{ext}"
        assert built.read_bytes() == (FIXTURES / built.name).read_bytes(), f"{built.name} differs from fixture"
    info = run("info", demo / f"demo_{kind}.nes")
    assert info["mapper"] == BANKED[kind] and info["prg_size"] == 65536


def test_c19_cartdb_has_banked_entries():
    db = cartdb()
    by_mapper = {e["mapper"]: e for e in db.values()}
    assert set(by_mapper) == {0, 1, 2, 4}
    assert by_mapper[1]["bank_writes"] == []
    assert by_mapper[4]["bank_writes"] == [(0x8000, 0x06), (0x8001, 0x05)]
    for kind, mapper in BANKED.items():
        assert entry_for(kind)["mapper"] == mapper


def test_c19_cartdb_rejects_bad_banked_entries():
    good = next(e for e in json.loads((ROOT / "carts.json").read_text(encoding="utf-8"))["carts"] if e["mapper"] == 4)
    gen_cartdb.validate({"carts": [good]})
    for patch in ({"mapper": 3}, {"mapper": 1, "prg_size": 16384}, {"mapper": 4, "prg_size": 49152},
                  {"mapper": 2, "prg_size": 0x100000},
                  {"bank_writes": [["7FFF", "01"]]}, {"bank_writes": [["8000", "100"]]},
                  {"bank_writes": [["80zz", "01"]]}, {"bank_writes": [["8000", "g1"]]},
                  {"bank_writes": [["8000", "01"]] * 9}, {"bank_writes": "8000=06"},
                  {"bank_writes": {"8000": "06"}}, {"bank_writes": [["8000"]]}, {"bank_writes": [[0x8000, 6]]}):
        with pytest.raises(gen_cartdb.CartDbError):
            gen_cartdb.validate({"carts": [{**good, **patch}]})
    for size in (0x8000, 0x20000, 0x80000):
        gen_cartdb.validate({"carts": [{**good, "prg_size": size}]})
    gen_cartdb.validate({"carts": [{k: v for k, v in good.items() if k != "bank_writes"}]})


@pytest.mark.parametrize("kind", BANKED)
def test_c20_banked_round_trip(kind, tmp_path):
    dump = run("dump-sim", FIXTURES / f"demo_{kind}.nes", tmp_path / "dump.prg")
    assert dump["match"] is True and dump["size"] == 65536
    entry = cartdb()[int(dump["crc32"], 16)]
    assert entry["mapper"] == BANKED[kind]
    a, b = tmp_path / "a.wav", tmp_path / "b.wav"
    stats = render_banked(tmp_path / "dump.prg", entry, 0, a)
    render_banked(tmp_path / "dump.prg", entry, 0, b)
    assert stats["rms"] > 1000 and stats["frames"] >= 295, stats
    assert sha(a) == sha(b), "render is not deterministic"
    assert sha(a) == PINNED_BANKED_SHA256[kind], f"{kind} render hash changed: {sha(a)}"


@pytest.mark.parametrize("kind", BANKED)
def test_c21_banked_first_note_pitch(kind, tmp_path):
    out = tmp_path / "p.wav"
    render_banked(FIXTURES / f"demo_{kind}.prg", entry_for(kind), 0, out, seconds=1)
    s = first_note(out)
    assert power(s, C4_HZ) > 20 * power(s, C5_HZ)


@pytest.mark.parametrize("kind", ["uxrom", "mmc3"])
def test_c22_banking_matters(kind, tmp_path):
    entry = entry_for(kind)
    out = tmp_path / "nobank.wav"
    render_banked(FIXTURES / f"demo_{kind}.prg", entry, 0, out, writes="-")
    assert sha(out) != PINNED_BANKED_SHA256[kind]
    s = first_note(out)
    assert power(s, C5_HZ) > power(s, C4_HZ), "without bank writes the decoy bank should play"


def test_c22_pinned_hashes_distinct():
    assert len({PINNED_TRACK1_SHA256, *PINNED_BANKED_SHA256.values()}) == 4


@pytest.mark.parametrize("kind", BANKED)
def test_c23_banked_tracks_differ(kind, tmp_path):
    entry = entry_for(kind)
    hashes = set()
    for i in range(len(entry["tracks"])):
        out = tmp_path / f"t{i}.wav"
        render_banked(FIXTURES / f"demo_{kind}.prg", entry, i, out, seconds=2)
        hashes.add(sha(out))
    assert len(hashes) == 3


@pytest.mark.parametrize("extra", [["9"], ["4", "8000=zz"], ["x"], ["-1"], ["4", "7000=01"], ["4", "8000"],
                                   ["4", "8000=06,"], ["4", "8000=100"], ["4", ",".join(["8000=01"] * 9)]])
def test_c24_cli_rejects_bad_mapper_or_writes(extra, tmp_path):
    out = tmp_path / "x.wav"
    res = subprocess.run([str(EXE), "cart", str(FIXTURES / "demo_mmc3.prg"), "E021", "E03E", "A", "0", "1", str(out),
                          *extra], capture_output=True, text=True)
    assert res.returncode == 2, res
    assert res.stderr.strip() and not res.stdout.strip()
    assert not out.exists()


def test_c24_cli_mapper_defaults_from_ines_header(tmp_path):
    """No MAPPER argument: a banked .nes uses its header's mapper (MMC1 needs no bank writes)."""
    entry = entry_for("mmc1")
    out = tmp_path / "h.wav"
    run("cart", FIXTURES / "demo_mmc1.nes", f"{entry['init']:04X}", f"{entry['play']:04X}", "A", 0, 5, out)
    assert sha(out) == PINNED_BANKED_SHA256["mmc1"]
