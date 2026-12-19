# SPEC: ha-mqtt-button

Owner of the build: **Volt** (firmware). Planned by Atlas, 2026-12-18. Based on `RESEARCH.md`; each
feature says which finding shaped it.

## What it is and who it is for

Firmware for an ESP32-S3-DevKitC-1 that shows up in Home Assistant (HA) on its own, with no YAML. The
onboard BOOT button becomes an HA **event** entity that fires `press`, and the chip's internal
temperature sensor becomes a **"Chip temperature"** diagnostic sensor that reports every 30 s. Wi-Fi and
MQTT broker settings come from `menuconfig` and never enter git. It is for HA users who write their own
ESP-IDF firmware instead of ESPHome, and for the factory as a reusable, tested Wi-Fi + MQTT + discovery
skeleton. All topic names, JSON payloads, debounce and timing live in `core/` and are proved by PC tests.

## Language, framework, how it runs

- C99, PlatformIO + ESP-IDF 6.1.1 (installed locally), board `esp32-s3-devkitc-1`. Built on the existing
  `firmware-esp32` scaffold: keep `led.c`, the heartbeat code and its tests.
- MQTT client: `espressif/mqtt: "^1.0.0"` from the component registry via a new `src/idf_component.yml`
  (it is **not** inside IDF 6.1.1; RESEARCH "Facts from the local framework").
- Temperature: `esp_driver_tsens`, `driver/temperature_sensor.h`, range **−10…80 °C**.
- Commands (from this folder; on Windows run `pio` from **PowerShell** with
  `$env:GIT_CEILING_DIRECTORIES='C:/Users/choat'`):
  - Build: `pio run`
  - PC tests: `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`
  - Flash (a person with the board): `pio run -t upload -t monitor`

## Fixed names (all builders and tests use exactly these)

Node id = `habutton_` + the Wi-Fi STA MAC as 12 lowercase hex digits. Discovery prefix `P` comes from
Kconfig (default `homeassistant`). With MAC `24:6F:28:AB:CD:EF` and `P = homeassistant`:

| Kind | Topic | Retained | QoS |
|------|-------|----------|-----|
| Availability (LWT `offline`, `online` on connect) | `habutton_246f28abcdef/availability` | yes | 1 |
| Button event state | `habutton_246f28abcdef/button/event` | **no** | 1 |
| Temperature state | `habutton_246f28abcdef/temperature/state` | yes | 1 |
| Event discovery config | `homeassistant/event/habutton_246f28abcdef/button/config` | yes | 1 |
| Sensor discovery config | `homeassistant/sensor/habutton_246f28abcdef/temperature/config` | yes | 1 |
| HA birth message (subscribe) | `homeassistant/status` | — | 1 |

Button event payload: `{"event_type":"press"}`. Temperature payload: the number only, one decimal, e.g.
`21.3`, `-0.5`, `0.0` (never `-0.0`).

Event config, exact bytes (one line, no spaces):

```
{"name":"Button","unique_id":"habutton_246f28abcdef_button","device_class":"button","event_types":["press"],"state_topic":"habutton_246f28abcdef/button/event","availability_topic":"habutton_246f28abcdef/availability","device":{"identifiers":["habutton_246f28abcdef"],"name":"ESP32-S3 Button","manufacturer":"Espressif","model":"ESP32-S3-DevKitC-1","sw_version":"0.1.0"}}
```

Sensor config, exact bytes (`°` is UTF-8 `0xC2 0xB0`):

```
{"name":"Chip temperature","unique_id":"habutton_246f28abcdef_temperature","device_class":"temperature","state_class":"measurement","unit_of_measurement":"°C","suggested_display_precision":1,"entity_category":"diagnostic","state_topic":"habutton_246f28abcdef/temperature/state","availability_topic":"habutton_246f28abcdef/availability","device":{"identifiers":["habutton_246f28abcdef"],"name":"ESP32-S3 Button","manufacturer":"Espressif","model":"ESP32-S3-DevKitC-1","sw_version":"0.1.0"}}
```

Builder trap: in a C test string write the degree sign as `"\xC2\xB0" "C"` (split literal). `"\xC2\xB0C"`
is parsed as the hex escape `\xB0C` and is wrong.

## Features

1. **Ids and topics in `core/`** (RESEARCH rec. 2, 4). `core/include/ha_mqtt.h`, `core/src/ha_mqtt.c`:
   `ha_ids_init(ha_ids_t *ids, const uint8_t mac[6], const char *prefix)` stores the node id and prefix
   (prefix 1–32 chars of `[A-Za-z0-9_-]`, else returns an error). `ha_topic(const ha_ids_t*, ha_topic_t
   kind, char *buf, size_t len)` writes one of the six topics above. Every builder returns the byte count
   written (excluding NUL) or `-1` if `len` is too small, and never writes past `buf[len-1]`.
2. **Discovery payloads and availability by design** (RESEARCH pain point 1, rec. 1, 3, 5).
   `ha_config_event(...)` and `ha_config_temperature(...)` (args: ids, sw_version, buf, len) produce the
   exact JSON above; `HA_EVENT_PRESS_PAYLOAD` is the press payload. Classic one-topic-per-entity
   discovery, **not** the `cmps` device form; event entity, **not** `button.mqtt`. On the board: configs
   and temperature retained, LWT `offline` retained, `online` retained on every connect.
3. **HA restart recovery** (RESEARCH pain point 1). `ha_is_ha_online(const ha_ids_t*, const char *topic,
   int topic_len, const char *data, int data_len)` returns true only when the topic equals `P/status` and
   the data equals `online`; both inputs are **not** NUL-terminated (that is how esp-mqtt delivers them).
   On true, firmware republishes both configs, `online` and the latest temperature.
4. **BOOT button → press event** (RESEARCH rec. 1). `core/include/ha_timing.h`, `core/src/ha_timing.c`:
   debouncer `btn_init(btn_t*, uint32_t now_ms, bool raw_pressed)` and `bool btn_update(btn_t*, uint32_t
   now_ms, bool raw_pressed)`, which returns true exactly once per debounced released→pressed change.
   Rule (`BTN_DEBOUNCE_MS 30`): when `raw` differs from the candidate, the candidate becomes `raw` and
   `since = now`; otherwise, if candidate ≠ stable and `(uint32_t)(now − since) ≥ 30`, stable becomes the
   candidate and a press is reported if it is now pressed. `btn_init` sets stable = candidate = raw, so a
   button held at boot gives no press. Firmware samples GPIO0 every 10 ms (input, pull-up, active low,
   never driven). A press while MQTT is disconnected is dropped and logged (a late press would fire
   automations at the wrong time).
5. **Chip temperature every 30 s** (RESEARCH pain point 4, rec. 4). `int32_t ha_round_deci(float c)`
   rounds to tenths, half away from zero. `ha_format_temp(int32_t deci, char *buf, size_t len)` formats
   one decimal. Period: `ha_period_t` with `ha_period_init(p, now)`, `bool ha_period_due(const p, now)` =
   `(uint32_t)(now − last) ≥ 30000`, and `ha_period_done(p, now)` sets `last = now`. Firmware calls
   `done` **only** when the publish was accepted (`msg_id ≥ 0`), so a refused publish is retried on the
   next loop. It also publishes once immediately on each MQTT connect.
6. **Settings from menuconfig, status on the LED** (RESEARCH "Facts", rec. 6). `src/Kconfig.projbuild`
   menu "ha-mqtt-button": `HAMB_WIFI_SSID`, `HAMB_WIFI_PASSWORD`, `HAMB_BROKER_URI` (default
   `mqtt://homeassistant.local:1883`), `HAMB_BROKER_USERNAME`, `HAMB_BROKER_PASSWORD`,
   `HAMB_DISCOVERY_PREFIX` (default `homeassistant`); string defaults empty except those two. Wi-Fi STA
   reconnects on disconnect. LED: `app_rgb_t app_link_colour(bool wifi_up, bool mqtt_up)` in
   `app_core` gives red `{40,0,0}` (no Wi-Fi), amber `{40,20,0}` (Wi-Fi, no MQTT), green `{0,40,12}`
   (both), shown through the existing heartbeat.

## Acceptance criteria

All are checked on this PC with the project's own commands. "Test X" means a named check in the PC
tests that a tester can find by reading `host/`.

Build and layout
1. `pio run` (PowerShell, `GIT_CEILING_DIRECTORIES` set) ends with `SUCCESS` and produces
   `.pio/build/esp32s3/firmware.bin`.
2. The PC test command exits 0, and `ctest` lists at least two tests: the existing `core` and a new one
   for `ha_mqtt`/`ha_timing` (e.g. `ha`).
3. `core/` includes no ESP-IDF or FreeRTOS headers: `grep -rE "esp_|freertos|driver/" core/` finds no
   `#include` lines.
4. `src/idf_component.yml` lists `espressif/mqtt`; `src/CMakeLists.txt` lists every new `.c` file and
   requires `mqtt`, `esp_driver_tsens`, `esp_driver_gpio`, `esp_wifi`, `esp_netif`, `esp_event`,
   `nvs_flash`.
5. Only current driver APIs: `grep -rE "driver/rmt\.h|driver/temp_sensor\.h|esp_adc_cal" src/` finds
   nothing.

Secrets
6. `src/Kconfig.projbuild` defines the six `HAMB_*` options of feature 6; SSID, Wi-Fi password and both
   broker credentials default to `""`.
7. `sdkconfig.defaults` contains no SSID, password or broker credential values other than empty
   placeholders, and `git check-ignore sdkconfig.esp32s3` prints the file name (it is ignored).

Pins
8. `src/board.h` defines `BOARD_BOOT_BUTTON_GPIO 0` with a comment that it is a strapping pin read only
   as an input; `hardware/WIRING.md` has a matching row saying it is onboard and needs no wiring.

Ids and topics (feature 1)
9. MAC `24:6F:28:AB:CD:EF`, prefix `homeassistant`: all six topics equal the table above byte for byte,
   and each return value equals its `strlen`.
10. MAC `00:01:02:0A:B0:FF` gives node id `habutton_0001020ab0ff` (leading zeros kept, lowercase).
11. Prefix `ha` gives `ha/event/habutton_246f28abcdef/button/config` and `ha/status`.
12. `ha_ids_init` rejects an empty prefix, a 33-character prefix, and `home assistant` (space); it
    accepts a 32-character prefix.
13. Buffer limits, for every topic and payload builder: with `len = strlen(expected)` it returns `-1`;
    with `len = strlen(expected) + 1` it returns `strlen(expected)` and matches. A canary byte placed at
    `buf[len]` is unchanged after both calls.

Payloads (feature 2)
14. `ha_config_event` output equals the event config above byte for byte (sw_version `"0.1.0"`).
15. `ha_config_temperature` output equals the sensor config above byte for byte, and contains the bytes
    `0xC2 0xB0 0x43` (`°C`).
16. `HA_EVENT_PRESS_PAYLOAD` is exactly `{"event_type":"press"}`.
17. Both configs fit in `HA_PAYLOAD_MAX` (defined in `ha_mqtt.h`, ≤ 768), and every topic fits in
    `HA_TOPIC_MAX` (≤ 128) for a 32-character prefix.

HA restart recovery (feature 3)
18. `ha_is_ha_online` is true for topic `homeassistant/status` + data `online`, given as buffers with no
    NUL and trailing garbage after the stated lengths.
19. It is false for data `offline`, for `onlin` (length 5), for `online!` (length 7), for topic
    `homeassistant/statusx`, for `homeassistant/statu`, and for topic `ha/status` when the prefix is
    `homeassistant`.

Button debounce (feature 4), samples every 10 ms unless stated
20. `btn_init(0, released)`; raw pressed from t=100 on: `btn_update` returns false at 100, 110, 120 and
    true at 130; then false on every sample to t=5000 (held 5 s gives one press).
21. Bounce: pressed at 100, released at 110, pressed from 120 on: the only true is at t=150.
22. Glitch: pressed at 100 and 110, released from 120 on: no true at any sample to t=1000.
23. Release then press again: pressed 100–490, released 500–790, pressed from 800: true at 130 and at
    830 only (release reports nothing).
24. `btn_init(0, pressed)` with raw held pressed to t=1000: no true.
25. Wraparound: `btn_init(4294967270, released)`; pressed at 4294967280, 4294967290, then (wrapped) 4
    and 14: true only at 14.
26. Randomised: 10 000 random raw sequences (seeded, so repeatable) sampled every 10 ms. Invariants
    checked after every step: a true is returned only when the last 4 samples (t−30…t) were all
    pressed; two trues are always separated by at least one run of ≥ 4 released samples; and whenever
    raw has been pressed for 4 consecutive samples, the stable state is pressed by that 4th sample.
    (Hand check: raw settles at t0 → candidate set at t0 → stable at t0+30, the 4th sample.)

Temperature (feature 5)
27. `ha_round_deci`: 21.26 → 213, −3.04 → −30, −0.04 → 0, −0.06 → −1, 80.0 → 800, −10.0 → −100.
28. `ha_format_temp`: 213 → `21.3`, −30 → `-3.0`, −5 → `-0.5`, 0 → `0.0`, 1234 → `123.4`, −100 →
    `-10.0`, 5 → `0.5`.
29. Period: init at 0; due false at 29999, true at 30000; after `done(30000)` false at 59999, true at
    60000.
30. Refused publish: at 30000 due is true; without calling `done`, due is still true at 30010 and 31000;
    after `done(31000)` it is false at 60999 and true at 61000.
31. Wraparound: init at 4294967000; due false at 29703, true at 29704.

LED (feature 6)
32. `app_link_colour` returns `{40,0,0}` for (no Wi-Fi, no MQTT) and for (no Wi-Fi, MQTT), `{40,20,0}`
    for (Wi-Fi, no MQTT) and `{0,40,12}` for (Wi-Fi, MQTT). The existing heartbeat and scale tests still
    pass unchanged.

Docs
33. `README.md` has the full one-paragraph description (the scaffold's sentence is cut off at "The"), the
    menuconfig steps, the topic table, why it uses an event entity and classic discovery, a note that the
    reading is die temperature and runs above room temperature (Espressif link), the line "builds and
    passes the PC tests; not yet seen on a board", the "Check on the board" list below, and a
    `mosquitto_sub -v -t 'homeassistant/#' -t 'habutton_+/#'` command.

## Check on the board (does not block the build)

For whoever flashes it with a broker and HA available. Record results with a date in
`hardware/WIRING.md`.

- B1. With menuconfig filled in, the log shows Wi-Fi up, MQTT connected, and the LED goes red → amber →
  green.
- B2. The device "ESP32-S3 Button" appears under MQTT in HA with a Button event and Chip temperature
  entity, with no YAML.
- B3. A BOOT press logs one event in HA; holding it gives one; quick presses each give one.
- B4. Chip temperature updates about every 30 s and reads plausibly (above room temperature).
- B5. Restart HA: entities come back available without rebooting the board. Restart the broker: the
  board reconnects and republishes.
- B6. Pull the board's power: HA marks both entities unavailable (LWT) within the broker keepalive time.
- B7. No "press" is replayed in HA after an HA restart (event not retained).

## Out of scope

- TLS (`mqtts://`), certificates, BLE/SoftAP provisioning, captive portal, OTA, NVS-stored settings.
- External or room temperature sensors; calibration of the die reading.
- `device_automation` triggers, the `cmps` device-discovery form, `button.mqtt`.
- Long-press, double-press or other event types; queueing presses made while offline.
- Commands from HA to the device (no subscriptions other than `P/status`).
- Proof that anything works on a real board, Wi-Fi network or HA instance (see the list above).
- CI changes beyond what the scaffold already has.

## Task list for the builder (Volt)

1. Add `core/include/ha_mqtt.h` + `core/src/ha_mqtt.c` (ids, topics, configs, press payload, status
   match, temperature round/format) and `core/include/ha_timing.h` + `core/src/ha_timing.c` (debouncer,
   period). Add `app_link_colour` to `app_core`.
2. Add `host/test_ha.c` with criteria 9–31 (named test functions), register it in
   `host/CMakeLists.txt` as a second test; add criterion 32 to `host/test_core.c`. Run the PC tests.
3. Add `src/Kconfig.projbuild`, `src/idf_component.yml` (`espressif/mqtt: "^1.0.0"`), and
   `BOARD_BOOT_BUTTON_GPIO` in `board.h` + `WIRING.md` row.
4. Add small drivers: `src/wifi.c` (STA, reconnect, up/down flag), `src/button.c` (GPIO0 input pull-up,
   raw read), `src/tsens.c` (install −10…80, enable, read °C), `src/mqtt_link.c` (client with LWT,
   connect handler publishing configs/online/temp and subscribing `P/status`, data handler using
   `ha_is_ha_online`). Wire them in `main.c` with a 10 ms loop. Update `src/CMakeLists.txt`.
5. `pio run` from PowerShell until `SUCCESS`; rerun the PC tests.
6. Rewrite `README.md` per criterion 33. Say "builds and passes the PC tests", nothing more.
