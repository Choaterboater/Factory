"""AC vs battery power, via kernel32 GetSystemPowerStatus."""

from __future__ import annotations

import sys


def ac_line_status_is_battery(ac_line_status: int) -> bool:
    """ACLineStatus: 0 = on battery; 1 = on AC; 255 = unknown (treated as AC)."""
    return ac_line_status == 0


def on_battery_power() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class SYSTEM_POWER_STATUS(ctypes.Structure):  # noqa: N801 - Win32 name
        _fields_ = [
            ("ACLineStatus", wintypes.BYTE),
            ("BatteryFlag", wintypes.BYTE),
            ("BatteryLifePercent", wintypes.BYTE),
            ("SystemStatusFlag", wintypes.BYTE),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    status = SYSTEM_POWER_STATUS()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return False
    return ac_line_status_is_battery(status.ACLineStatus & 0xFF)
