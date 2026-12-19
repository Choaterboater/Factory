"""Model-based tests for the jukebox player and dumper (SPEC Part C, criteria 40-46).

Hypothesis draws a cart database (built from the four demo fixtures) and a list of up to 40 events: cart in
(a demo ROM or junk, optionally pulled after K bus reads, with one of three open-bus behaviours), cart out,
PREV/PLAY/NEXT and RENDER. `nesjb_render jukebox-sim` runs the list once against the real dumper, the real
player and core/src/jukebox.c; every invariant is then checked on every output line, and `tests/jbmodel.py`
must predict state, track and track_samples on every line. Hypothesis shrinks any failure to a short list.

Default profile: 100 examples. The deep run: python -m pytest -q tests --hypothesis-profile deep
"""
import json
import pathlib
import sys
import zlib

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import jbmodel
import jbsim

ROOT = jbsim.ROOT
sys.path.insert(0, str(ROOT / "tools"))
import gen_cartdb

pytestmark = pytest.mark.skipif(jbsim.EXE is None, reason="host build missing: run build.ps1")

TRACK_CHOICES = [0, 1, 2, 255]   # songs 0-2 start on all four demos; 255 is rejected by the player
OPEN_BUS = ("FF", "RAND", "LAST")


def _fixture(path):
    data = path.read_bytes()
    prg = data[16:16 + data[4] * 0x4000]
    return {"crc32": zlib.crc32(prg) & 0xFFFFFFFF, "prg_size": len(prg)}


FIXTURES = [_fixture(p) for p in jbsim.ROMS]
_CARTS = {e["crc32"]: e for e in gen_cartdb.validate(json.loads((ROOT / "carts.json").read_text(encoding="utf-8")))}
BASE = [_CARTS[f["crc32"]] for f in FIXTURES]   # carts.json entry of ROM 0-3: init/play/reg/writes come from here


def make_db(cfgs):
    """cfgs: one dict per fixture (present, tracks, max_seconds, size_ok, open_ok) -> DB entries for the sim."""
    out = []
    for base, cfg in zip(BASE, cfgs):
        if not cfg["present"]:
            continue
        out.append({
            "crc32": base["crc32"], "prg_size": base["prg_size"] * (1 if cfg["size_ok"] else 2),
            "mapper": base["mapper"], "init": base["init"] if cfg["open_ok"] else 0x7000, "play": base["play"],
            "song_reg": base["song_reg"], "max_seconds": cfg["max_seconds"], "tracks": list(cfg["tracks"]),
            "bank_writes": base["bank_writes"],
        })
    return out


# ---------- strategies (E9) ----------
# The value sets are E9's. The weights lean towards a cart that loads and plays: True 3:1, a demo ROM 4:1 over
# junk, no pull 3:1, IN and RENDER twice as often as each button. With uniform choices (and `st.one_of`, which
# does not weight repeated branches) almost no example reached PLAYING, so the playback invariants went
# untested. Each selector shrinks to its first, "plays fine" choice, so shrunk failures stay readable.
likely = st.integers(0, 3).map(lambda k: k != 3)
fixture_cfg = st.fixed_dictionaries({
    "present": likely,
    "tracks": st.lists(st.sampled_from(TRACK_CHOICES), min_size=1, max_size=4),
    "max_seconds": st.sampled_from([1, 2]),
    "size_ok": likely,
    "open_ok": likely,
})
db_cfgs = st.lists(fixture_cfg, min_size=4, max_size=4)
rom_st = st.integers(0, 4).map(lambda i: "junk" if i == 4 else i)
pull_st = st.integers(0, 3).flatmap(lambda k: st.integers(0, 70000) if k == 3 else st.none())
ev_in = st.tuples(st.just("IN"), rom_st, pull_st, st.sampled_from(OPEN_BUS), st.integers(0, 2 ** 31))
_KINDS = ("IN", "RENDER", "NEXT", "PLAY", "PREV", "OUT", "IN", "RENDER")
event = st.sampled_from(_KINDS).flatmap(
    lambda k: ev_in if k == "IN" else st.tuples(st.just("RENDER"), st.integers(1, 200)) if k == "RENDER"
    else st.just((k,)))
events_st = st.lists(event, max_size=40)
# Sessions: an unpulled demo cart goes in first, then anything. Most of these play, so buttons, auto-advance
# and the skip rule get most of this property's budget instead of waiting for a lucky insert.
session_st = st.tuples(st.tuples(st.just("IN"), st.integers(0, 3), st.none(), st.just("FF"), st.just(0)),
                       st.lists(event, max_size=39)).map(lambda t: [t[0], *t[1]])


# ---------- pinned examples (criterion 46) ----------
def cfg(present=True, tracks=(0, 1, 2), max_seconds=1, size_ok=True, open_ok=True):
    return {"present": present, "tracks": list(tracks), "max_seconds": max_seconds, "size_ok": size_ok,
            "open_ok": open_ok}


ALL_OK = [cfg(), cfg(), cfg(), cfg()]


def IN(rom, pull=None, ob="FF", seed=0):
    return ("IN", rom, pull, ob, seed)


PINNED = {
    "a_next_unpauses": (ALL_OK, [IN(0), ("NEXT",), ("PLAY",), ("NEXT",)]),
    "b_prev_from_0": (ALL_OK, [IN(0), ("PREV",)]),
    "c_time_limit_wraps_last_track": (ALL_OK, [IN(1), ("PREV",), ("RENDER", 200)]),
    "d_skip_255": ([cfg(tracks=[255, 0]), cfg(), cfg(), cfg()], [IN(0), ("RENDER", 200), ("NEXT",), ("PREV",)]),
    "e_all_255_error": ([cfg(tracks=[255, 255]), cfg(), cfg(), cfg()], [IN(0), ("PLAY",), ("NEXT",), ("OUT",)]),
    "f_open_fails_error": ([cfg(), cfg(open_ok=False), cfg(), cfg()], [IN(1), ("NEXT",), ("OUT",)]),
    "g_size_mismatch_unknown": ([cfg(), cfg(), cfg(size_ok=False), cfg()], [IN(2), ("PLAY",), ("OUT",)]),
    "h_pull_1000_ff": (ALL_OK, [IN(3, 1000, "FF", 1), IN(3)]),
    "h_pull_1000_rand": (ALL_OK, [IN(3, 1000, "RAND", 1), IN(3)]),
    "h_pull_1000_last": (ALL_OK, [IN(3, 1000, "LAST", 1), IN(3)]),
    "i_junk": (ALL_OK, [IN("junk", None, "RAND", 7), ("NEXT",), ("OUT",)]),
    "j_in_out_in": (ALL_OK, [IN(0), ("RENDER", 5), ("OUT",), IN(0)]),
}


# ---------- invariants (criteria 40-45) ----------
class InvariantError(AssertionError):
    pass


def _entry_for(db, dump):
    if dump is None or dump["n"] <= 0:
        return None
    crc = int(dump["crc32"], 16)
    return next((e for e in db if e["crc32"] == crc and e["prg_size"] == dump["n"]), None)


def check_run(db, events, lines):
    """Check every invariant on every output line. Raises InvariantError naming the line."""
    def fail(i, msg):
        evs = "\n".join(f"  {jbsim.event_line(e)}" for e in events)
        shown = json.dumps(lines[i]) if i < len(lines) else "(missing)"
        raise InvariantError(f"{msg}\n  line {i}: {shown}\nevents:\n{evs}\nDB: {json.dumps(db)}")

    expected = len(events) + sum(1 for ln in lines if ln["ev"] == "IN" and ln["dump"] and ln["dump"]["pulled"])
    if len(lines) != expected:
        fail(min(len(lines), expected) - 1 if lines else 0, f"{len(lines)} output lines, want {expected}")

    pred = jbmodel.predict(db, events, lines)
    cart = None             # DB entry of the cart in the slot
    last_start_ok = None    # result of the most recent START action
    prev = {"state": "INSERT"}
    ev_iter = iter(events)
    ev = None
    for i, ln in enumerate(lines):
        if ln["step"] != i:
            fail(i, "step counter out of order")
        if not ln["auto"]:
            ev = next(ev_iter)
            if ln["ev"] != ev[0]:
                fail(i, f"line is for {ln['ev']}, event is {ev[0]}")
        state = ln["state"]
        for a in ln["actions"]:
            if a.startswith("START "):
                last_start_ok = a.endswith(" ok")

        # 44: dump results, beeps
        if ln["ev"] == "IN":
            if prev["state"] != "INSERT":
                if ln["actions"] or state != prev["state"] or ln["dump"] is not None:
                    fail(i, "IN outside INSERT must do nothing")
            else:
                if ln["actions"].count("DUMP") != 1 or ln["dump"] is None:
                    fail(i, "a handled IN must dump exactly once")
                d = ln["dump"]
                if d["n"] > 0x80000:
                    fail(i, "dump longer than the 512 KiB buffer")
                rom, pull = ev[1], ev[2]
                if rom != "junk" and pull is None:
                    f = FIXTURES[rom]
                    if d["n"] != f["prg_size"] or int(d["crc32"], 16) != f["crc32"] or d["pulled"]:
                        fail(i, f"unpulled dump of ROM {rom} differs from the fixture ({f['prg_size']}, "
                                f"{f['crc32']:08X})")
                if rom != "junk" and d["pulled"] and int(d["crc32"], 16) != FIXTURES[rom]["crc32"] \
                        and state != "UNKNOWN":
                    fail(i, "a pulled dump with a wrong CRC must give UNKNOWN")
                cart = _entry_for(db, d)
                if state == "UNKNOWN" and ln["actions"].count("BEEP UNKNOWN") != 1:
                    fail(i, "UNKNOWN needs exactly one BEEP UNKNOWN")
                if d["pulled"]:
                    nxt = lines[i + 1] if i + 1 < len(lines) else None
                    if not nxt or not nxt["auto"] or nxt["ev"] != "OUT":
                        fail(i, "a pulled dump must be followed by an auto OUT line")
        if state == "ERROR" and prev["state"] != "ERROR" and ln["actions"].count("BEEP ERROR") != 1:
            fail(i, "entering ERROR needs exactly one BEEP ERROR")
        if state == "UNKNOWN" and prev["state"] != "UNKNOWN" and ln["ev"] != "IN":
            fail(i, "UNKNOWN reached by something other than IN")
        if ln["auto"] and not (ln["ev"] == "OUT" and i > 0 and lines[i - 1]["ev"] == "IN"
                               and lines[i - 1]["dump"] and lines[i - 1]["dump"]["pulled"]):
            fail(i, "auto line that does not follow a pulled dump")

        # 40: track in range
        if state in ("PLAYING", "PAUSED"):
            if cart is None or not 0 <= ln["track"] < ln["tracks"] or ln["tracks"] != len(cart["tracks"]):
                fail(i, "track out of range")
            if ln["song"] != cart["tracks"][ln["track"]]:
                fail(i, f"song {ln['song']} is not tracks[{ln['track']}] = {cart['tracks'][ln['track']]}")
        elif ln["track"] != -1 or ln["song"] != -1:
            fail(i, "track/song must be -1 with nothing playing")

        # 41: ownership
        if ln["bound"] != (state in ("PLAYING", "PAUSED")):
            fail(i, "player bound to the dump buffer iff PLAYING or PAUSED")
        if ln["audio"] != (state == "PLAYING"):
            fail(i, "audio running iff PLAYING")
        if ln["violations"] != 0:
            fail(i, "the sim counted an ownership violation (dump while bound, start/render while unbound, canary)")

        # 42: no stuck audio
        if state == "PLAYING":
            if last_start_ok is not True:
                fail(i, "PLAYING but the most recent START failed")
            if ln["track_samples"] > cart["max_seconds"] * jbmodel.RATE:
                fail(i, "track_samples past max_seconds without an advance")
            if ln["silence"] > 3.0 and ln["track_samples"] > 5 * jbmodel.RATE:
                fail(i, "more than 3 s of silence after 5 s without an advance")
        if ln["ev"] == "RENDER":
            if prev["state"] == "PLAYING" and state == "PLAYING" and ln["rendered"] != jbmodel.CHUNK * ev[1]:
                fail(i, f"rendered {ln['rendered']}, want {jbmodel.CHUNK * ev[1]}")
            if prev["state"] != "PLAYING" and ln["rendered"] != 0:
                fail(i, "rendered audio while not playing")

        # 43: back to insert cart
        if ln["ev"] == "OUT":
            if state != "INSERT":
                fail(i, "OUT must end in INSERT")
            if ("STOP" in ln["actions"]) != (prev["state"] in ("PLAYING", "PAUSED")):
                fail(i, "OUT stops the player iff it was PLAYING or PAUSED")
            cart = None

        # 45: model agreement
        want = pred[i]
        got = {k: ln[k] for k in want}
        if got != want:
            fail(i, f"model predicts {want}, sim says {got}")
        prev = ln
    if not lines or lines[-1]["state"] != "INSERT":
        fail(len(lines) - 1, "the run (ending in OUT) does not end in INSERT")


def run_and_check(cfgs, events):
    db = make_db(cfgs)
    full = list(events) + [("OUT",)]   # 43: every sequence plus a final OUT ends in INSERT
    lines = jbsim.run(db, full)
    check_run(db, full, lines)
    return lines


def _pinned(name):
    cfgs, events = PINNED[name]
    return example(cfgs=cfgs, events=events)


def _with_pinned(f):
    for name in reversed(list(PINNED)):
        f = _pinned(name)(f)
    return f


@given(cfgs=db_cfgs, events=events_st)
@_with_pinned
def test_c40_c45_jukebox_invariants_hold_for_any_event_sequence(cfgs, events):
    run_and_check(cfgs, events)


@given(cfgs=db_cfgs, events=session_st)
def test_c40_c45_jukebox_invariants_hold_for_any_session_with_a_cart_in(cfgs, events):
    run_and_check(cfgs, events)


# ---------- the pinned examples also check their specific outcome ----------
def states(lines):
    return [ln["state"] for ln in lines]


def test_c46a_next_from_paused_unpauses():
    lines = run_and_check(*PINNED["a_next_unpauses"])
    assert states(lines)[:4] == ["PLAYING", "PLAYING", "PAUSED", "PLAYING"]
    assert [ln["track"] for ln in lines[:4]] == [0, 1, 1, 2]


def test_c46b_prev_from_track_0_wraps():
    lines = run_and_check(*PINNED["b_prev_from_0"])
    assert lines[1]["track"] == 2 and lines[1]["actions"] == ["START 2 ok"]


def test_c46c_time_limit_on_last_track_wraps_to_first():
    lines = run_and_check(*PINNED["c_time_limit_wraps_last_track"])
    assert lines[1]["track"] == 2 and lines[2]["track"] == 0 and lines[2]["actions"] == ["START 0 ok"]
    assert lines[2]["track_samples"] == 200 * 256 - 173 * 256


def test_c46d_failing_track_is_skipped():
    lines = run_and_check(*PINNED["d_skip_255"])
    assert lines[0]["actions"] == ["DUMP", "OPEN ok", "START 255 err -4", "START 0 ok"] and lines[0]["track"] == 1
    assert lines[1]["actions"] == ["START 255 err -4", "START 0 ok"]   # auto-advance wraps past 255
    assert lines[3]["actions"] == ["START 255 err -4", "START 0 ok"]   # PREV skips backwards


def test_c46e_all_tracks_failing_is_an_error_not_silence():
    lines = run_and_check(*PINNED["e_all_255_error"])
    assert lines[0]["state"] == "ERROR" and lines[0]["actions"][-2:] == ["STOP", "BEEP ERROR"]
    assert states(lines) == ["ERROR", "ERROR", "ERROR", "INSERT", "INSERT"]


def test_c46f_open_failure_is_an_error():
    lines = run_and_check(*PINNED["f_open_fails_error"])
    assert lines[0]["actions"] == ["DUMP", "OPEN err -3", "BEEP ERROR"] and lines[0]["state"] == "ERROR"


def test_c46g_size_mismatch_is_unknown():
    lines = run_and_check(*PINNED["g_size_mismatch_unknown"])
    assert lines[0]["state"] == "UNKNOWN" and lines[0]["actions"] == ["DUMP", "BEEP UNKNOWN"]


@pytest.mark.parametrize("ob", ["ff", "rand", "last"])
def test_c46h_pull_mid_dump_beeps_then_waits_for_a_cart(ob):
    lines = run_and_check(*PINNED[f"h_pull_1000_{ob}"])
    assert lines[0]["dump"]["pulled"] is True and lines[0]["state"] == "UNKNOWN"
    assert lines[1]["auto"] is True and lines[1]["state"] == "INSERT"
    assert lines[2]["state"] == "PLAYING"   # the same cart, re-seated, plays


def test_c46i_junk_cart_is_unknown():
    lines = run_and_check(*PINNED["i_junk"])
    assert states(lines) == ["UNKNOWN", "UNKNOWN", "INSERT", "INSERT"]


def test_c46j_stop_comes_before_the_next_dump():
    lines = run_and_check(*PINNED["j_in_out_in"])
    assert lines[2]["actions"] == ["STOP"] and lines[3]["actions"][0] == "DUMP" and lines[3]["violations"] == 0


# ---------- the checker itself catches broken output (guards against a vacuous suite) ----------
@pytest.mark.parametrize("field,value", [("track", 5), ("bound", False), ("violations", 1), ("state", "PAUSED"),
                                         ("track_samples", 999999)])
def test_checker_rejects_corrupted_lines(field, value):
    cfgs, events = PINNED["a_next_unpauses"]
    db = make_db(cfgs)
    full = list(events) + [("OUT",)]
    lines = jbsim.run(db, full)
    check_run(db, full, lines)
    lines[1] = dict(lines[1], **{field: value})
    with pytest.raises(InvariantError):
        check_run(db, full, lines)
