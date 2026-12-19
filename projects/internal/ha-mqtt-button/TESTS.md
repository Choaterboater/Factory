PASS

# TESTS: ha-mqtt-button

Tester: Sentinel, 2026-12-18. Checked against `SPEC.md` acceptance criteria 1–33. I did not change any app
code.

## What was run

- `pio run` (PowerShell, `GIT_CEILING_DIRECTORIES=C:/Users/choat`): `[SUCCESS]`, and it produced
  `.pio/build/esp32s3/firmware.bin` (568 000 bytes; RAM 6.8 %, flash 6.8 %).
- The PC test command `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`
  exits 0. **4/4 tests passed**, with no compiler warnings at `/W4`.

I added two tests of my own, written from SPEC.md and not copied from the builder's `test_ha.c`. Both are
registered in `host/CMakeLists.txt`:

| ctest | File | What it checks |
|-------|------|----------------|
| `core` | `host/test_core.c` (builder) | heartbeat, scale, link colour |
| `ha` | `host/test_ha.c` (builder) | criteria 9–31 |
| `accept` | `host/test_accept.c` (Sentinel) | criteria 9–32, 2 594 checks. The two discovery configs are **read out of SPEC.md at run time** and compared byte for byte, so a hand-escaping mistake can't hide. It also sweeps every `len` from 0 to strlen+2 on every builder and checks a canary after it, runs the debounce against an independent reference model of the SPEC rule (10 000 seeded sequences at 10 ms, plus 2 000 with irregular 0–60 ms gaps and repeated timestamps, with wraparound), and compares `ha_format_temp` with a reference formatter over −200.0…200.0 and `INT32_MIN`. |
| `layout` | `host/check_layout.cmake` (Sentinel) | criteria 3–8 and 33: static greps, Kconfig defaults, `git check-ignore`, README content |

### Planted-bug run (temp copy of `core/ host/ SPEC.md`, real tree untouched)

| Planted bug | `accept` | `ha` | Caught by |
|-------------|----------|------|-----------|
| (baseline, no change) | 0 | 0 | none (clean) |
| MAC printed uppercase | 26 fails | 16 | c9 c10 c11 c13 c14 c15 |
| debounce `>` instead of `>=` | 9 | 6 | c20 c21 c23 c25 c26 |
| `fit()` off by one (writes `len` bytes + NUL) | 12 | 11 | c13 |
| negatives rounded toward +∞ | 5 | 3 | c27 |
| `ha_is_ha_online` ignores data bytes | 1 | **0** | c19 (`ONLINE`), Sentinel test only |
| release reported as a press | 6 | 4 | c23 c24 c26 |
| empty prefix accepted | 1 | crash | c12 |
| 33-char prefix accepted | 1 | 1 | c12 |
| period `>` instead of `>=` | 5 | 5 | c29 c30 c31 |
| `0` formatted as `-0.0` | 106 | 3 | c13 c28 |
| link colour keyed on the wrong flag | 1 | 0 (`core`: 1) | c32 |
| `device_class` dropped from event config | 29 | 5 | c13 c14 |
| status topic length check removed | 1 | 1 | c19 |

All 13 planted bugs were caught.

## Criteria

Build and layout
1. **PASS.** `pio run` → `========================= [SUCCESS] Took 7.37 seconds`, and `firmware.bin` exists.
2. **PASS.** Exit 0, and `ctest -N` lists `core`, `ha`, `accept` and `layout`.
3. **PASS.** `layout`: core/ has no `esp_`, `freertos` or `driver/` includes.
4. **PASS.** `layout`: `idf_component.yml` lists `espressif/mqtt`. Every `src/*.c` and the three `core/src/*.c`
   are in SRCS, and REQUIRES has `mqtt esp_driver_tsens esp_driver_gpio esp_wifi esp_netif esp_event nvs_flash`.
5. **PASS.** `layout`: no `driver/rmt.h`, `driver/temp_sensor.h` or `esp_adc_cal` in src/.

Secrets
6. **PASS.** `layout`: exactly six `HAMB_*` options in menu "ha-mqtt-button". The four credentials default to
   `""`; the URI defaults to `mqtt://homeassistant.local:1883` and the prefix to `homeassistant`.
7. **PASS.** `sdkconfig.defaults` has only `=""` placeholders, and `git check-ignore sdkconfig.esp32s3`
   prints `sdkconfig.esp32s3`.

Pins
8. **PASS.** `board.h` has `#define BOARD_BOOT_BUTTON_GPIO 0` with a comment saying it is a strapping pin read
   only as an input. WIRING.md has the row "BOOT button | 0 | Onboard BOOT button | Nothing to wire…".

Ids and topics
9. **PASS.** All six topics match byte for byte, and each return value equals its strlen.
10. **PASS.** The node id is `habutton_0001020ab0ff`.
11. **PASS.** `ha/event/…/button/config` (44) and `ha/status` (9). The state topics stay unprefixed.
12. **PASS.** It rejects an empty prefix, a 33-character one, `home assistant`, and also `+`, `#`, `/` and
    non-ASCII. It accepts a 32-character prefix, `a` and `Az09_-`.
13. **PASS.** For every len from 0 to strlen+2, on the 6 topics, both configs and 4 temperatures: short lens
    return −1, long enough lens return strlen and match, and no byte at or after `buf[len]` changes.

Payloads
14. **PASS.** Equal to the SPEC.md line, byte for byte. `sw_version` comes from the argument.
15. **PASS.** Equal to the SPEC.md line, byte for byte, and it contains `C2 B0 43`.
16. **PASS.** `{"event_type":"press"}`.
17. **PASS.** HA_PAYLOAD_MAX is 768 and HA_TOPIC_MAX is 128; everything fits with a 32-character prefix.

HA restart recovery
18. **PASS.** True for exact-length heap buffers with no NUL, and for buffers with trailing garbage.
19. **PASS.** False for all six SPEC cases, and also for `ONLINE`, empty data, an empty topic,
    `homeassistant_status`, and another prefix's status topic.

Button debounce
20. **PASS.** False at 100, 110 and 120, true at 130, then no true up to 5000.
21. **PASS.** The only true is at 150.
22. **PASS.** No true.
23. **PASS.** True at 130 and 830 only.
24. **PASS.** No true while held from boot. After a release and a new press, exactly one true.
25. **PASS.** True only at 14.
26. **PASS.** 10 000 sequences and 106 750 presses. All three SPEC invariants hold, there are 0 mismatches
    against the reference model, and 0 mismatches with irregular gaps.

Temperature
27. **PASS.** The SPEC values pass. Exact halves (±0.25 → ±3, ±1.75 → ±18) round away from zero, and −0.0 gives 0.
28. **PASS.** The SPEC values pass, and so do −1 → `-0.1`, −9 → `-0.9` and 800 → `80.0`. No `-0.0` anywhere
    in −0.049…0.049. The reference sweep matches and `INT32_MIN` → `-214748364.8`.
29. **PASS.**
30. **PASS.**
31. **PASS.** Also not due at 4294967295.

LED
32. **PASS.** All four combinations are correct. `test_heartbeat` and `test_scale` are byte-identical to the
    `firmware-esp32` template (`git diff --no-index`).

Docs
33. **PASS.** `layout`: the full description (not cut off at "The"), menuconfig steps, all six topics, the
    event-vs-`button.mqtt` and classic-discovery reasons, die temperature running above ambient with the
    Espressif link, the exact status line, B1–B7, and the `mosquitto_sub` command. The README command adds
    `-h <broker> -u <user> -P <password>` before `-v -t 'homeassistant/#' -t 'habutton_+/#'`, which it
    needs to be usable, so I accept it.

Check on the board (B1–B7): **SKIPPED**. No board, broker or Home Assistant is attached to this machine.
SPEC says these do not block the build, and they are listed in README "Check on the board".

## Notes for later (do not block)

- **Test gap in `test_ha.c`:** with the data comparison in `ha_is_ha_online` removed, the builder's tests
  still pass, because every negative case is rejected by its length. `test_accept.c` covers this with
  `ONLINE`.
- **Flash size:** `pio run` warns "Expected 8MB, found 2MB" because the generated `sdkconfig.esp32s3` has
  `CONFIG_ESPTOOLPY_FLASHSIZE_2MB=y`. The image fits and the README mentions it, but a
  `CONFIG_ESPTOOLPY_FLASHSIZE_8MB=y` line in `sdkconfig.defaults` would remove the warning.
- **Firmware review (reading only, not run):** these behaviours look right from the code: the LWT is
  retained at QoS 1; `online`, the configs and the temperature are published retained on connect and on
  the HA birth message; the press is not retained; a press is dropped while MQTT is down; and
  `ha_period_done` is only called when the publish was accepted. None of this has been seen on a board.
- The `pio run` I ran was incremental: the build already existed from the gates. The gate log shows the
  same SUCCESS and the same sizes.
