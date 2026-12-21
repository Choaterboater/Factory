"""Pure parsing and merging rules (SPEC F1, facts 4-6). No Windows, no network."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping

from btbattery.model import AepInfo, DevNode, Reading

log = logging.getLogger(__name__)

_ADDR_TAIL = re.compile(r"([0-9A-Fa-f]{12})(?:_C0+)?$", re.IGNORECASE)
_AEP_ADDR = re.compile(r"^([0-9A-Fa-f]{2})(?:[:-]([0-9A-Fa-f]{2})){5}$")


def address_from_instance_id(instance_id: str) -> str | None:
    """Return the 12-hex lowercase Bluetooth address of a devnode instance ID, or None.

    Rule (fact 5): take the last backslash-separated segment and match
    ``([0-9A-Fa-f]{12})(?:_C0+)?$``.
    """
    if not instance_id:
        return None
    last = instance_id.split("\\")[-1]
    m = _ADDR_TAIL.search(last)
    return m.group(1).lower() if m else None


def normalize_aep_address(value: object) -> str | None:
    """``'d0:49:16:56:cd:69'`` -> ``'d0491656cd69'``; anything that isn't 6 hex pairs -> None."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not _AEP_ADDR.match(value):
        return None
    return value.replace(":", "").replace("-", "").lower()


def format_address(address: str) -> str:
    """``'d0491656cd69'`` -> ``'D0:49:16:56:CD:69'``."""
    return ":".join(address[i : i + 2] for i in range(0, 12, 2)).upper()


def valid_battery(value: object) -> int | None:
    """A battery value counts only if it is an int (not bool) within 0..100."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 <= value <= 100 else None


def merge_readings(
    nodes: Iterable[DevNode], aeps: Mapping[str, AepInfo] | None = None
) -> list[Reading]:
    """Group devnodes by address and apply the F1 merge rule. Result is sorted by address."""
    aeps = aeps or {}
    groups: dict[str, list[tuple[DevNode, int | None, int | None]]] = {}
    dev_connected: dict[str, bool] = {}
    for node in nodes:
        addr = address_from_instance_id(node.instance_id)
        if addr is None:
            log.debug("skipping devnode without address: %s", node.instance_id)
            continue
        if node.connected:
            dev_connected[addr] = True
        pnp = valid_battery(node.pnp)
        alt = valid_battery(node.pnp_alt)
        for key, raw, ok in (("pnp", node.pnp, pnp), ("pnp_alt", node.pnp_alt, alt)):
            if raw is not None and ok is None:
                log.debug("ignoring invalid %s value %r on %s", key, raw, node.instance_id)
        if pnp is None and alt is None:
            continue
        groups.setdefault(addr, []).append((node, pnp, alt))

    readings: list[Reading] = []
    for addr in sorted(groups):
        members = sorted(groups[addr], key=lambda t: t[0].instance_id.lower())
        pnp_values = [p for _, p, _ in members if p is not None]
        if pnp_values:
            battery, source = min(pnp_values), "pnp"
        else:
            battery, source = min(a for _, _, a in members if a is not None), "pnp_alt"
        aep = aeps.get(addr)
        name = next((n.name.strip() for n, _, _ in members if n.name and n.name.strip()), "")
        if not name and aep is not None and aep.name and aep.name.strip():
            name = aep.name.strip()
        if not name:
            name = format_address(addr)
        if aep is not None and aep.connected is not None:
            connected = bool(aep.connected)
        else:  # no AEP answer (missing entry or query timed out): devnode flag, else False
            connected = dev_connected.get(addr, False)
        readings.append(Reading(addr, name, battery, source, connected))
    return readings
