"""Freshness, change detection and heartbeat (SPEC F3, F4) against an injected clock.

All times are whole seconds from ``now()``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable

from btbattery.model import DeviceState, Reading

ONLINE = "online"
OFFLINE = "offline"


class Tracker:
    def __init__(
        self,
        now: Callable[[], int],
        *,
        stale_after_s: int = 3600,
        heartbeat_s: int = 900,
    ):
        self.now = now
        self.stale_after_s = stale_after_s
        self.heartbeat_s = heartbeat_s
        self.devices: dict[str, DeviceState] = {}

    def observe(self, readings: Iterable[Reading]) -> int:
        """Record one poll. Returns the poll time.

        ``last_seen`` becomes the poll time when the device is connected, or when its battery
        value differs from the last value seen (a device's very first value is not a change).
        Devices missing from the poll keep their history but have no current reading.
        """
        t = int(self.now())
        present = {}
        for r in readings:
            present[r.address] = r
        for addr, r in present.items():
            st = self.devices.get(addr)
            if st is None:
                st = self.devices[addr] = DeviceState()
                changed = False
            else:
                changed = st.last_value is not None and st.last_value != r.battery
            if r.connected or changed:
                st.last_seen = t
            st.reading = r
            st.last_reading = r
            st.last_value = r.battery
        for addr, st in self.devices.items():
            if addr not in present:
                st.reading = None
        return t

    def known(self) -> list[str]:
        return sorted(self.devices)

    def availability(self, addr: str, at: int | None = None) -> str:
        st = self.devices.get(addr)
        if st is None or st.reading is None or st.last_seen is None:
            return OFFLINE
        t = int(self.now()) if at is None else at
        return ONLINE if t - st.last_seen <= self.stale_after_s else OFFLINE

    def state_due(self, addr: str, at: int | None = None) -> bool:
        """True iff the device has a reading and its tuple changed or the heartbeat elapsed."""
        st = self.devices.get(addr)
        if st is None or st.reading is None:
            return False
        if st.last_published != st.reading.state_tuple() or st.last_published_at is None:
            return True
        t = int(self.now()) if at is None else at
        return t - st.last_published_at >= self.heartbeat_s

    def mark_published(self, addr: str, reading: Reading, at: int | None = None) -> None:
        st = self.devices[addr]
        st.last_published = reading.state_tuple()
        st.last_published_at = int(self.now()) if at is None else at
