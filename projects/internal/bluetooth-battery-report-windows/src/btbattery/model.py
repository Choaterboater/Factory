"""Pure data types shared by every module."""

from __future__ import annotations

from dataclasses import dataclass

SOURCES = ("pnp", "pnp_alt")


@dataclass(frozen=True)
class DevNode:
    """One Bluetooth devnode as read from Windows, before grouping.

    ``pnp`` / ``pnp_alt`` hold the already-unboxed raw values of the two battery keys
    (any int, or None); validation to 0..100 happens in :mod:`btbattery.parse`.
    """

    instance_id: str
    name: str = ""
    pnp: int | None = None
    pnp_alt: int | None = None
    connected: bool | None = None  # devnode connected flag; used only when the AEP has no answer


@dataclass(frozen=True)
class AepInfo:
    """A paired association endpoint: the source of the connected flag."""

    address: str  # 12 lowercase hex characters
    name: str = ""
    connected: bool | None = None


@dataclass(frozen=True)
class Reading:
    """One device after merging: what `list --json` prints and what gets published."""

    address: str  # 12 lowercase hex characters
    name: str
    battery: int
    source: str  # "pnp" or "pnp_alt"
    connected: bool

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "name": self.name,
            "battery": self.battery,
            "source": self.source,
            "connected": self.connected,
        }

    def state_tuple(self) -> tuple:
        """The tuple whose change triggers a state publish (F4)."""
        return (self.battery, self.connected, self.source, self.name)


@dataclass
class DeviceState:
    """What the Tracker remembers per address."""

    reading: Reading | None = None  # latest reading; None when missing from the last poll
    last_value: int | None = None  # last battery value ever seen (survives a vanish)
    last_seen: int | None = None
    last_published: tuple | None = None
    last_published_at: int | None = None
    last_reading: Reading | None = None  # latest non-None reading, for republishing state
