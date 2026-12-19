PASS

# TESTS: nes-pad-usb

Sentinel (QA), 2026-12-18. Checked against `SPEC.md` acceptance criteria 1–29. I didn't take the code's, the
README's or `test_nes_pad.c`'s word for anything. I wrote independent tests from the SPEC text and changed no
app code.

**Scope of this verdict:** the firmware builds and passes the PC tests. Nothing has been run on a board.
The SPEC's "Check on the board" list is still open (SKIPPED below, does not block).

## What I added (test-only)

- `host/test_acceptance.c` (CTest `acceptance`) is my own fake CD4021 with an event log (LATCH/CLOCK edges,
  delays, reads with the line levels at each). It has a reference debouncer and report packer written from
  the SPEC's "Fixed decisions", and seeded random comparisons against them:
  - 4 seeds × 60 000 steps with time gaps of 0 / 1 / 2–7 / 50–1049 ms, starting just before the 32-bit wrap;
  - all 256 × 2 shift-in combinations;
  - all 65 536 raw words for decode and presence;
  - a 50 000-step pipeline model where the "USB stack" drops 30 % of reports. It checks the send decision
    against the model and that no button stays stuck.
- `host/check_static.cmake` (CTest `static_checks`, run as `cmake -P`, so CI needs nothing extra) covers
  criteria 2–8, 28 and 29: the component pin, sdkconfig, the core include ban, `TUD_HID_DESCRIPTOR(…,
  NES_HID_POLL_MS)`, pins in `board.h` and `WIRING.md`, no legacy driver APIs, `src/CMakeLists.txt` entries,
  CTest registration, and the doc wording and tables.
- Both are registered in `host/CMakeLists.txt` after the builder's two tests, so the SPEC's PC test command
  and the CI `host-tests` job run them.

## Commands run

```
$env:GIT_CEILING_DIRECTORIES = "C:/Users/choat"; pio run            # in place: exit 0, [SUCCESS]
pio run in a clean temp copy (no .pio, no managed_components)        # see criterion 1
Remove-Item host/build; cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure
```

```
1/4 Test #1: core .............................   Passed    0.03 sec
2/4 Test #2: nes_pad ..........................   Passed    0.02 sec
3/4 Test #3: acceptance .......................   Passed    0.22 sec
4/4 Test #4: static_checks ....................   Passed    0.05 sec
100% tests passed out of 4
```

## Criteria

| # | Result | How it was checked |
|---|--------|--------------------|
| 1 | PASS | `pio run` exit 0 in place, and again from a clean temp copy that re-downloaded `esp_tinyusb`. `.pio/build/esp32s3/firmware.bin` exists (239 312 B). The resolved `sdkconfig.h` has `CONFIG_TINYUSB_HID_COUNT 1` and `CONFIG_FREERTOS_HZ 1000`. |
| 2 | PASS | static_checks: `espressif/esp_tinyusb` `"^2.0.1~1"`. `dependencies.lock` resolves 2.4.0 (in range). |
| 3 | PASS | static_checks: both lines in `sdkconfig.defaults`. |
| 4 | PASS | static_checks: no `esp_`/`freertos/`/`driver/`/`tusb`/`tinyusb` include under `core/`. |
| 5 | PASS | static_checks: the single `TUD_HID_DESCRIPTOR(` in `src/usb_hid.c` ends in `NES_HID_POLL_MS`. `test_05_poll_interval_is_1ms` asserts it is 1. A planted `bInterval 10` was caught. |
| 6 | PASS | static_checks: `board.h` 4/5/6, and WIRING rows for LATCH 4, CLOCK 5, DATA 6, 3V3 and GND. |
| 7 | PASS | static_checks: no legacy APIs. Every `src/*.c`, both core `.c` files and `esp_driver_gpio`/`esp_driver_rmt`/`esp_timer` are in `src/CMakeLists.txt`. |
| 8 | PASS | ctest 0 failed. `nes_pad` is built from `host/test_nes_pad.c` and registered next to `core`. |
| 9 | PASS | acceptance: A → `0x00FE`, Right → `0x007F`, none → `0x00FF`, plus all 256 combinations with serial-in 0 and 1. |
| 10 | PASS | acceptance: none with serial-in 1 → `0xFFFF`. |
| 11 | PASS | acceptance: 1 LATCH pulse, 15 CLOCK rises, no CLOCK edge while latched or before LATCH falls, ends low/low, 16 reads, none while latched. |
| 12 | PASS | acceptance: latched delay ≥ 12 µs; every CLOCK edge is preceded by ≥ 6 µs since the previous edge; the last low phase is ≥ 6 µs before the 16th read. |
| 13 | PASS | acceptance: the 8 single-button words, `0xFF00`, `0x00FF`, and `decode == (uint8_t)~raw` for all 65 536 words. |
| 14 | PASS | acceptance: the five listed words, plus the SPEC rule checked on all 65 536 words. |
| 15 | PASS | acceptance: 100 ms of `0xFFFF` gives `{0,0,0}` every step and NONE, both from init and right after an all-pressed pad is pulled. |
| 16 | PASS | acceptance: worked example, step by step. |
| 17 | PASS | acceptance: `0x03` at t=101; A's release while it is locked is held until t=105 while B stays. |
| 18 | PASS | acceptance: for each of the 8 buttons, a press and a release from settled state appear on the same call; a change exactly 5 ms later is accepted. |
| 19 | PASS | acceptance: SPEC case (`0xFFFFFFFE` → ignored at `2`, accepted at `3`), plus a release accepted just before the wrap. |
| 20 | PASS | acceptance: 16 ms and 33 ms half-periods for 1000 samples, in phase and inverted, on two buttons; output = input every sample. |
| 21 | PASS | acceptance (4 seeds, 60 000 steps, printing the seed, step and last 6 rows on failure) and the builder's `test_21` (20 000 steps across the wrap). Invariants (a), (b), (c), and exact agreement with the reference model. |
| 22 | PASS | acceptance: the 12 SPEC cases, plus all 256 masks against the reference packer. |
| 23 | PASS | acceptance: the descriptor equals the SPEC's item list byte for byte (43 B). The short-item walk gives 24 input bits, balanced collections, and first Logical Min/Max `0x81`/`0x7F`. |
| 24 | PASS | acceptance: the first step is true; it stays true until `nes_pad_sent`, then false; true again after a re-init and for a no-pad first step. |
| 25 | PASS | acceptance: SPEC sequence, plus a dropped release retried until accepted. Random model: 30 % drops, no stuck report after 200 ms steady. |
| 26 | PASS | acceptance: false at 999 and at 500, true at 1000 with 1000/37, the next window from 0 counts, false at 1001/1999, true at 2000 with 0/0. Same with the window spanning `0xFFFFFFFF → 0`. |
| 27 | PASS | acceptance: NONE `{40,0,0}` at 0/75/200/999/12345; OFFICIAL `{0,40,12}` at 75 and `{0,0,0}` at 200; OTHER = `app_scale({0,40,12}, heartbeat)` over 2 s. The `core` CTest passes. |
| 28 | PASS | static_checks: "3V3, never 5 V"; plug pins 7/1/3/2/4 for 3V3/GND/LATCH/CLOCK/DATA; gamepad on **USB**, flashing and log on **UART**. |
| 29 | PASS | static_checks: all 12 mapping rows match criterion 22; all seven board-check items; Out of scope; "builds and passes the PC tests"; "has not been checked on a board". |
| Check on the board | SKIPPED | Needs an ESP32-S3 DevKitC-1, an NES pad and a PC host: enumeration, buttons in `joy.cpl`/`jstest`, `bInterval 1` in `usbview`, the log rate, the LED, a clone/turbo pad. None is attached here. The list is in the README; the results go under "Checked on a real board" in `hardware/WIRING.md`. |
| CI | SKIPPED | `.github/workflows/internal-nes-pad-usb.yml` (host-tests + firmware on ubuntu) runs on a push/PR. No PR exists yet; it needs a remote run. |

## Can the tests fail? (planted bugs)

I ran 20 planted bugs, each in a fresh temp copy of `core/ src/ hardware/ host/ README.md sdkconfig.defaults`.
An unchanged baseline copy passed all four CTests. Script: `%TEMP%\nespad_mut\run_mutants.ps1`, not committed.

| Planted bug | nes_pad (builder) | acceptance | static |
|-------------|------------------|------------|--------|
| lock expiry 6 ms (`>=` → `>`) | caught | caught | – |
| no lock at all | caught | caught | – |
| non-wrap-safe lock compare | caught | caught | – |
| A/B swapped in report | caught | caught | – |
| Left+Right not centred | caught | caught | – |
| 16 CLOCK pulses | caught | caught | – |
| CLOCK high 3 µs | caught | caught | – |
| no wait after LATCH falls | caught | caught | – |
| first step not forced | caught | caught | – |
| clone shown as official | caught | caught | – |
| rate `<` → `<=` | caught | caught | – |
| rate counts not reset | caught | caught | – |
| descriptor Logical Min `0x80` | caught | caught | – |
| descriptor Usage Max 3 | **missed** | caught | – |
| LED not scaled by heartbeat | caught | caught | – |
| `esp_tinyusb` `^3.0.0` | – | – | caught |
| `bInterval` 10 | – | – | caught |
| README claims it works on a board | – | – | caught |
| no-pad mask not forced to 0 | missed | missed | – |
| first "never 5 V" sentence removed | – | – | missed |

Both survivors are harmless:
- **No-pad mask not forced to 0.** For `0xFFFF`, `nes_decode` already returns `(uint8_t)~0xFFFF = 0`, so the
  force changes no behaviour.
- **First "never 5 V" sentence removed.** WIRING.md says "3V3, never 5 V" twice (intro and table), so the doc
  still says it.

## Notes for review (not failures)

- **Mount reset.** The SPEC says `tud_mount_cb` calls `nes_pad_init`. esp_tinyusb 2.x defines `tud_mount_cb`
  itself, so `src/usb_hid.c` uses `TINYUSB_EVENT_ATTACHED` to set a flag, and the pad task re-inits on its next
  tick. The behaviour matches the SPEC, and the README documents it. No criterion covers it, and it can only
  be seen on a board.
- **Gap in the builder's tests.** `test_nes_pad.c`'s descriptor test missed a wrong Usage Maximum, because it
  checks sizes and the first logical limits, not the bytes. `test_acceptance.c` compares the descriptor byte
  for byte, which covers this.
- `pio run` prints "Flash memory size mismatch: expected 8MB, found 2MB". This comes from the template's
  sdkconfig, not from this project, and the README notes it. It is harmless for a 240 KB image.
