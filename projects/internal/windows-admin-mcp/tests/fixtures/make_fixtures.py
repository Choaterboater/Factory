"""Regenerate the JSON envelope fixtures: python tests/fixtures/make_fixtures.py (from the project folder).

The envelopes use the back-end contract format (what scripts/ps/*.ps1 print on stdout).
"""

import json
from pathlib import Path

F = Path(__file__).parent
SYS32 = "C:/Windows/System32/".replace("/", "\\")


def svc(name, display, state="running", start="automatic"):
    return {
        "name": name,
        "display_name": display,
        "state": state,
        "start_type": start,
        "account": "LocalSystem",
        "binary_path": SYS32 + name + ".exe",
        "description": display + " service.",
    }


def upd(date, title, result, op="install", hr=0):
    return {
        "date": date,
        "title": title,
        "operation": op,
        "result": result,
        "hresult": hr,
        "update_id": "0a598394-128b-4bbd-aa10-b36cd252510a",
        "client_application_id": "MoUpdateOrchestrator",
    }


def write(name, data):
    (F / name).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def main():
    write(
        "services7.json",
        {"status": "ok", "items": [svc(n, "Service " + n.upper()) for n in "ebgadcf"]},
    )
    write(
        "services_mixed.json",
        {
            "status": "ok",
            "items": [
                svc("Spooler", "Print Spooler", "running", "automatic"),
                svc("wuauserv", "Windows Update", "stopped", "manual"),
                svc("BITS", "Background Intelligent Transfer Service", "stopped", "automatic"),
                svc("gupdate", "Google Update Service", "stopped", "automatic"),
                svc("Fax", "Fax", "stopped", "disabled"),
                svc("Dhcp", "DHCP Client", "running", "automatic"),
            ],
        },
    )
    # enabled was computed by startup.ps1 from the StartupApproved first byte noted in "approved".
    startup = [
        ("HKCU_Run", "Zeta", "zeta.exe", False, True, "03"),
        ("HKCU_Run", "alpha", "alpha.exe", True, True, "02"),
        ("HKLM_Run", "Beta", "beta.exe /b", True, True, "06"),
        ("Startup_User", "Notes.lnk", "C:/Users/u/Startup/Notes.lnk".replace("/", "\\"), True, True, None),
        ("HKCU_RunOnce", "Setup", "setup.exe /once", True, False, None),
    ]
    write(
        "startup.json",
        {
            "status": "ok",
            "skipped_sources": ["HKLM_Run32"],
            "items": [
                {
                    "id": f"{src}:{name}",
                    "source": src,
                    "name": name,
                    "command": cmd,
                    "enabled": enabled,
                    "can_toggle": toggle,
                    "approved": approved,
                }
                for src, name, cmd, enabled, toggle, approved in startup
            ],
        },
    )
    write(
        "updates.json",
        {
            "status": "ok",
            "items": [
                upd("2026-12-10T08:00:00", "Security Intelligence Update for Microsoft Defender Antivirus - KB2267602 (Version 1.467.63.0)", "succeeded"),
                upd("2026-12-12T09:30:00", "2026-12 Cumulative Update for Windows 11 (KB5050001)", "failed", hr=-2145124329),
                upd("2026-12-01T07:00:00", "9NRZT3Q9R3DL-Microsoft.WindowsAppRuntime.2", "aborted", hr=-2147467260),
                upd("2026-12-15T11:00:00", "Intel - Display - 31.0.101.5000", "succeeded_with_errors"),
                upd("2026-12-14T10:00:00", "2026-12 .NET Framework Update (KB5050002)", "failed", op="uninstall", hr=-2145124330),
                upd("2026-12-16T12:00:00", "Windows Malicious Software Removal Tool - KB890830", "in_progress"),
            ],
        },
    )


if __name__ == "__main__":
    main()
