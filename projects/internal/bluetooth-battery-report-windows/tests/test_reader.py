"""AC8: unboxing helpers with fake boxed objects (runs on any OS)."""

import json

import pytest

from btbattery.reader_fake import FakeReader, FakeReaderError
from btbattery.reader_winrt import unbox_bool, unbox_int, unbox_str


class FakeIPV:  # stands in for the IPropertyValue class
    pass


class FakePV:
    def __init__(self, type_, value):
        self.type = type_
        self._v = value

    def get_uint8(self):
        return self._v

    def get_int32(self):
        return self._v

    def get_boolean(self):
        return self._v

    def get_string(self):
        return self._v


class Boxed:
    def __init__(self, type_, value):
        self.pv = FakePV(type_, value)
        self.asked = None

    def as_(self, cls):
        self.asked = cls
        return self.pv


def test_ac8_uint8_unboxes_to_int():
    b = Boxed(1, 50)
    assert unbox_int(b, FakeIPV) == 50
    assert b.asked is FakeIPV


def test_ac8_none_is_none():
    assert unbox_int(None, FakeIPV) is None
    assert unbox_bool(None, FakeIPV) is None


def test_ac8_non_integer_type_is_none():
    assert unbox_int(Boxed(12, "50"), FakeIPV) is None  # String
    assert unbox_int(Boxed(11, True), FakeIPV) is None  # Boolean
    assert unbox_int(Boxed(14, 1.0), FakeIPV) is None  # Double


def test_ac8_other_int_types_and_bool_and_string():
    assert unbox_int(Boxed(4, 77), FakeIPV) == 77
    assert unbox_bool(Boxed(11, True), FakeIPV) is True
    assert unbox_bool(Boxed(1, 1), FakeIPV) is None
    assert unbox_str(Boxed(12, "d0:49:16:56:cd:69"), FakeIPV) == "d0:49:16:56:cd:69"
    assert unbox_str("plain", FakeIPV) == "plain"


def test_ac8_as_failure_is_none():
    class Broken:
        def as_(self, cls):
            raise TypeError("not a property value")

    assert unbox_int(Broken(), FakeIPV) is None


def test_fake_reader_roundtrip(tmp_path):
    p = tmp_path / "d.json"
    p.write_text(json.dumps([{"address": "f46ad7328a72", "name": "X", "battery": 9,
                              "source": "pnp_alt", "connected": True}]))
    (r,) = FakeReader.from_file(p).read()
    assert (r.address, r.battery, r.source, r.connected) == ("f46ad7328a72", 9, "pnp_alt", True)


@pytest.mark.parametrize("entry", [
    {"address": "F46AD7328A72", "name": "X", "battery": 9, "source": "pnp", "connected": True},
    {"address": "f46ad7328a72", "name": "X", "battery": 101, "source": "pnp", "connected": True},
    {"address": "f46ad7328a72", "name": "X", "battery": 9, "source": "gatt", "connected": True},
    {"address": "f46ad7328a72", "name": "X", "battery": 9, "source": "pnp"},
])
def test_fake_reader_rejects_bad_entries(tmp_path, entry):
    p = tmp_path / "d.json"
    p.write_text(json.dumps([entry]))
    with pytest.raises(FakeReaderError):
        FakeReader.from_file(p)
