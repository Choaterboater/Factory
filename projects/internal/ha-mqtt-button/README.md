# ha-mqtt-button

**Home Assistant button and temperature sensor over MQTT on an ESP32-S3.** The BOOT button publishes a
press event and the chip's internal temperature sensor publishes a reading every 30 seconds. The device
announces itself with MQTT discovery, so it appears in Home Assistant without YAML. Wi-Fi and broker
settings come from menuconfig options and are never committed. Topic and discovery-payload building live
in `core/` with host tests.

Customer: **internal** · Template: `firmware-esp32` (ESP32-S3-DevKitC-1, PlatformIO + ESP-IDF 6.1.1)

**Status: builds and passes the PC tests; not yet seen on a board.** Nobody has flashed it, joined it to
Wi-Fi or watched it in Home Assistant yet. See [Check on the board](#check-on-the-board).

## Commands

Run from this folder. On Windows run `pio` from **PowerShell** (ESP-IDF refuses MSYS/Git Bash), and if
your home folder is a git repository set `$env:GIT_CEILING_DIRECTORIES='C:/Users/<you>'` first.

| Task | Command |
|------|---------|
| Install packages | `pio pkg install` |
| Build | `pio run` (the first build downloads `espressif/mqtt` into `managed_components/`) |
| Settings | `pio run -t menuconfig` |
| PC tests | `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` |
| Flash and watch the log | `pio run -t upload -t monitor` (USB port marked **UART**) |

The PC tests need CMake and a C compiler (MSVC, gcc or clang), not the board. `ctest` runs four tests:

| ctest | File | Checks |
|-------|------|--------|
| `core` | `host/test_core.c` | LED heartbeat, scaling, link colour |
| `ha` | `host/test_ha.c` | topics, payloads, HA birth match, debounce, temperature, period |
| `accept` | `host/test_accept.c` | the same criteria written independently from SPEC.md: discovery JSON read from SPEC.md and compared byte for byte, buffer-length sweeps with overrun canaries, debounce against a reference model (12 000 random sequences), temperature formatting sweep |
| `layout` | `host/check_layout.cmake` | no IDF headers in `core/`, component list, Kconfig defaults, `.gitignore` covers `sdkconfig.esp32s3`, and the README content below |

`ctest -V` prints one `PASS`/`FAIL` line per check; each `test_NN_*` name is the SPEC.md acceptance
criterion it checks. The `layout` test reads this README, so keep the topic table, the status line,
B1–B7 and the `mosquitto_sub` command when editing it.

## Set Wi-Fi and broker (menuconfig)

1. `pio run -t menuconfig`
2. Open **ha-mqtt-button** and fill in:
   - **Wi-Fi SSID** and **Wi-Fi password** (2.4 GHz network)
   - **MQTT broker URI**, default `mqtt://homeassistant.local:1883` (plain MQTT; no TLS)
   - **MQTT username** / **MQTT password** (leave empty for an anonymous broker)
   - **Home Assistant discovery prefix**, default `homeassistant`
3. Save (`S`) and quit (`Q`), then `pio run -t upload -t monitor`.

The values are saved in `sdkconfig.esp32s3`, which `.gitignore` excludes. `sdkconfig.defaults` holds
only empty placeholders. Do not copy real values into it.

## What it publishes

The node id is `habutton_` plus the Wi-Fi MAC in lowercase hex. For MAC `24:6F:28:AB:CD:EF` and the
default prefix:

| Kind | Topic | Retained | QoS |
|------|-------|----------|-----|
| Availability (LWT `offline`, `online` on connect) | `habutton_246f28abcdef/availability` | yes | 1 |
| Button event state, payload `{"event_type":"press"}` | `habutton_246f28abcdef/button/event` | no | 1 |
| Temperature state, e.g. `41.3` | `habutton_246f28abcdef/temperature/state` | yes | 1 |
| Event discovery config | `homeassistant/event/habutton_246f28abcdef/button/config` | yes | 1 |
| Sensor discovery config | `homeassistant/sensor/habutton_246f28abcdef/temperature/config` | yes | 1 |
| HA birth message (subscribed) | `homeassistant/status` | — | 1 |

Watch it from any machine with the Mosquitto clients:

```sh
mosquitto_sub -h <broker> -u <user> -P <password> -v -t 'homeassistant/#' -t 'habutton_+/#'
```

(Drop `-u`/`-P` for an anonymous broker.)

On each MQTT connect, and each time Home Assistant publishes `online` on `homeassistant/status` (after
an HA restart), the board republishes both discovery configs, `online` and a fresh temperature. Then it
publishes the temperature every 30 s. A reading the client refuses is retried on the next 10 ms loop
instead of waiting another 30 s. A BOOT press made while MQTT is down is dropped and logged, because a
press delivered minutes later would fire automations at the wrong time.

The LED pulses a heartbeat in the link colour: **red** no Wi-Fi (or no SSID set), **amber** Wi-Fi but
no MQTT, **green** both.

### Why an event entity and classic discovery

- **Event, not `button.mqtt`.** An MQTT `button` in HA is a button *in HA* that sends a command *to* a
  device. A press that comes *from* the device is an [MQTT event](https://www.home-assistant.io/integrations/event.mqtt)
  entity with `event_types: ["press"]`; automations trigger on it directly. The event state is **not
  retained**, so HA never replays an old press after a restart.
- **Classic one-topic-per-entity discovery**, not the newer single-payload device (`cmps`) form. It
  works with every HA version that has MQTT event entities, each entity can be removed on its own, and
  it is what most forum answers show. Configs are retained and both entities share a `device` block, so
  they appear together as **ESP32-S3 Button**.
- **Availability by design.** A retained LWT `offline`, a retained `online` on every connect and a
  republish on HA's birth message stop the most common complaint, entities stuck "unavailable" after
  HA or the broker restarts.

### About the temperature

The reading is the chip's **die temperature** from the internal sensor (range −10…80 °C), not room
temperature. It runs several degrees above ambient and rises with Wi-Fi activity. Espressif says the
sensor is for measuring the chip's own temperature changes, not the environment:
[ESP32-S3 temperature sensor](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/api-reference/peripherals/temp_sensor.html).
It appears in HA as the diagnostic sensor **Chip temperature**, one decimal place.

## Check on the board

Nothing below has been done yet. Whoever flashes it with a broker and HA available should write the
results, with a date, in `hardware/WIRING.md`.

- **B1.** With menuconfig filled in, the log shows Wi-Fi up, MQTT connected, and the LED goes red →
  amber → green.
- **B2.** The device "ESP32-S3 Button" appears under MQTT in HA with a Button event and a Chip
  temperature entity, with no YAML.
- **B3.** A BOOT press logs one event in HA; holding it gives one; quick presses each give one.
- **B4.** Chip temperature updates about every 30 s and reads plausibly (above room temperature).
- **B5.** Restart HA: entities come back available without rebooting the board. Restart the broker:
  the board reconnects and republishes.
- **B6.** Pull the board's power: HA marks both entities unavailable (LWT) within the broker keepalive
  time.
- **B7.** No "press" is replayed in HA after an HA restart (event not retained).

Also worth a look on the board: `pio run` warns "Flash memory size mismatch: expected 8MB, found 2MB"
(the scaffold's sdkconfig uses a 2 MB layout; the 568 KB image fits its 1 MB app partition either way).
If a press lands in the instant between the "is MQTT up" check and a disconnect, the MQTT client's
outbox may send it after reconnecting; this race has not been observed.

## Test and review results

From `TESTS.md` and `REVIEW.md` (both PASS, 2026-12-18), checked again when this README was written:

- `pio run` succeeds: `firmware.bin` about 568 KB, RAM 6.8 %, flash 6.8 %.
- The PC tests pass 4/4 from a clean `host/build`, with no compiler warnings at `/W4`. All 33 SPEC.md
  acceptance criteria pass; the board checks B1–B7 are still open.
- 13 deliberately planted bugs in `core/` (uppercase MAC, debounce off by one, buffer overrun by one,
  wrong rounding of negatives, `-0.0`, and so on) were all caught by at least one test.
- The review read the firmware in `src/` against the spec (retain flags, QoS, LWT, HA-restart
  republish, debounce wiring, retry of a refused temperature publish, atomics shared between tasks) and
  found no bugs.

Known limits the review noted, none fixed in this version:

- **Invalid discovery prefix.** If the menuconfig prefix is not 1–32 of `A-Z a-z 0-9 _ -`, the board
  logs an error and uses `homeassistant` instead of refusing to start.
- **Wrong Wi-Fi password** makes it retry straight away with no backoff, which floods the log.
- **DHCP loss without a disconnect** (`IP_EVENT_STA_LOST_IP`) does not clear the Wi-Fi flag, so the LED
  may stay amber or green with no IP. Rare.
- **Slow link.** A QoS 1 publish blocks the 10 ms loop while it writes to the socket, so a press can be
  reported late (not lost, because the debounce is time-based).
- **Retained `homeassistant/status`.** If the broker keeps HA's `online` retained, every connect
  announces twice. Harmless: all announce messages are retained and identical.

## Layout

```
core/       logic with no ESP-IDF headers, builds on the PC and the board
  ha_mqtt   node id, topics, discovery payloads, HA birth match, temperature rounding/format
  ha_timing BOOT debounce (30 ms) and the 30 s publish period, wrap-safe
  app_core  LED heartbeat, scaling, link colour
host/       PC tests (CMake + CTest): test_core.c, test_ha.c, test_accept.c, check_layout.cmake
src/        ESP-IDF app: main.c (10 ms loop), wifi.c, mqtt_link.c, button.c, tsens.c, led.c,
            board.h (every pin), Kconfig.projbuild (settings), idf_component.yml (espressif/mqtt)
hardware/   WIRING.md: pins and what has been checked on a board
```

## Out of scope

TLS, provisioning (BLE/SoftAP), OTA, settings in NVS, room-temperature sensors or calibration,
long/double press, queueing presses made offline, and commands from HA to the device.
