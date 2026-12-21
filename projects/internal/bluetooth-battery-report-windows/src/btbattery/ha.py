"""MQTT topic names and Home Assistant discovery payloads (SPEC F2). Pure functions."""

from __future__ import annotations

import json
import re
import socket
from dataclasses import dataclass
from datetime import UTC, datetime

from btbattery.model import Reading

_NODE_BAD = re.compile(r"[^a-z0-9_]")


def sanitize_node_id(value: str) -> str:
    """Lowercase, and replace every character outside ``[a-z0-9_]`` with ``_``."""
    return _NODE_BAD.sub("_", value.lower())


def default_node_id() -> str:
    return sanitize_node_id(socket.gethostname()) or "btbattery"


def colon_address(address: str) -> str:
    """``'d0491656cd69'`` -> ``'d0:49:16:56:cd:69'``."""
    return ":".join(address[i : i + 2] for i in range(0, 12, 2)).lower()


def iso_utc(ts: int | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Topics:
    node_id: str
    base_topic: str = "btbattery"
    discovery_prefix: str = "homeassistant"

    @property
    def status(self) -> str:
        return f"{self.base_topic}/{self.node_id}/status"

    @property
    def ha_status(self) -> str:
        return f"{self.discovery_prefix}/status"

    def availability(self, addr: str) -> str:
        return f"{self.base_topic}/{self.node_id}/{addr}/availability"

    def state(self, addr: str) -> str:
        return f"{self.base_topic}/{self.node_id}/{addr}/state"

    def object_base(self, addr: str) -> str:
        return f"btbattery_{self.node_id}_{addr}"

    def battery_config(self, addr: str) -> str:
        return f"{self.discovery_prefix}/sensor/{self.object_base(addr)}/battery/config"

    def connected_config(self, addr: str) -> str:
        return f"{self.discovery_prefix}/binary_sensor/{self.object_base(addr)}/connected/config"

    # --- payloads -------------------------------------------------------------------------

    def _device(self, addr: str, name: str) -> dict:
        return {
            "identifiers": [f"btbattery_{addr}"],
            "connections": [["bluetooth", colon_address(addr)]],
            "name": name,
            "via_device": f"btbattery_{self.node_id}",
        }

    def _availability(self, addr: str) -> list[dict]:
        return [{"topic": self.status}, {"topic": self.availability(addr)}]

    def battery_config_payload(self, addr: str, name: str) -> dict:
        base = self.object_base(addr)
        return {
            "name": "Battery",
            "unique_id": f"{base}_battery",
            "object_id": f"{base}_battery",
            "state_topic": self.state(addr),
            "value_template": "{{ value_json.battery }}",
            "device_class": "battery",
            "unit_of_measurement": "%",
            "state_class": "measurement",
            "json_attributes_topic": self.state(addr),
            "availability": self._availability(addr),
            "availability_mode": "all",
            "device": self._device(addr, name),
            "origin": {"name": "btbattery"},
        }

    def connected_config_payload(self, addr: str, name: str) -> dict:
        base = self.object_base(addr)
        return {
            "name": "Connected",
            "unique_id": f"{base}_connected",
            "object_id": f"{base}_connected",
            "state_topic": self.state(addr),
            "value_template": "{{ 'ON' if value_json.connected else 'OFF' }}",
            "device_class": "connectivity",
            "json_attributes_topic": self.state(addr),
            "availability": self._availability(addr),
            "availability_mode": "all",
            "device": self._device(addr, name),
            "origin": {"name": "btbattery"},
        }


def state_payload(reading: Reading, last_seen: int | None) -> dict:
    return {
        "battery": reading.battery,
        "connected": reading.connected,
        "source": reading.source,
        "name": reading.name,
        "last_seen": iso_utc(last_seen),
    }


def dumps(obj: dict) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
