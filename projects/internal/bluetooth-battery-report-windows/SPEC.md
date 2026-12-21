# SPEC: btbattery, the Bluetooth battery levels Windows knows, published to MQTT for Home Assistant

Owner of this spec: Atlas. Date: 2026-12-21. Builder: the build step after this one.
Inputs: `RESEARCH.md` (Scout). There is no REVERSE.md. There is no scaffold (template "none") and no `.factory/project.json` yet; task 1 creates it.

## What it is and who it is for

`btbattery` is a small headless Python agent for Windows. It reads the battery percentage that Windows already stores for each paired Bluetooth device (mice, keyboards, controllers, headsets), works out whether each device is connected and whether its value is still fresh, and publishes all of that to an MQTT broker with Home Assistant MQTT discovery. Every peripheral then shows up in HA as its own device, with a battery sensor and a connected sensor, and goes `unavailable` instead of showing a frozen number. It is for Home Assistant users with a Windows PC (RESEARCH.md group 1, pain point P1). No existing tool publishes *peripheral* battery levels from Windows to MQTT. It is not a tray app: BatteryHub, pips and Luculent already cover that.

**Clean-room rule:** BatteryHub (krisgfx9) and pips are GPL-3.0. Take only ideas (the property key, the honest-staleness behaviour). Copy no code, and don't open their source files while building. Our own sources are the probes below and the Microsoft docs.

## Facts verified on this PC on 2026-12-21 (the builder must rely on these, not re-guess)

Probed with Python 3.14, `winrt-Windows.Devices.Enumeration` 10.0.28000, and PowerShell `Get-PnpDeviceProperty`. No admin rights were needed.

1. **Battery key.** `{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2` holds the percentage. The live reads were `MX Keys Mac` = 5, `MX Master 3S` = 50, `Xbox Wireless Controller` = 100.
2. **The working query** (0.03 s for 6 devnodes):
   ```python
   await DeviceInformation.find_all_async(
       'System.Devices.DeviceInstanceId:~<"BTHLE\\" OR System.Devices.DeviceInstanceId:~<"BTHENUM\\"',
       [BAT_KEY, ALT_KEY], DeviceInformationKind.DEVICE)
   ```
   - Use the 3-argument `find_all_async` overload. The long-named `find_all_async_with_kind_aqs_filter_and_additional_properties` raises a `DeprecationWarning`.
   - Filtering with `System.Devices.EnumeratorName:="BTHLE"` fails with `OSError ... Full text search is not supported`. Don't use it.
   - Static methods live on the metaclass. `dir(DeviceInformation)` doesn't list them, but calling them works.
3. **Values are boxed.** `properties.lookup(key)` returns a `winrt.system.Object` (or `None`). Unbox it with `obj.as_(IPropertyValue)` (from `winrt.windows.foundation`), check `.type` (`1` = UInt8), then call `.get_uint8()`. `has_key(key)` is True even on devnodes where the value is `None`, so `has_key` doesn't prove a reading exists.
4. **Several devnodes per device.** The Xbox controller has two BTHLE devnodes with the same address (`...a&1745455e&0&f46ad7328a72` and `...a&bbc5cff&0&f46ad7328a72`), and both report 100. An AirPods pair has about 12 BTHENUM devnodes. Group by address.
5. **Address formats** (the last path segment of the instance ID ends with the 12-hex address, optionally followed by `_C00000000`):
   - `BTHLE\Dev_e99a984fde0b\a&1745455e&0&e99a984fde0b` → `e99a984fde0b`
   - `BTHENUM\DEV_F05CD5394AE3\A&8FFBF6&0&BLUETOOTHDEVICE_F05CD5394AE3` → `f05cd5394ae3`
   - `BTHENUM\{0000111E-0000-1000-8000-00805F9B34FB}_VID&0001004C_PID&200E\A&8FFBF6&0&F05CD5394AE3_C00000000` → `f05cd5394ae3`
   - Rule: take the last `\`-separated segment and match `([0-9A-Fa-f]{12})(?:_C0+)?$`. With no match, skip the devnode.
6. **Connected state** comes from paired association endpoints, not from devnodes:
   ```python
   await DeviceInformation.find_all_async(
       'System.Devices.Aep.IsPaired:=System.StructuredQueryType.Boolean#True',
       ["System.Devices.Aep.DeviceAddress", "System.Devices.Aep.IsConnected"],
       DeviceInformationKind.ASSOCIATION_ENDPOINT)
   ```
   `DeviceAddress` is a string like `'d0:49:16:56:cd:69'` (other endpoints carry IP addresses such as `'192.168.1.71'`; ignore anything that isn't 6 hex pairs). `IsConnected` is a boolean (type 11) or `None`.
7. **Stale values are real (P6).** At probe time every Bluetooth device had `IsConnected=False`, yet MX Keys still reported 5%. Windows keeps the last value. That is why the freshness rule in F3 exists.
8. `paho-mqtt` 2.1.0 is installed. `Client.__init__` takes `callback_api_version` first; use `CallbackAPIVersion.VERSION2`. `publish(topic, payload=None, qos=0, retain=False, properties=None)` and `will_set(...)` have the same parameters.
9. No MQTT broker (mosquitto) is installed on this PC. **Tests must not need a broker.**

## Stack and how it runs

- **Python ≥ 3.11** (3.14 on this PC). Use the src layout and the conventions of `templates/cli-python` (hatchling, argparse, ruff, pytest), adapted by hand because the job has no scaffold.
- Runtime dependencies: `paho-mqtt>=2.0` and `winrt-runtime`, `winrt-Windows.Devices.Enumeration`, `winrt-Windows.Foundation` (all with marker `sys_platform == "win32"`). Config uses the stdlib `tomllib`.
- Dev dependencies: `pytest>=8`, `hypothesis>=6`, `ruff>=0.6`.
- Package `btbattery` under `src/btbattery/`, console script `btbattery = "btbattery.cli:main"`, also runnable as `python -m btbattery`.
- It runs per user at logon (Scheduled Task, documented in README) and needs no admin rights. It is not a Windows Service, because SYSTEM may not see per-user Bluetooth state.
- `.factory/project.json` commands:
  - install: `python -m pip install -e ".[dev]"`
  - build: `python -m ruff check . && python -m compileall -q src`
  - test: `python -m pytest -q`
  - run: `btbattery --help`

### Module layout (the seams that make it testable)

| Module | Responsibility | Touches Windows or the network? |
|---|---|---|
| `model.py` | `Reading(address, name, battery, source, connected)` and `DeviceState`, pure dataclasses | no |
| `parse.py` | `address_from_instance_id`, `normalize_aep_address`, `merge_readings` (grouping and duplicate rules) | no |
| `reader_winrt.py` | the only module that imports `winrt`. Runs the two queries, unboxes values and hands raw tuples to `parse.py` | Windows |
| `reader_fake.py` | `FakeReader` from a list or a JSON file (`--fake-devices`) | no |
| `state.py` | `Tracker`: freshness, change detection, heartbeat, all against an injected clock `now: Callable[[], int]` (whole seconds) | no |
| `ha.py` | topic names and discovery payload builders | no |
| `publisher.py` | `Publisher`: drives a client with the paho-compatible methods (`connect`, `publish`, `subscribe`, `will_set`, `loop_start`, `loop_stop`, `disconnect`, `username_pw_set`) and handles on-connect and HA-birth republish | no (client injected) |
| `power.py` | `on_battery_power() -> bool` via `ctypes` `GetSystemPowerStatus` | Windows |
| `config.py` | TOML file plus CLI overrides plus env password | no |
| `cli.py` | `list`, `publish`, `run` subcommands | wires the rest |

## Features

### F1. Read battery levels from Windows (`btbattery list`)
- Read every BTHLE/BTHENUM devnode with the two keys: primary `{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2` → `source="pnp"`, alternative `{83da6326-97a6-4088-9453-a1923f573b29} 103` → `source="pnp_alt"`. A value counts only if it unboxes to an integer type and lies within 0..100. Anything else (None, other types, 101–255) is ignored, and a debug log line names the devnode.
- **Merge rule** (`merge_readings`), applied per address, in order:
  1. Drop devnodes with no address (fact 5) or no valid value.
  2. If any devnode has a `pnp` value, use only those; otherwise use the `pnp_alt` values.
  3. Among the remaining values, take the **minimum** (the conservative choice for low-battery alerts).
  4. The name is the first non-empty devnode name, with devnodes sorted by instance ID. If there is none, use the AEP name; if there is none, use the address as `AA:BB:CC:DD:EE:FF`.
  5. `connected` comes from the AEP map by address (fact 6). No entry or `None` → `False`.
  - Worked example: the two Xbox devnodes (100, 100) give one device, `f46ad7328a72`, battery 100, `source="pnp"`.
  - Worked example: nodes (pnp 40, pnp 55, pnp_alt 90) give 40/`pnp`; nodes (pnp_alt 70 only) give 70/`pnp_alt`.
- `btbattery list` prints a table (address, name, battery, source, connected). `btbattery list --json` prints a JSON array sorted by address, where each object has exactly these keys: `address` (12 lowercase hex characters), `name`, `battery` (int), `source`, `connected` (bool). Paired devices with no battery value are left out. Zero devices print `[]` and exit 0.
- `--fake-devices PATH` (on every subcommand) swaps the WinRT reader for `FakeReader` loaded from a JSON array in the same shape as `list --json`.

### F2. Home Assistant discovery and state topics
`node_id` defaults to the hostname, lowercased, with every character outside `[a-z0-9_]` replaced by `_` (`DESKTOP-O48COOH` → `desktop_o48cooh`). `base_topic` defaults to `btbattery`. `addr` is the 12-hex key.

| Topic | Payload | Retain |
|---|---|---|
| `{base}/{node}/status` | `online` / `offline` (agent; `offline` is also the LWT set with `will_set` before connecting) | yes |
| `{base}/{node}/{addr}/availability` | `online` / `offline` (per device, F3) | yes |
| `{base}/{node}/{addr}/state` | JSON `{"battery":50,"connected":false,"source":"pnp","name":"MX Master 3S","last_seen":"2026-12-21T08:30:00Z"}`, where `last_seen` is `null` until set | yes |
| `homeassistant/sensor/btbattery_{node}_{addr}/battery/config` | discovery JSON below | yes |
| `homeassistant/binary_sensor/btbattery_{node}_{addr}/connected/config` | discovery JSON below | yes |

- Battery discovery payload keys: `name: "Battery"`, `unique_id: "btbattery_{node}_{addr}_battery"`, `object_id`, `state_topic` (the state topic), `value_template: "{{ value_json.battery }}"`, `device_class: "battery"`, `unit_of_measurement: "%"`, `state_class: "measurement"`, `json_attributes_topic` (the state topic), `availability: [{topic: agent status}, {topic: device availability}]`, `availability_mode: "all"`, `device: {identifiers: ["btbattery_{addr}"], connections: [["bluetooth","aa:bb:cc:dd:ee:ff"]], name: <device name>, via_device: "btbattery_{node}"}`, `origin: {name: "btbattery"}`.
- Connected discovery payload: the same `device` and `availability`, plus `device_class: "connectivity"`, `value_template: "{{ 'ON' if value_json.connected else 'OFF' }}"`, `unique_id: "btbattery_{node}_{addr}_connected"`.
- The topic or `unique_id` never uses the friendly name, so renaming a device in Windows does not create a new HA device.
- Discovery payloads are valid JSON, published with QoS 1 and retained.

### F3. Honest freshness (P6), all in integer seconds
The `Tracker` keeps `last_seen` (int or None) per address, plus the last published state tuple and the time it was published.
- `last_seen` becomes `now` on a poll where the device is `connected`, **or** where its battery value differs from the previous poll's value. It starts as `None` when the agent starts. A value read on the first poll does not count as a change.
- Device availability is `online` iff `battery is not None and last_seen is not None and now - last_seen <= stale_after_s` (default 3600). Worked example: last seen at t=1000 → online at t=4600, offline at t=4601.
- A device missing from a poll (unpaired, or its value is gone) is published `offline`. Its retained state and discovery stay; removal is out of scope.
- The availability topic is published only when its value changes, and on every (re)connect.

### F4. Publish on change plus heartbeat, cheap on battery power (P5)
- Each poll publishes a device's state topic iff its tuple `(battery, connected, source, name)` differs from the last published tuple, **or** `now - last_published >= heartbeat_s` (default 900). Worked example: published at t=0 → unchanged at t=899 means no publish; at t=900 it publishes.
- The poll interval is `poll_s` (default 60). It is `poll_s_on_battery` (default 300) when `on_battery_power()` is True. `GetSystemPowerStatus.ACLineStatus` 0 = battery; 1 or 255 (unknown) = AC. Both the clock and the power function are injected into the run loop for tests.
- On every MQTT connect (the first one and every reconnect, from `on_connect` with reason code success), and on receiving the payload `online` on `homeassistant/status` (it subscribes to that topic), the agent republishes in this order: agent `online`, then every known device's discovery configs, then availability, then state. The heartbeat timer resets.
- `--once`: one poll, publish everything (discovery, availability, state), then disconnect cleanly. Before disconnecting it waits for QoS 1 publishes (`wait_for_publish` with a 10 s timeout), and it does **not** publish `offline` (the LWT handles crashes; a clean `run` shutdown on Ctrl+C publishes `offline`).
- `--dry-run` (with `publish` and `run`): instead of connecting, it prints one JSON object per line `{"topic":..., "payload":..., "retain":..., "qos":...}` for each publish it would make, and with `run` it stops after `--polls N`. This is what lets a tester see the output without a broker.

### F5. Configuration
- `--config PATH` loads TOML (default `%APPDATA%\btbattery\config.toml` if it exists). Keys: `[mqtt] host, port (1883), username, client_id, tls (false)` and `[agent] node_id, base_topic, poll_s, poll_s_on_battery, heartbeat_s, stale_after_s, discovery_prefix ("homeassistant")`. CLI flags `--host --port --username --node-id --base-topic` override the file.
- The password is read only from the env var `BTBATTERY_MQTT_PASSWORD`, never from the TOML file or argv. A `password` key in TOML is a config error: exit 2 with a message naming the env var.
- Unknown keys cause a config error (exit 2) that names the key. `poll_s`, `heartbeat_s` and `stale_after_s` must be integers ≥ 1 (exit 2 otherwise).
- `publish`/`run` without `--dry-run` and without a host exit 2 with `--host is required`.

## Acceptance criteria

Run every criterion from the project folder after `python -m pip install -e ".[dev]"`. None needs a broker or a particular Bluetooth device.

1. `python -m ruff check .` exits 0 and `python -m compileall -q src` exits 0.
2. `python -m pytest -q` exits 0, with no test skipped on this PC except those marked with a reason that names a missing broker (and there should be none).
3. `btbattery --help` and `python -m btbattery --help` exit 0 and list the subcommands `list`, `publish`, `run`.
4. `btbattery list --json` on this PC exits 0 and prints a JSON array. Each element has exactly the keys `address, name, battery, source, connected`, `address` matches `^[0-9a-f]{12}$`, `battery` is an int in 0..100, `source` is `pnp` or `pnp_alt`, and no address appears twice. (Today that should be 3 entries, including one `f46ad7328a72` for both Xbox devnodes. Don't assert that count: devices come and go.)
5. `btbattery list --json` runs with `python -W error::DeprecationWarning -m btbattery list --json` without error (proves the non-deprecated overload, fact 2).
6. Unit tests for `address_from_instance_id` cover all three fact-5 examples exactly, plus a non-matching ID (`USB\VID_303A&PID_1001\28:84:85:78:56:E4` → `None`), and are case-insensitive.
7. Unit tests for `merge_readings` cover: the Xbox two-node example → 1 device, 100, `pnp`; (pnp 40, pnp 55, pnp_alt 90) → 40/`pnp`; (pnp_alt 70) → 70/`pnp_alt`; a value of 101 and a `None` value are ignored; name fallback to `AA:BB:CC:DD:EE:FF` when there is no name.
8. A unit test for the unboxing helper in `reader_winrt.py` uses a fake boxed object (`.as_()` returning an object with `.type` and `.get_uint8()`). It covers type 1 → int, `None` → None, and a non-integer type → None. It runs on any OS (the helper takes the `IPropertyValue` class as a parameter or imports it lazily).
9. A live test `tests/test_reader_live.py`, skipped only when `sys.platform != "win32"` or `winrt` cannot be imported, calls the real reader and asserts the same shape rules as criterion 4. It must pass on this PC without asserting a device count.
10. `ha.py` tests: for node `desktop_o48cooh` and address `d0491656cd69`, the battery config topic is exactly `homeassistant/sensor/btbattery_desktop_o48cooh_d0491656cd69/battery/config`, and the payload has every key listed in F2 with `device.connections == [["bluetooth","d0:49:16:56:cd:69"]]` and `availability_mode == "all"`. Renaming the device changes neither topic nor `unique_id`. Node-ID sanitising: `DESKTOP-O48COOH` → `desktop_o48cooh`.
11. Freshness edge tests (F3) with an injected clock: last seen at 1000, `stale_after_s` 3600 → online at 4600, offline at 4601. A first poll that is disconnected → offline (`last_seen` None). A value change while disconnected sets `last_seen`. A device that disappears → `offline` published.
12. Heartbeat edge tests (F4): published at 0 and unchanged → no publish at 899, publish at 900. Any change in battery, connected, source or name → immediate publish.
13. The power interval test: with an injected `on_battery_power` returning True, the run loop asks the clock or sleeper for 300 s; with False, 60 s. The ACLineStatus mapping (0 → battery, 1 → AC, 255 → AC) is tested on a pure function.
14. Publisher tests with a `FakeMqttClient`. `will_set` is called with `({base}/{node}/status, "offline", qos=1, retain=True)` **before** `connect`. On connect it republishes in the F4 order. Receiving `online` on `homeassistant/status` republishes all discovery again. Receiving anything else (`offline`) republishes nothing. All discovery, availability and state publishes have `retain=True`.
15. **Mock-drift guard:** a test asserts that every method `FakeMqttClient` implements exists on `paho.mqtt.client.Client`, and that the parameter names of `publish`, `will_set`, `subscribe`, `connect` and `username_pw_set` on the fake are a subset of paho's (via `inspect.signature`). Another test builds the real paho `Client` through the same factory function the CLI uses (`CallbackAPIVersion.VERSION2`), without connecting.
16. **Model-based test** (skill `model-based-state-testing`): a Hypothesis `RuleBasedStateMachine` (at least 200 examples × 30 steps by default) with rules: poll with a random device set (appear, vanish, value change 0–100, connect or disconnect, rename), advance the clock 0–5000 s, broker disconnect plus reconnect, HA birth `online`. After every step these invariants hold:
    - (a) No state is published for an address whose discovery configs have not been published since the last (re)connect.
    - (b) The latest published availability for each address equals the F3 rule evaluated at that moment.
    - (c) No unchanged device goes longer than `heartbeat_s` plus one poll interval without a state publish while connected to the broker.
    - (d) Every published state payload parses as JSON with the F2 keys.
    - (e) No topic contains a device's friendly name.
17. `btbattery publish --dry-run --fake-devices tests/fixtures/three_devices.json --node-id testpc` exits 0 and prints JSON lines. These include, for each fixture device, a battery config, a connected config, an availability topic and a state topic, all with `"retain": true`, plus `btbattery/testpc/status` `online`. Discovery lines come before that device's state line.
18. `btbattery run --dry-run --fake-devices tests/fixtures/three_devices.json --polls 3 --poll-s 1` exits 0 within 10 s. The second and third polls print no state lines for unchanged devices (change-only rule).
19. Config tests: a TOML file with `password = "x"` → exit 2, and the message contains `BTBATTERY_MQTT_PASSWORD`; an unknown key `foo` → exit 2 and names `foo`; `poll_s = 0` → exit 2; CLI `--host` overrides the TOML `host`. `btbattery publish --fake-devices tests/fixtures/three_devices.json` with no host and no `--dry-run` → exit 2 with `--host is required`.
20. No module other than `reader_winrt.py` and `power.py` imports `winrt` or `ctypes.windll`. A test greps `src/btbattery/*.py` to assert this.
21. README.md has: what it does; install; the `list`, `publish --once` and `run` usage; how to register a logon Scheduled Task (`schtasks /Create /SC ONLOGON ...` or the PowerShell equivalent, no admin); the topic table; an example HA automation for "battery below 20%" (alerts live in HA, P7); "Not supported: 2.4 GHz receivers (Logitech Unifying/Bolt, Razer…), see BatteryHub"; and a credits/clean-room note naming the GPL projects as inspiration only.

## Check on real devices (does not block the build)

These need a broker and devices in particular states, so the build can't prove them. They are recorded for whoever runs it next:

- Point `run` at a real Mosquitto/HA broker. In HA, check that MX Master 3S, MX Keys Mac and the Xbox controller each show up as one device with Battery and Connected entities.
- Turn on a mouse that was off. Check that `IsConnected` turns True (never seen True on 2026-12-21 because all devices were off or away), availability goes `online`, and the battery updates.
- Sleep the PC. Check that HA shows the agent offline through the LWT, and that the agent republishes after wake.
- Check that a classic headset with an HFP battery report (BTHENUM) is read through `pnp`, and whether any device needs `pnp_alt`.
- Measure CPU and RAM of `run` over an hour (target: unnoticeable; each read takes about 0.03 s).

## Out of scope (reviewer: don't ask for these)

- 2.4 GHz vendor receivers and vendor HID protocols (Logitech HID++, Razer, etc.).
- Direct GATT 0x2A19 subscription or reads (the staleness fix from BleBatterySubscribe), and `DeviceWatcher` events. v1 polls, because each poll costs about 0.03 s.
- Tray icon, any GUI, notifications or toasts. Alerts belong in HA automations.
- Windows Service mode, installer/MSI, PyInstaller exe, code signing.
- Removing HA devices when a device is unpaired (it is only marked offline).
- History or time-to-empty estimates.
- MQTT TLS beyond passing `tls = true` to `tls_set()` with system CAs. No client certificates.
- macOS or Linux readers.
- A real broker in tests or in CI.

## Builder task list

1. Create the project skeleton by hand, modelled on `D:\factory\templates\cli-python` (pyproject with hatchling, src layout, `.gitignore`, `AGENTS.md`), with the dependencies listed under "Stack". Write `.factory/project.json` with the install, build, test and run commands above. Don't copy the template's `.github/workflows`.
2. Write `model.py` and `parse.py` with their tests (AC 6, 7), using the exact instance IDs from fact 5.
3. Write `reader_winrt.py` (the two queries from facts 2 and 6, the unboxing helper) and `reader_fake.py`, plus the unboxing test and the live test (AC 4, 5, 8, 9). Check `btbattery list --json` by hand on this PC.
4. Write `ha.py` (topics and payloads) and `state.py` (`Tracker` with an injected clock) with their edge tests (AC 10–12).
5. Write `publisher.py` with the paho client factory, plus `FakeMqttClient`, the drift guard and the reconnect/birth tests (AC 14, 15).
6. Write `power.py`, `config.py` and `cli.py` (`list`/`publish`/`run`, `--dry-run`, `--fake-devices`, `--once`, `--polls`), the fixture `tests/fixtures/three_devices.json`, and the CLI tests (AC 3, 13, 17–20).
7. Write the Hypothesis state machine (AC 16). Shrink any failure to its shortest sequence and fix the code, not the invariant.
8. Write the README (AC 21). Run the full install, build and test commands. Make sure `git status --short` shows only files inside this project folder.
