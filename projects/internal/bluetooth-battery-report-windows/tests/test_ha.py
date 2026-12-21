"""AC10: topics and discovery payloads."""

import json

from btbattery.ha import Topics, dumps, iso_utc, sanitize_node_id, state_payload
from btbattery.model import Reading

NODE, ADDR = "desktop_o48cooh", "d0491656cd69"
T = Topics(NODE)

BATTERY_KEYS = {
    "name", "unique_id", "object_id", "state_topic", "value_template", "device_class",
    "unit_of_measurement", "state_class", "json_attributes_topic", "availability",
    "availability_mode", "device", "origin",
}


def test_ac10_battery_config_topic_exact():
    assert T.battery_config(ADDR) == (
        "homeassistant/sensor/btbattery_desktop_o48cooh_d0491656cd69/battery/config")
    assert T.connected_config(ADDR) == (
        "homeassistant/binary_sensor/btbattery_desktop_o48cooh_d0491656cd69/connected/config")


def test_ac10_battery_payload_keys():
    p = T.battery_config_payload(ADDR, "MX Master 3S")
    assert BATTERY_KEYS <= set(p)
    assert p["name"] == "Battery"
    assert p["unique_id"] == "btbattery_desktop_o48cooh_d0491656cd69_battery"
    assert p["state_topic"] == p["json_attributes_topic"] == (
        "btbattery/desktop_o48cooh/d0491656cd69/state")
    assert p["value_template"] == "{{ value_json.battery }}"
    assert (p["device_class"], p["unit_of_measurement"], p["state_class"]) == (
        "battery", "%", "measurement")
    assert p["availability"] == [
        {"topic": "btbattery/desktop_o48cooh/status"},
        {"topic": "btbattery/desktop_o48cooh/d0491656cd69/availability"},
    ]
    assert p["availability_mode"] == "all"
    assert p["device"] == {
        "identifiers": ["btbattery_d0491656cd69"],
        "connections": [["bluetooth", "d0:49:16:56:cd:69"]],
        "name": "MX Master 3S",
        "via_device": "btbattery_desktop_o48cooh",
    }
    assert p["origin"] == {"name": "btbattery"}
    json.loads(dumps(p))


def test_ac10_connected_payload():
    p = T.connected_config_payload(ADDR, "MX Master 3S")
    assert p["device_class"] == "connectivity"
    assert p["value_template"] == "{{ 'ON' if value_json.connected else 'OFF' }}"
    assert p["unique_id"] == "btbattery_desktop_o48cooh_d0491656cd69_connected"
    assert p["device"] == T.battery_config_payload(ADDR, "MX Master 3S")["device"]
    assert p["availability"] == T.battery_config_payload(ADDR, "x")["availability"]
    assert p["availability_mode"] == "all"


def test_ac10_rename_changes_neither_topic_nor_unique_id():
    a = T.battery_config_payload(ADDR, "Old Name")
    b = T.battery_config_payload(ADDR, "New Name")
    for key in ("unique_id", "object_id", "state_topic", "availability"):
        assert a[key] == b[key]
    assert a["device"]["name"] != b["device"]["name"]
    assert "New Name" not in T.battery_config(ADDR) + T.state(ADDR) + T.availability(ADDR)


def test_ac10_node_id_sanitising():
    assert sanitize_node_id("DESKTOP-O48COOH") == "desktop_o48cooh"
    assert sanitize_node_id("my pc.local") == "my_pc_local"


def test_state_payload_shape():
    r = Reading(ADDR, "MX Master 3S", 50, "pnp", False)
    assert state_payload(r, None) == {"battery": 50, "connected": False, "source": "pnp",
                                      "name": "MX Master 3S", "last_seen": None}
    assert iso_utc(0) == "1970-01-01T00:00:00Z"
    assert state_payload(r, 1798014600)["last_seen"].endswith("Z")
