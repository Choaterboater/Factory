# btbattery: Bluetooth battery levels from Windows to MQTT / Home Assistant

`btbattery` is a small headless agent for Windows 10/11. It reads the battery percentage Windows
already stores for each paired Bluetooth device (mice, keyboards, controllers, headsets), works
out whether each device is connected and whether its value is still fresh, and publishes it to an
MQTT broker with **Home Assistant MQTT discovery**. Each peripheral appears in HA as its own device
with a **Battery** sensor and a **Connected** binary sensor. When Windows only has an old cached
value, the device goes `unavailable` instead of showing a frozen number.

It needs no admin rights and is not a tray app.

## Install

Python 3.11+ on Windows:

```powershell
cd projects\internal\bluetooth-battery-report-windows
python -m pip install -e ".[dev]"
```

Runtime dependencies are `paho-mqtt` and the `winrt-*` packages (installed only on Windows).
A virtual environment is recommended (`python -m venv .venv` then `.venv\Scripts\Activate.ps1`);
the `[dev]` extra adds `pytest`, `hypothesis` and `ruff`.

## Use

```powershell
# What Windows knows right now (table or JSON)
btbattery list
btbattery list --json

# One poll: publish discovery, availability and state, then disconnect cleanly
$env:BTBATTERY_MQTT_PASSWORD = "secret"      # the password is only read from this env var
btbattery publish --once --host 192.168.1.10 --username ha

# Run forever: poll every 60 s (300 s on battery power), publish on change plus a 15 min heartbeat
btbattery run --host 192.168.1.10 --username ha

# See what would be published, without a broker
btbattery publish --dry-run
btbattery run --dry-run --polls 3 --poll-s 1
btbattery publish --dry-run --fake-devices tests\fixtures\three_devices.json --node-id testpc
```

`python -m btbattery ...` works the same as `btbattery ...`. Every subcommand accepts
`--fake-devices PATH` (a JSON array in the `list --json` shape), `--config PATH` and `-v`.
`publish` and `run` accept `--host --port --username --node-id --base-topic --dry-run`. `run` also
accepts `--once`, `--polls N` and `--poll-s S`. Press Ctrl+C to stop `run`: it publishes the agent
`offline` and disconnects. If the agent crashes, the broker publishes `offline` through the last will.

If the broker can't be reached, `publish` logs a warning, retries for 10 s, then exits 1
(`could not connect to MQTT broker HOST:PORT`). `run` keeps retrying in the background and carries on polling.
`--poll-s` sets only the mains-power interval; on battery power `run` still sleeps `poll_s_on_battery` (300 s).

### Config file

The default is `%APPDATA%\btbattery\config.toml` if it exists; use `--config` to pick another file.
CLI flags override the file. Unknown keys, a `password` key, or `poll_s`/`heartbeat_s`/`stale_after_s`
below 1 are errors (exit 2).

```toml
[mqtt]
host = "192.168.1.10"
port = 1883
username = "ha"
# client_id = "btbattery-mypc"
# tls = true            # uses tls_set() with the system CAs

[agent]
# node_id = "mypc"      # default: hostname, lowercased, [^a-z0-9_] -> _
base_topic = "btbattery"
poll_s = 60
poll_s_on_battery = 300
heartbeat_s = 900
stale_after_s = 3600
discovery_prefix = "homeassistant"
```

### Start at logon (Scheduled Task, no admin)

Run it per user, not as a service, because SYSTEM may not see your Bluetooth state. Set the
password once as a user environment variable, then register a logon task:

```powershell
[Environment]::SetEnvironmentVariable("BTBATTERY_MQTT_PASSWORD", "secret", "User")
$exe = (Get-Command btbattery).Source
schtasks /Create /SC ONLOGON /TN "btbattery" /TR "`"$exe`" run" /RL LIMITED /F
```

Put the host and username in `%APPDATA%\btbattery\config.toml`. The PowerShell equivalent, which
also runs without a console window:

```powershell
$exe = (Get-Command btbattery).Source
$action  = New-ScheduledTaskAction -Execute $exe -Argument "run"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit 0 -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "btbattery" -Action $action -Trigger $trigger -Settings $settings
```

Remove it with `schtasks /Delete /TN btbattery /F`.

## Topics

`node` is the node id (hostname by default), `addr` is the 12-hex Bluetooth address
(`d0491656cd69`). Every topic is retained. Friendly names never appear in a topic or `unique_id`,
so renaming a device in Windows doesn't create a new HA device.

| Topic | Payload |
|---|---|
| `btbattery/{node}/status` | `online` / `offline` (agent; `offline` is also the last will) |
| `btbattery/{node}/{addr}/availability` | `online` / `offline` (per device freshness) |
| `btbattery/{node}/{addr}/state` | `{"battery":50,"connected":false,"source":"pnp","name":"MX Master 3S","last_seen":"2026-12-21T08:30:00Z"}` |
| `homeassistant/sensor/btbattery_{node}_{addr}/battery/config` | HA discovery: battery sensor |
| `homeassistant/binary_sensor/btbattery_{node}_{addr}/connected/config` | HA discovery: connectivity sensor |

The agent subscribes to `homeassistant/status` and republishes everything when HA sends `online`.
It also republishes on every (re)connect.

**Freshness.** A device is `online` while its value is fresh: it was connected, or its value changed,
within `stale_after_s` (1 h). Windows keeps the last value for devices that are off. A device
missing from a poll is published `offline`. **Publishing.** State is published when
battery, connected, source or name changes, and at least every `heartbeat_s` (15 min).

**How the value is read.** The value is the property `{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2` on
the device's `BTHLE`/`BTHENUM` devnodes (`source = "pnp"`), falling back to
`{83da6326-97a6-4088-9453-a1923f573b29} 103` (`pnp_alt`). Several devnodes of one device are
merged by address, and the lowest value wins. The connected flag comes from the paired
association endpoint (`System.Devices.Aep.IsConnected`). That Windows query sometimes takes about 60 s
because it waits on network discovery providers, so it is capped at 5 s. When it times out, the
devnode's own connected flag `{83da6326-97a6-4088-9453-a1923f573b29} 15` is used instead. Because
of this cap, `btbattery list` can take about 5 s.

## Example Home Assistant automation: battery below 20%

Alerts live in Home Assistant, not in this agent:

```yaml
alias: Bluetooth battery low
triggers:
  - trigger: numeric_state
    entity_id:
      - sensor.btbattery_mypc_d0491656cd69_battery
    below: 20
actions:
  - action: notify.notify
    data:
      message: >-
        {{ state_attr(trigger.entity_id, 'name') or trigger.entity_id }}
        battery is at {{ trigger.to_state.state }}%
```

## Not supported

- **2.4 GHz receivers (Logitech Unifying/Bolt, Razer…), see BatteryHub.** Only the Bluetooth
  battery level that Windows itself stores is read.
- Direct GATT battery subscriptions, tray icon, notifications, Windows Service mode, macOS/Linux,
  and removing HA devices when a device is unpaired (it is only marked offline).

## Test

```powershell
python -m ruff check .
python -m compileall -q src
python -m pytest -q
```

The tests need no MQTT broker. `tests/test_reader_live.py` reads the real Windows devices and is
skipped automatically off Windows. `tests/test_model_based.py` is a Hypothesis state machine
(200 examples × 30 steps) covering polls, clock jumps, broker reconnects and HA restarts.
Tests are named after the SPEC.md acceptance criteria, so `python -m pytest -q -k ac14` runs one criterion.

**Verified for this release** (Herald, 2026-12-21, Windows 11, Python 3.14.0, fresh venv,
`PYTHONIOENCODING`/`PYTHONUTF8` unset):

- `python -m pip install -e ".[dev]"`: exit 0
- `python -m ruff check .` gives `All checks passed!`, and `python -m compileall -q src` exits 0
- `python -m pytest -q -rs`: **140 passed, 0 skipped** in about 40 s (the live-reader test ran, because this is Windows)
- `btbattery --help` and `python -m btbattery --help`: exit 0
- `btbattery list --json`: 3 real devices (MX Master 3S 50 %, MX Keys Mac 5 %, Xbox Wireless Controller 100 %),
  all `connected: false`, in about 5.3 s
- `btbattery publish --dry-run --fake-devices tests\fixtures\three_devices.json --node-id testpc` and
  `btbattery run --dry-run --polls 3 --poll-s 1 --fake-devices ...` (about 2 s): exit 0
- `btbattery publish --host 127.0.0.1 --port 1 ...` (no broker): exit 1 after 10 s, as described above

## Test and review results

[TESTS.md](TESTS.md) and [REVIEW.md](REVIEW.md) (Sentinel, round 2) both **PASS**: all 21 acceptance
criteria in [SPEC.md](SPEC.md) hold. Round 1 failed on one defect: a device name outside the console
code page (emoji, CJK, Greek) crashed `list`, `list --json` and `--dry-run` when stdout was piped or
redirected. [FIXES.md](FIXES.md) fixed it: JSON output is now ASCII-escaped (consumers get the exact name
back), and the `list` table prints `?` for characters the code page can't show. The regression test is
`pytest -k sentinel_f1`.

Known limits, none blocking (REVIEW.md "Later"):

- **Not yet checked on real hardware with a broker.** The SPEC's real-device checks (Home Assistant,
  a live broker, a device switched on) were skipped. Every device was off during testing, so the
  devnode `connected` fallback has never been seen `True`.
- `btbattery list` takes about 5 s because the paired-device query hits its 5 s cap on the test PC.
- `--poll-s` doesn't change the on-battery interval (see [Use](#use)).
- After HA restarts, the last state of a device that has since vanished is republished with its old `last_seen`.
- Discovery uses `via_device: btbattery_{node}`, a device the agent never announces itself (as the spec says).
  Check the HA log for warnings on first install.
- Build details and departures from the spec are in [BUILD_NOTES.md](BUILD_NOTES.md).

## Credits and clean-room note

The ideas (the battery property key and honest staleness) came from
[krisgfx9/Wireless-Device-Battery-Monitor (BatteryHub)](https://github.com/krisgfx9/Wireless-Device-Battery-Monitor)
and pips. Both are GPL-3.0 and were used as **inspiration only**: none of their code was copied or
read. This implementation is written from our own probes of Windows and the Microsoft documentation.
