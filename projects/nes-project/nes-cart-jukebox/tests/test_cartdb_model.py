"""tools/gen_cartdb.py hardening (SPEC Part C, criteria 48-49)."""
import copy
import json
import pathlib
import sys

import pytest
from hypothesis import given
from hypothesis import strategies as st

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gen_cartdb
from gen_cartdb import CartDbError, validate

CARTS = json.loads((ROOT / "carts.json").read_text(encoding="utf-8"))
GOOD = CARTS["carts"][0]


def with_field(key, value, entry=GOOD):
    e = copy.deepcopy(entry)
    if value is _MISSING:
        e.pop(key, None)
    else:
        e[key] = value
    return {"carts": [e]}


_MISSING = object()


@pytest.mark.parametrize("db", [
    with_field("tracks", [0, 255]),
    with_field("max_seconds", 9),
    with_field("max_seconds", 3601),
    with_field("max_seconds", "120"),
    with_field("max_seconds", True),
    with_field("max_seconds", None),
    with_field("mapper", True),
    with_field("mapper", 1.0),
    with_field("tracks", [0, True]),
    {"carts": [[GOOD]]},          # an entry that is a list
    [GOOD],                       # a top-level list
    {"carts": {"x": GOOD}},       # 'carts' not a list
    with_field("prg_size", 16384.0),
    with_field("song_reg", ["A"]),
    with_field("tracks", 3),
])
def test_c48_validate_rejects(db):
    with pytest.raises(CartDbError):
        validate(db)


def test_c48_validate_accepts_bounds_and_default():
    assert validate(with_field("max_seconds", 10))[0]["max_seconds"] == 10
    assert validate(with_field("max_seconds", 3600))[0]["max_seconds"] == 3600
    assert validate(with_field("max_seconds", _MISSING))[0]["max_seconds"] == 150
    assert validate(with_field("tracks", [0, 254]))[0]["tracks"] == [0, 254]


def test_c48_current_carts_json_unchanged(tmp_path):
    # criterion 29: same generated C as the committed firmware table
    out = tmp_path / "cartdb.c"
    assert gen_cartdb.main(["x", str(ROOT / "carts.json"), str(out)]) == 0
    want = (ROOT / "firmware" / "src" / "cartdb_gen.c").read_text(encoding="utf-8")
    assert out.read_text(encoding="utf-8").replace("\r\n", "\n") == want.replace("\r\n", "\n")


json_values = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=8),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(max_size=8), inner, max_size=4),
    max_leaves=12)
FIELDS = sorted({k for e in CARTS["carts"] for k in e} | {"bank_writes"})


def check_accepted(entries):
    for e in entries:
        assert all(type(t) is int and 0 <= t <= 254 for t in e["tracks"])
        assert type(e["max_seconds"]) is int and 10 <= e["max_seconds"] <= 3600
        assert type(e["mapper"]) is int and e["mapper"] in {0, 1, 2, 4}
        assert type(e["prg_size"]) is int


@given(db=json_values)
def test_c49_any_json_db_returns_or_raises_cartdberror(db):
    try:
        check_accepted(validate(db))
    except CartDbError:
        pass


@given(base=st.sampled_from(CARTS["carts"]), key=st.sampled_from(FIELDS), value=json_values)
def test_c49_one_field_replaced_returns_or_raises_cartdberror(base, key, value):
    try:
        check_accepted(validate(with_field(key, value, base)))
    except CartDbError:
        pass
