"""The only module that touches WinRT: reads Bluetooth devnodes and paired endpoints.

Facts this relies on are in SPEC.md ("Facts verified on this PC").
"""

from __future__ import annotations

import asyncio
import logging

from btbattery.model import AepInfo, DevNode, Reading
from btbattery.parse import merge_readings, normalize_aep_address

log = logging.getLogger(__name__)

BAT_KEY = "{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2"
ALT_KEY = "{83da6326-97a6-4088-9453-a1923f573b29} 103"
# Devnode "is connected" flag (Boolean). Fallback for when the AEP query is slow (see README).
DEV_CONNECTED_KEY = "{83da6326-97a6-4088-9453-a1923f573b29} 15"
AEP_TIMEOUT_S = 5.0
AEP_ADDR_KEY = "System.Devices.Aep.DeviceAddress"
AEP_CONNECTED_KEY = "System.Devices.Aep.IsConnected"

DEVNODE_AQS = (
    'System.Devices.DeviceInstanceId:~<"BTHLE\\" OR System.Devices.DeviceInstanceId:~<"BTHENUM\\"'
)
AEP_AQS = "System.Devices.Aep.IsPaired:=System.StructuredQueryType.Boolean#True"

# Windows.Foundation.PropertyType values -> IPropertyValue getter names.
INT_GETTERS = {
    1: "get_uint8",
    2: "get_int16",
    3: "get_uint16",
    4: "get_int32",
    5: "get_uint32",
    6: "get_int64",
    7: "get_uint64",
}
BOOL_TYPE = 11
STRING_TYPE = 12


def _ipv_class():
    from winrt.windows.foundation import IPropertyValue

    return IPropertyValue


def _as_ipv(obj, ipv_cls):
    if obj is None:
        return None
    if ipv_cls is None:
        ipv_cls = _ipv_class()
    try:
        return obj.as_(ipv_cls)
    except Exception:  # not a property value at all
        return None


def unbox_int(obj, ipv_cls=None) -> int | None:
    """Unbox a ``winrt.system.Object`` holding an integer; anything else -> None."""
    pv = _as_ipv(obj, ipv_cls)
    if pv is None:
        return None
    getter = INT_GETTERS.get(int(pv.type))
    if getter is None:
        return None
    return int(getattr(pv, getter)())


def unbox_bool(obj, ipv_cls=None) -> bool | None:
    pv = _as_ipv(obj, ipv_cls)
    if pv is None or int(pv.type) != BOOL_TYPE:
        return None
    return bool(pv.get_boolean())


def unbox_str(obj, ipv_cls=None) -> str | None:
    if isinstance(obj, str):
        return obj
    pv = _as_ipv(obj, ipv_cls)
    if pv is None or int(pv.type) != STRING_TYPE:
        return None
    return str(pv.get_string())


def _lookup(props, key):
    try:
        return props.lookup(key) if props.has_key(key) else None
    except Exception:
        return None


async def _read_devnodes(ipv) -> list[DevNode]:
    from winrt.windows.devices.enumeration import DeviceInformation, DeviceInformationKind

    nodes: list[DevNode] = []
    found = await DeviceInformation.find_all_async(
        DEVNODE_AQS, [BAT_KEY, ALT_KEY, DEV_CONNECTED_KEY], DeviceInformationKind.DEVICE
    )
    for info in found:
        props = info.properties
        nodes.append(
            DevNode(
                instance_id=info.id,
                name=info.name or "",
                pnp=unbox_int(_lookup(props, BAT_KEY), ipv),
                pnp_alt=unbox_int(_lookup(props, ALT_KEY), ipv),
                connected=unbox_bool(_lookup(props, DEV_CONNECTED_KEY), ipv),
            )
        )
    return nodes


async def _read_aeps(ipv) -> dict[str, AepInfo]:
    from winrt.windows.devices.enumeration import DeviceInformation, DeviceInformationKind

    aeps: dict[str, AepInfo] = {}
    endpoints = await DeviceInformation.find_all_async(
        AEP_AQS, [AEP_ADDR_KEY, AEP_CONNECTED_KEY], DeviceInformationKind.ASSOCIATION_ENDPOINT
    )
    for info in endpoints:
        props = info.properties
        addr = normalize_aep_address(unbox_str(_lookup(props, AEP_ADDR_KEY), ipv))
        if addr is None:
            continue
        connected = unbox_bool(_lookup(props, AEP_CONNECTED_KEY), ipv)
        prev = aeps.get(addr)
        if prev is not None and prev.connected:
            continue  # keep a True from another endpoint of the same address
        aeps[addr] = AepInfo(addr, info.name or "", connected)
    return aeps


async def _read_async(aep_timeout_s: float) -> tuple[list[DevNode], dict[str, AepInfo]]:
    """Run both queries concurrently.

    The association-endpoint query sometimes takes ~60 s on Windows, which waits on network
    protocol providers. It is bounded by ``aep_timeout_s``, and on timeout the
    devnode connected flag is used instead.
    """
    ipv = _ipv_class()
    aep_task = asyncio.ensure_future(_read_aeps(ipv))
    nodes = await _read_devnodes(ipv)
    try:
        aeps = await asyncio.wait_for(aep_task, aep_timeout_s)
    except TimeoutError:
        log.debug("paired-endpoint query exceeded %.1f s; using devnode connected flags",
                  aep_timeout_s)
        aeps = {}
    except OSError as exc:
        log.debug("paired-endpoint query failed (%s); using devnode connected flags", exc)
        aeps = {}
    log.debug("read %d devnodes, %d paired endpoints", len(nodes), len(aeps))
    return nodes, aeps


class WinRTReader:
    """Reads the battery levels Windows has stored for paired Bluetooth devices."""

    def __init__(self, aep_timeout_s: float = AEP_TIMEOUT_S):
        self.aep_timeout_s = aep_timeout_s

    def read(self) -> list[Reading]:
        nodes, aeps = asyncio.run(_read_async(self.aep_timeout_s))
        return merge_readings(nodes, aeps)
