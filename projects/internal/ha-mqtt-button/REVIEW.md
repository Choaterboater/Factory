PASS

# REVIEW: ha-mqtt-button

Reviewer: Sentinel, 2026-12-18. Checked against `SPEC.md` features 1–6 and acceptance criteria 1–33. I did
not change any code.

## What I ran

- PC tests (clean `host/build`): `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`
  → **4/4 passed** (`core`, `ha`, `accept`, `layout`).
- `pio run` from PowerShell with `GIT_CEILING_DIRECTORIES=C:/Users/choat` → `[SUCCESS]`,
  `.pio/build/esp32s3/firmware.bin` exists (RAM 6.8 %, flash 6.8 %).
- `git check-ignore` covers `sdkconfig.esp32s3`, `managed_components/`, `.pio/` and `host/build/`.

That means it builds and passes the PC tests. Nobody has run it on a board; B1–B7 in the README are still open.

`TESTS.md` (PASS) already covers criteria 1–33, with a planted-bug run and a test that reads the
discovery JSON straight from SPEC.md. So I spent this review on the firmware in `src/` against the
feature text. The PC tests can't reach that code.

## Spec against code

- **Feature 1/2, core** (`core/src/ha_mqtt.c`): every builder goes through `fit()` (line 7), which turns an
  `snprintf` truncation into `-1`, so nothing is written past `buf[len-1]`. Prefix validation is at line 12,
  the degree sign is split correctly at line 73, and both configs follow the spec field order.
- **Retain/QoS on the board**: LWT `offline`, QoS 1, retained (`src/mqtt_link.c:58-64`). Configs and
  `online` are retained (`src/main.c:67-70`). Temperature is retained (`src/main.c:57`). The press event
  is **not** retained (`src/main.c:120`). Every publish is QoS 1 (`src/mqtt_link.c:95`). This matches
  the table.
- **Feature 3**: subscribes to `P/status` on every connect (`src/mqtt_link.c:24`). `ha_is_ha_online` is
  given esp-mqtt's non-NUL-terminated buffers with their lengths (`src/mqtt_link.c:31`), and a match sets
  the announce flag. The announce path republishes both configs, `online` and the temperature
  (`src/main.c:127-130`).
- **Feature 4**: GPIO0 is set as an input with the pull-up on and never driven (`src/button.c:8-15`), read
  active low (`src/button.c:20`), and sampled in the 10 ms loop (`src/main.c:117`). `btn_init` is seeded
  with the live level, so a button held at boot gives no press. A press while MQTT is down is dropped and
  logged (`src/main.c:118-119`).
- **Feature 5**: `ha_period_done` runs only when `publish_temperature()` returns true, and that is true
  only when `msg_id >= 0` (`src/main.c:57,130,132`). A refused publish is tried again on the next loop.
  There is an immediate publish on every connect through the announce path.
- **Feature 6**: the six Kconfig options, with empty defaults except the URI and prefix
  (`src/Kconfig.projbuild`). `sdkconfig.defaults` holds only empty placeholders. Wi-Fi reconnects on
  `STA_DISCONNECTED` (`src/wifi.c:20-23`). The LED shows `app_link_colour` through the heartbeat
  (`src/main.c:115`).
- **Layout**: `src/CMakeLists.txt` lists every new `.c` file and all the required components, and
  `idf_component.yml` pins `espressif/mqtt: "^1.0.0"`. `core/` includes no IDF headers.
- **Thread safety**: the `s_up` and `s_announce` flags shared between the MQTT task and the main loop
  are `atomic_bool`. The `s_topic`/`s_payload` scratch buffers are used only by the main task, and
  `mqtt_link.c` keeps its own topic buffers.

## Problems

None. No bugs on input the spec covers, and no criterion was skipped or faked.

## Later

1. `README.md:62`: the `mosquitto_sub` command has `-h/-u/-P` placed before `-v -t 'homeassistant/#' -t 'habutton_+/#'`.
   That is more useful than the bare command in criterion 33 and still contains it. Change it only if
   someone wants the literal text.
2. `src/wifi.c:20-23`: a wrong password makes it reconnect straight away in a tight loop, with no
   backoff. That is harmless, but it fills the log. A short backoff or a retry counter would help.
3. `src/wifi.c:24-27`: `s_up` is cleared only on `STA_DISCONNECTED`, not on `IP_EVENT_STA_LOST_IP`.
   After a DHCP loss the LED could show amber or green while there is no IP. This is rare.
4. `src/main.c:120,130,132`: `esp_mqtt_client_publish` with QoS 1 blocks the 10 ms loop while it writes
   to the socket. On a slow link, button sampling pauses. The debounce is time-based, so a press is
   still reported, just late. If that shows up on the board, consider `esp_mqtt_client_enqueue`.
5. `src/main.c:79-83`: an invalid Kconfig prefix falls back to `homeassistant` and logs an error,
   instead of refusing to start. That is a reasonable choice and should be mentioned in the README.
6. If a broker or HA setup publishes `P/status = online` **retained**, every connect announces twice.
   That is harmless, because the publishes are retained and idempotent.
