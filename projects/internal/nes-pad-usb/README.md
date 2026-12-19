# nes-pad-usb

**NES controller to USB gamepad on an ESP32-S3.** An ESP32-S3-DevKitC-1 reads an original NES controller
(LATCH, CLOCK and DATA on three GPIOs, pad powered from 3.3 V) once every millisecond. Through the S3's native
USB port it shows up on the PC as a standard USB HID gamepad polled at 1000 Hz (`bInterval = 1`), using
TinyUSB (`espressif/esp_tinyusb` 2.x).

Customer: **internal** · Template: `firmware-esp32` (ESP32-S3, PlatformIO + ESP-IDF 6.1.1)

**Status: the firmware builds and passes the PC tests. It has not been checked on a board yet.** See
"Check on the board" below.

## Commands (run from this folder)

| Task | Command |
|------|---------|
| Install | `pio pkg install` |
| Build | `pio run` |
| PC tests | `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` |
| Flash and watch the log | `pio run -t upload -t monitor` (cable in the port marked **UART**) |

On Windows, run `pio` from **PowerShell** (ESP-IDF refuses Git Bash/MSYS). If the build fails in
`grabRef.cmake` because a parent folder is an empty git repo, set the git ceiling first:

```powershell
$env:GIT_CEILING_DIRECTORIES = "C:/Users/<you>"
pio run
```

The first build downloads `espressif/esp_tinyusb` (pinned `^2.0.1~1` in `src/idf_component.yml`) through the
ESP-IDF component manager. The PC tests need CMake and a C compiler (MSVC, gcc or clang), not the board.
`test_nes_pad` prints one `PASS`/`FAIL` line per SPEC acceptance criterion (`test_16_debounce_worked_example`
and so on).

## Wiring

Five wires: 3V3, GND, LATCH (GPIO4), CLOCK (GPIO5), DATA (GPIO6). **Power the pad from 3V3, never 5 V.**
Full table and plug pinout: [`hardware/WIRING.md`](hardware/WIRING.md).

Two cables on the bench: the port marked **USB** is the gamepad, and the port marked **UART** is for
flashing and the log.

## Button mapping

The report is 3 bytes with no report ID: X axis, Y axis, then 4 buttons. The D-pad sits on the X/Y axes
(−127 / 0 / +127), like DaemonBite and most NES-style USB pads, so existing RetroArch mappings carry over.

| NES button | HID | Report bytes `{X, Y, buttons}` |
|------------|-----|--------------------------------|
| (nothing) | — | `{0x00, 0x00, 0x00}` |
| Left | X = −127 | `{0x81, 0x00, 0x00}` |
| Right | X = +127 | `{0x7F, 0x00, 0x00}` |
| Left + Right | X = 0 (centred) | `{0x00, 0x00, 0x00}` |
| Up | Y = −127 | `{0x00, 0x81, 0x00}` |
| Down | Y = +127 | `{0x00, 0x7F, 0x00}` |
| Up + Down | Y = 0 (centred) | `{0x00, 0x00, 0x00}` |
| B | Button 1 | `{0x00, 0x00, 0x01}` |
| A | Button 2 | `{0x00, 0x00, 0x02}` |
| Select | Button 3 | `{0x00, 0x00, 0x04}` |
| Start | Button 4 | `{0x00, 0x00, 0x08}` |
| all eight | X, Y centred, buttons 1–4 | `{0x00, 0x00, 0x0F}` |

USB identity: Espressif VID with the TinyUSB default PID (the component defaults), manufacturer "Factory",
product "NES Pad USB", serial = the chip's MAC address.

## How it works

Every FreeRTOS tick (1 ms), a task pinned to core 0 bit-bangs a 16-bit read (about 200 µs) and runs the
`core/` pipeline:

1. **Presence.** All 16 bits high means no pad (the pull-up wins), and then every button reads as released,
   so an unplugged pad can't produce ghost presses. Bits 8–15 all low means an official pad. Anything else is
   a clone, and its first 8 bits are trusted.
2. **Decode.** NES DATA is low = pressed, so the mask is `~raw`, in the order A, B, Select, Start, Up, Down,
   Left, Right.
3. **Debounce, eager.** A button change goes out on the first sample that shows it, so no latency is added.
   Further changes to that button are then ignored for 5 ms. Turbo at 15–30 Hz passes through.
4. **Report.** The pipeline packs the 3 bytes and sends them when they differ from the last report the USB
   stack accepted. If the stack refuses a report, it is retried on the next tick, so a lost release can't
   leave a button stuck.

The status LED (GPIO48) is steady red with no pad and a green heartbeat with a pad. A separate low-priority
task drives it every 10 ms, outside the 1 kHz read path.

Once a second the log (UART) prints `reads=<n> reports=<n> pad=<none|official|other>`.

## Layout

```
core/       logic with no ESP-IDF headers (nes_pad.c: shift-in, decode, presence, debounce, HID report,
            send decision, rate counter; app_core.c: heartbeat and status colour)
host/       PC tests: test_core.c (CTest "core"), test_nes_pad.c (CTest "nes_pad", fake CD4021 inside),
            test_acceptance.c (CTest "acceptance", QA's independent SPEC checks), check_static.cmake
            (CTest "static_checks": pins, sdkconfig, descriptor, docs; runs as `cmake -P`)
src/        ESP-IDF app: main.c (tasks), nes_pad_gpio.c (pins), usb_hid.c (TinyUSB descriptors and
            callbacks), led.c (onboard RGB LED), board.h (every pin), idf_component.yml (esp_tinyusb)
hardware/   WIRING.md: the five wires, plug pinout, the two USB ports
```

## Check on the board

Nobody has done these yet. Do them with the board wired as in `hardware/WIRING.md`, and record what you saw,
with the date, under "Checked on a real board" in that file.

- [ ] With both cables in, the S3 enumerates as a "NES Pad USB" gamepad (Windows `joy.cpl`, Linux `jstest`,
      or a browser gamepad tester).
- [ ] Each of the 8 buttons moves the right axis or button per the table above; Left+Right gives X centred.
- [ ] Unplugging the pad shows no ghost presses and the log says `pad=none`; replugging recovers.
- [ ] The log shows `reads=` ≈ 1000 per second; `reports=` rises only when buttons change.
- [ ] `usbview` / `lsusb -v` shows the HID IN endpoint with `bInterval 1`.
- [ ] An original Nintendo pad works on 3.3 V (the LED shows the green heartbeat with the pad, steady red
      without).
- [ ] A turbo or clone pad, if one is at hand, passes turbo presses.

## What testing and review found

Expected result of the PC test command: `100% tests passed out of 4` (`core`, `nes_pad`, `acceptance`,
`static_checks`). `pio run` ends in `[SUCCESS]` with a firmware image of about 239 KB. Both were run on
2026-12-18. Details are in [`TESTS.md`](TESTS.md) and [`REVIEW.md`](REVIEW.md).

- **QA (TESTS.md): all 29 SPEC acceptance criteria pass on the PC.** QA wrote its own fake CD4021 and a
  reference debouncer and report packer from the SPEC text. These run seeded random comparisons (4 × 60 000
  steps across the 32-bit millisecond wrap), cover all 65 536 raw words, and simulate a USB stack that drops
  30 % of reports to check that no button sticks. The board checks and the CI run are marked SKIPPED: there
  is no board here, and CI runs only once the change is pushed.
- **Planted bugs:** 18 of 20 were caught. The 2 that got through change nothing a user would see. One is the
  redundant no-pad force to 0, which `~0xFFFF` already gives. The other removes one of two "never 5 V"
  sentences in WIRING.md, and the second one is still there. The builder's own descriptor test missed a
  wrong Usage Maximum, but the `acceptance` test compares the descriptor byte for byte and caught it.
- **Review (REVIEW.md): no problems.** Things to deal with later:
  - The SPEC says to reset the pipeline from `tud_mount_cb`. esp_tinyusb 2.x defines that callback itself,
    so the code uses `TINYUSB_EVENT_ATTACHED` instead. The behaviour is the same, but SPEC.md should say so.
  - While unmounted or suspended, the report is retried every tick (harmless). Remote wakeup is not
    implemented.
  - Reading the pad busy-waits about 200 µs every ms, about 20 % of core 0. Switch to RMT or dedicated GPIO
    if Wi-Fi is ever added.
  - The first CI firmware build downloads ESP-IDF and is slow.

## Out of scope

- XInput / Xbox mode, and Switch or PlayStation modes (those need vendor descriptors, not HID). Until then,
  Windows users of XInput-only games can turn on Steam's generic gamepad support or use x360ce.
- A second pad, SNES pads, keyboard mode, a hat-switch D-pad option, any configuration UI or NVS settings.
- Wi-Fi or Bluetooth.
- Measuring end-to-end lag with instruments; moving the console to USB-Serial-JTAG.
- Moving to `esp_tinyusb` 3.x.
- A PCB or enclosure.

## Notes for the next step

- esp_tinyusb 2.x (2.4.0 resolved from `^2.0.1~1`) defines `tud_mount_cb` itself, so the app cannot. The mount
  reset is done through the component's `event_cb`: `TINYUSB_EVENT_ATTACHED` sets a flag, and the pad task
  calls `nes_pad_init` on its next tick. The pipeline is only ever touched by the pad task.
- The `Flash memory size mismatch` warning during `pio run` comes from the template's board and sdkconfig
  defaults (8 MB board, 2 MB sdkconfig). It does not affect this firmware, which is about 240 KB.
