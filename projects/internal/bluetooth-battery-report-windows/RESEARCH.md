# RESEARCH: Bluetooth battery report for Windows, published over MQTT

Date: 2026-12-21. Author: Scout.

## Evidence quality: read this first

- **The `research/` folder is empty.** Reddit and Bluesky returned 403. X and Firecrawl were skipped because no keys are set. HN, GitHub and Stack Overflow returned 0 items. The collector's query was cut off at "bluetooth battery report windows published over", so it never contained "MQTT". The query wording caused this, not the sources (same failure as 2026-12-20).
- **I researched by hand instead**, using web search plus fetches of the main READMEs and threads listed below. GitHub API calls failed: `gh` auth is invalid (401) and the unauthenticated rate limit was used up. Star counts here come from the job brief and fetched pages, not from the API.
- Most of the evidence is older than 30 days (HA forum posts and Microsoft Q&A from 2023–2024). The demand signal is real but long-running, not new. The only fresh item is PC Gamer's coverage, dated 2026-09-29.
- I only read the krisgfx9 README up to about 40k of its 122k characters word for word. Items marked *(unverified)* come from a summary of the rest.

## Who wants this and why

1. **Home Assistant users with a Windows PC.** They want the headphone, mouse, keyboard and controller batteries on their dashboard, plus an automation like "charge your headset" or a notification at night. Windows shows these levels only in Settings. Android shows them too, but HA and Linux hosts can't read them.
   - A user wanted a Bluetooth speaker's battery in HA and scripted it through cron, a file and a `command_line` sensor, then asked others for better methods. Nobody replied: [HA forum 549675](https://community.home-assistant.io/t/battery-level-of-the-bluetooth-device/549675)
   - On macOS, someone published a Magic Mouse battery over MQTT "as I always end with an empty Magic Mouse battery": [HA forum 688886](https://community.home-assistant.io/t/magic-mouse-battery-level-monitoring-with-unix-standard-tools-and-the-home-assistant-app/688886)
   - A long-running thread on wanting Bluetooth info (battery, volume) in HA: [HA forum 189087](https://community.home-assistant.io/t/bluetooth-info-such-as-battery-volume-other/189087)
2. **Windows users who want battery levels visible at all.** "Why this kind of functionality isn't built into Windows already is a mystery" ([PC Gamer, 2026-09-29](https://www.pcgamer.com/software/windows/this-neat-home-brew-vibe-coded-windows-tray-utility-makes-it-so-much-easier-and-more-efficient-to-track-wireless-kit-battery-levels/)). See also the Microsoft Q&A threads asking for a tray indicator ([1158400](https://learn.microsoft.com/en-us/answers/a/1158400), [1277194](https://learn.microsoft.com/en-us/answers/a/1277194)). This group is already well served by tray apps (see below). **We should serve group 1, not group 2.**
3. **Scripters and power users.** Several gists and repos exist only to get the number out with PowerShell ([HyperNylium](https://github.com/HyperNylium/Get-Bluetooth-Battery-Persentage), [MS Q&A 1272102](https://learn.microsoft.com/en-in/answers/questions/1272102/how-to-get-bluetooth-battery-percentage-in-powersh)). That shows people want a machine-readable feed, not just another UI.

## Top pain points and feature requests

| # | Pain / request | Evidence |
|---|---|---|
| P1 | **No Windows tool sends peripheral battery to HA/MQTT.** The MQTT agents publish the PC's *own* battery and system stats only. A search for one turned up nothing. | [hass-link](https://gstevenson.github.io/hass-link/), [hass-workstation-service](https://github.com/PiotrMachowski/hass-workstation-service), [HASS.Agent thread](https://community.home-assistant.io/t/hass-agent-windows-client-to-receive-notifications-use-commands-sensors-quick-actions-and-more/369094), [HAcomms](https://community.home-assistant.io/t/hacomms-let-ha-know-a-little-about-your-windows-pc/762167) |
| P2 | **Windows' own value goes stale.** "Windows doesn't ask BLE devices to notify it when their battery levels change", so a whole service exists just to subscribe for it. | [joelspadin/BleBatterySubscribe](https://github.com/joelspadin/BleBatterySubscribe) |
| P3 | **Windows only shows battery for some devices.** Windows reads BLE GATT Battery Service (0x180F) and, on newer builds, hands-free (HFP) reports from some classic headsets. Older and proprietary devices show nothing, and some headphones use a different property key. | [SpartanX1/bluetooth_classic_battery_windows](https://github.com/SpartanX1/bluetooth_classic_battery_windows) (RFCOMM `IPHONEACCEV` workaround), [xm4battery / WmiPnp](https://github.com/nikvoronin/WmiPnp) (WH-1000XM4 uses `{83da6326-97a6-4088-9453-a1923f573b29} 103`), [allthings.how](https://allthings.how/how-to-check-bluetooth-battery-level-on-windows-11/) |
| P4 | **2.4 GHz dongles (Logitech Unifying/Bolt/Lightspeed, Razer, etc.) don't report to Windows at all**, so you need vendor HID code. | [MS Q&A 1277194](https://learn.microsoft.com/en-us/answers/a/1277194), [pips README](https://raw.githubusercontent.com/a-mayur/pips/main/README.md) ("USB receivers … not supported") |
| P5 | **Agent apps drain the battery.** A Surface Pro user said HASS.Agent was "using 49% of battery, the most of any app" while sending battery every 10 min, and asked for reporting "only while on power". | [HASS.Agent thread p.~30](https://community.home-assistant.io/t/hass-agent-windows-client-to-receive-notifications-use-commands-sensors-quick-actions-and-more/369094?page=30) |
| P6 | **Asleep or disconnected devices show a fake last value.** BatteryHub dims a stale reading because sleeping devices don't answer. HA needs "unavailable" instead of a frozen 80%. | [krisgfx9 README](https://raw.githubusercontent.com/krisgfx9/Wireless-Device-Battery-Monitor/HEAD/README.md) |
| P7 | **Alerts.** Users want a warning below a threshold rather than having to look. A commenter on the PowerShell answer suggested alerting only under 30%. BatteryHub ships 20/10/5% and fully-charged alerts. | [MS Q&A 1158400](https://learn.microsoft.com/en-us/answers/a/1158400), krisgfx9 README |
| P8 | **Unsigned exe and SmartScreen warnings; no admin rights.** Every hobby tool lists this as a limitation and pitches "no admin rights" as a feature. | pips README, krisgfx9 README *(unverified for SmartScreen)* |

## Existing tools

| Tool | What it does well | Weaknesses for our use | License |
|---|---|---|---|
| **krisgfx9/Wireless-Device-Battery-Monitor ("BatteryHub")**, 8.1k★ | C++/Win32, about 350 KB, about 2 MB RAM, per-user install. Huge vendor HID coverage (Logitech HID++, Razer, SteelSeries, Corsair, HyperX…) plus "any Bluetooth device Windows knows a battery level for". Taskbar widget, alerts, 24h/7d/30d history TSV, time-to-empty, CLI `--list/--dump`. *(unverified: `--json`, `status.json`)* | **No MQTT, no HA, no API.** Polls every 60 s. Desktop UI only. | **GPL-3.0+**: technique only, no code |
| **a-mayur/pips** | Rust single exe on Windows plus a macOS menu bar app. Reads `DEVPKEY_Bluetooth_Battery` with a device watcher for live updates. Shows earbud L/R/case. | Bluetooth only, no receivers, floating strip can misplace after taskbar updates, no MQTT | GPL-3.0+ |
| **Bluetooth Battery Monitor (Luculent)** | Polished commercial tray app, AirPods per-bud, Beats at 1% steps ([changelog](https://www.softpedia.com/progChangelog/Bluetooth-Battery-Monitor-Changelog-257006.html)) | Paid, closed, no MQTT | Proprietary |
| **Bluetooth Battery Level** ([MS Store](https://apps.microsoft.com/detail/9p2rfzsb04g2?hl=en-US)), Bisbee, VisoDyne | Tray list of device levels | UI only, closed | Proprietary |
| **HASS.Agent** / hass-link / hass-workstation-service / IOT Link | MQTT with HA discovery, the PC's own battery, CPU, etc. | **No peripheral battery.** HASS.Agent reportedly drains battery (P5). You could hack it with a PowerShell sensor. | MIT / various |
| **BleBatterySubscribe** | Fixes stale BLE values by subscribing to 0x2A19 notifications | Needs admin, Developer Mode and .NET 7. Only fixes Windows' value and publishes nothing. 6★ | MIT |
| **SpartanX1/bluetooth_classic_battery_windows** | RFCOMM listener for the `IPHONEACCEV` AT command (classic headsets) | Device must be paired *and disconnected*. Self-described "an attempt". | MIT |
| **PowerShell one-liners** (`Get-PnpDeviceProperty -KeyName '{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2'`) | Zero install, works for many devices | Slow (spawns a process), no events, no publishing | n/a |
| **ble2mqtt / ESP32 BLETracker** | BLE→MQTT bridges | Read advertisements from a separate radio. They can't see devices paired to the PC, and connected peripherals usually stop advertising. | MIT / various |

**Gap:** no tool takes the battery levels *Windows already knows* and publishes them to MQTT with HA discovery. That is a small, well-defined niche, and the market-leading tray app (BatteryHub) doesn't fill it.

## Technical facts the planner needs (all must be verified on a real PC)

- **Primary source:** the PnP device property `{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2` (`DEVPKEY_Bluetooth_Battery`, byte, percent). Windows fills it for BLE GATT Battery Service devices and for HFP-reporting classic headsets. It can be read without admin through WinRT `DeviceInformation`/`PnpObject` with that string as a requested property, plus a `DeviceWatcher` for change events (pips' approach), or through SetupAPI/CfgMgr32. I found no official Microsoft documentation of the GUID; it is community-established ([MS Q&A](https://learn.microsoft.com/en-us/answers/a/1158400), [HyperNylium](https://github.com/HyperNylium/Get-Bluetooth-Battery-Persentage)).
- **Secondary key** seen on Sony WH-1000XM4: `{83da6326-97a6-4088-9453-a1923f573b29} 103` ([WmiPnp](https://github.com/nikvoronin/WmiPnp)).
- **Freshness fix:** for connected BLE devices, also read or subscribe to GATT 0x180F / 0x2A19 directly ([BleBatterySubscribe](https://github.com/joelspadin/BleBatterySubscribe), [GattServiceUuids.Battery](https://learn.microsoft.com/en-us/uwp/api/windows.devices.bluetooth.genericattributeprofile.gattserviceuuids.battery)).
- **HA side:** use [MQTT discovery](https://www.home-assistant.io/docs/mqtt/discovery/): `sensor`, `device_class: battery`, `unit_of_measurement: %`, `state_class: measurement`, plus an availability topic with an LWT.

## Recommendations: what we must build to be worth using

1. **Fill P1 and nothing else: a headless Windows agent that publishes the Bluetooth battery levels Windows knows to MQTT with Home Assistant discovery.** Create one HA *device* per peripheral (stable ID from the Bluetooth address, not the friendly name), with a battery sensor plus `connected` and `last_seen` entities. Don't build a tray UI; BatteryHub, pips and Luculent already do that well. Vendor 2.4 GHz HID (P4) is **out of scope for v1**. Say so in the README and point to BatteryHub for it.
2. **Read through the PnP property plus a watcher, and fix staleness (P2, P3).** Read `{104EA319…} 2` for every paired Bluetooth device and fall back to `{83da6326…} 103`. Update on `DeviceWatcher` property-changed events rather than tight polling. For connected BLE devices, optionally subscribe to GATT 0x2A19. Record and publish *which* source produced each reading (`source: pnp|pnp_alt|gatt`), so "why is my headset missing" can be debugged.
3. **Be honest about state (P6).** Publish retained values. Mark a device `unavailable` (per-device availability) when it disconnects or hasn't reported for N minutes. Use an LWT so HA shows the whole agent offline when the PC sleeps or shuts down. Never leave a frozen percentage that looks live.
4. **Be cheap and unprivileged (P5, P8).** Run per user, no admin, no .NET runtime prerequisite if avoidable. Publish only on change plus a slow heartbeat (default 15 min). Add a config option to pause or slow publishing on battery power. Re-publish discovery on broker reconnect and HA `homeassistant/status: online`.
5. **Make it scriptable and testable without hardware.** Provide `--list` and `--once --json` for debugging, and put the device reader behind an interface so the MQTT/discovery layer can be unit-tested with a fake reader and a local broker (e.g. mosquitto or an in-process fake). Real-hardware verification is a separate manual step. Make that explicit in the handoff, because no build here can prove Bluetooth reads.
6. **Clean-room from GPL sources.** BatteryHub and pips are GPL-3.0+. Take ideas only: the property key, the watcher, the dimmed-when-stale behaviour. Copy no code. Use the Microsoft docs and the MIT-licensed references (BleBatterySubscribe, SpartanX1) as technical references, and note this in the README's credits. Alerts (P7) can live in HA automations, so we can skip building notifications. Document one example automation instead.

## Open questions for the planner

- Stack: C#/.NET (first-class WinRT plus MQTTnet, but needs a runtime or a self-contained publish) vs Python (`winrt-Windows.Devices.Enumeration` plus `paho-mqtt`; easiest for our test pipeline, but needs packaging). Recommendation: **Python for the MVP** so tests run in the factory, packaged later if it proves useful.
- Run as a logon Scheduled Task (per user, sees the user's devices) rather than a Windows Service. A service runs as SYSTEM and may not see per-user Bluetooth state; verify this.

## Sources

- https://raw.githubusercontent.com/krisgfx9/Wireless-Device-Battery-Monitor/HEAD/README.md
- https://www.pcgamer.com/software/windows/this-neat-home-brew-vibe-coded-windows-tray-utility-makes-it-so-much-easier-and-more-efficient-to-track-wireless-kit-battery-levels/
- https://raw.githubusercontent.com/a-mayur/pips/main/README.md
- https://github.com/joelspadin/BleBatterySubscribe
- https://github.com/SpartanX1/bluetooth_classic_battery_windows
- https://github.com/nikvoronin/WmiPnp
- https://github.com/HyperNylium/Get-Bluetooth-Battery-Persentage
- https://learn.microsoft.com/en-us/answers/a/1158400
- https://learn.microsoft.com/en-us/answers/a/1277194
- https://learn.microsoft.com/en-in/answers/questions/1272102/how-to-get-bluetooth-battery-percentage-in-powersh
- https://learn.microsoft.com/en-us/uwp/api/windows.devices.bluetooth.genericattributeprofile.gattserviceuuids.battery
- https://community.home-assistant.io/t/battery-level-of-the-bluetooth-device/549675
- https://community.home-assistant.io/t/magic-mouse-battery-level-monitoring-with-unix-standard-tools-and-the-home-assistant-app/688886
- https://community.home-assistant.io/t/bluetooth-info-such-as-battery-volume-other/189087
- https://community.home-assistant.io/t/hass-agent-windows-client-to-receive-notifications-use-commands-sensors-quick-actions-and-more/369094?page=30
- https://community.home-assistant.io/t/hacomms-let-ha-know-a-little-about-your-windows-pc/762167
- https://gstevenson.github.io/hass-link/
- https://github.com/PiotrMachowski/hass-workstation-service
- https://www.home-assistant.io/docs/mqtt/discovery/
- https://www.softpedia.com/progChangelog/Bluetooth-Battery-Monitor-Changelog-257006.html
- https://apps.microsoft.com/detail/9p2rfzsb04g2?hl=en-US
- https://allthings.how/how-to-check-bluetooth-battery-level-on-windows-11/
