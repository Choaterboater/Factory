# SPEC: nes-pad-usb

Owner: **Volt** (firmware). Planned by Atlas, 2026-12-18. Based on `RESEARCH.md` (no `REVERSE.md`; none needed,
the protocol is public on nesdev).

## What it is and who it is for

An ESP32-S3-DevKitC-1 reads an original NES controller (five wires: 3V3, GND, LATCH, CLOCK, DATA) once every
millisecond and appears on the PC, through the S3's native USB port, as a standard USB HID gamepad polled at
1000 Hz. It is for emulator and MiSTer players who want an original pad with no added lag (RESEARCH pain point
1) and for us, as the factory's reference for TinyUSB HID on the S3 with all decode logic tested on the PC.
Everything that decides what the PC sees (shift-in order, polarity, presence, debounce, report bytes, when to
send) lives in `core/` and is proven by host tests. `src/` only moves GPIO levels and USB packets.

## Language, framework, how it runs

- C99. PlatformIO, ESP-IDF 6.1.1 (installed), board `esp32-s3-devkitc-1`, on top of the `firmware-esp32`
  template already in this folder.
- TinyUSB from the managed component `espressif/esp_tinyusb` pinned **`^2.0.1~1`** in `src/idf_component.yml`
  (RESEARCH fact 1; same as the bundled `tusb_hid` example, which is the reference code to copy from).
- Build: `pio run` (from **PowerShell**, with `$env:GIT_CEILING_DIRECTORIES = "C:/Users/choat"`; Git Bash is
  refused by IDF). The first build downloads `esp_tinyusb` through the component manager.
- PC tests: `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`
- On the bench: two cables. **UART** port = flash + log (console stays on UART0). **USB** port (GPIO19/20) =
  the gamepad (RESEARCH fact 4).

## Fixed decisions (the builder does not re-decide these)

**Raw word.** The firmware shifts in 16 bits. `raw` bit *i* = DATA level at read *i* (bit 0 = first read,
taken right after LATCH falls). 1 = line high. Bits 0..7 are A, B, Select, Start, Up, Down, Left, Right
(nesdev). Low = pressed.

**Button mask** (`uint8_t`, 1 = pressed): `NES_BTN_A 0x01, B 0x02, SELECT 0x04, START 0x08, UP 0x10,
DOWN 0x20, LEFT 0x40, RIGHT 0x80`. `nes_decode(raw) = (uint8_t)~raw`.

**Presence** (`nes_presence(raw)`): `raw == 0xFFFF` → `NES_PAD_NONE` (pull-up, nothing driving DATA);
else `(raw >> 8) == 0x00` → `NES_PAD_OFFICIAL`; else `NES_PAD_OTHER` (clone: trust bits 0..7, never fail
closed, pain point 4). With `NES_PAD_NONE` the button mask is forced to 0 (ghost-press fix, pain point 2).
A clone that reads `0xFFFF` with nothing pressed is reported as "none", which is harmless: no buttons either way.

**Debounce: eager per-button lockout**, window `NES_DEBOUNCE_MS = 5`. A change on button *i* is passed out on
the first sample that shows it (zero added latency). After button *i* changes at time *c*, further changes to
*i* are ignored while `(uint32_t)(now - c) < 5` (wrap-safe). After init every button is released and unlocked,
so the first change is taken at once. Buttons lock independently. 5 ms is far below a 30 Hz turbo half-period
(≈16 ms), so turbo passes through (RESEARCH rec. 3).

**HID report, 3 bytes, no report ID** (`NES_HID_REPORT_LEN 3`):

| Byte | Content | Values |
|------|---------|--------|
| 0 | X (int8) | Left → −127 (`0x81`), Right → +127 (`0x7F`), neither or both → 0 |
| 1 | Y (int8) | Up → −127 (`0x81`), Down → +127 (`0x7F`), neither or both → 0 |
| 2 | Buttons | bit0 = button 1 = **B**, bit1 = button 2 = **A**, bit2 = button 3 = **Select**, bit3 = button 4 = **Start**, bits 4..7 = 0 |

Report descriptor (in `core/`, exported as `nes_hid_report_descriptor[]` + its length): Generic Desktop /
Gamepad / Collection (Application); Usage X, Usage Y, Logical Min −127, Logical Max 127, Report Size 8, Report
Count 2, Input (Data,Var,Abs); Usage Page Button, Usage Min 1, Usage Max 4, Logical 0..1, Report Size 1, Report
Count 4, Input (Data,Var,Abs); Report Size 4, Report Count 1, Input (Const); End Collection.

**Poll rate.** `NES_HID_POLL_MS 1` in `core/`, used as the `bInterval` argument of `TUD_HID_DESCRIPTOR` in
`src/` (the bundled example uses 10 = 100 Hz; RESEARCH fact 3 calls this the likeliest way to ship a laggy
adapter).

**Pins** (RESEARCH fact 7): `BOARD_NES_LATCH_GPIO 4`, `BOARD_NES_CLOCK_GPIO 5`, `BOARD_NES_DATA_GPIO 6`
(input, internal pull-up on). The LED stays on GPIO48.

**Shift-in timing** (RESEARCH fact 6): CLOCK and LATCH idle low. LATCH high for 12 µs, then low, wait 6 µs;
then 16 times: read DATA into bit *i*, and (for *i* < 15) CLOCK high 6 µs, CLOCK low 6 µs. About 200 µs a read.

**USB identity:** Espressif VID + TinyUSB default PID (the component defaults), product string
"NES Pad USB", manufacturer "Factory". `CONFIG_TINYUSB_HID_COUNT=1` in `sdkconfig.defaults`.

## Features

1. **Shift-in with injected I/O (`core/nes_pad.c`).** `uint16_t nes_shift_in(const nes_io_t *io)` drives the
   sequence above through function pointers (`set_latch`, `set_clock`, `read_data`, `delay_us`, plus a
   `ctx`). `src/nes_pad_gpio.c` supplies the GPIO and `esp_rom_delay_us` versions. The host test drives it
   against a fake CD4021 so the bit order and edge count are proven on the PC.
2. **Decode, presence and debounce (`core/`).** `nes_decode`, `nes_presence`, and the debouncer
   (`nes_debounce_init`, `uint8_t nes_debounce_update(nes_debounce_t *d, uint8_t sample, uint32_t now_ms)`)
   exactly as fixed above. Pain points 2, 3 and 4.
3. **Report packing and send decision (`core/`).** `void nes_to_report(uint8_t buttons, uint8_t out[3])`, the
   report descriptor, and a pipeline object `nes_pad_t`:
   `nes_pad_init(p)`; `bool nes_pad_step(nes_pad_t *p, uint16_t raw, uint32_t now_ms, uint8_t out[3])` runs
   presence → decode → debounce → pack, writes the report and returns true when it differs from the last
   report marked sent, or when nothing has been marked sent since init; `nes_pad_sent(p, const uint8_t r[3])`
   records a report that the USB stack accepted. A report that was not accepted (`tud_hid_ready()` false or
   `tud_hid_report` false) is retried on the next tick, so a dropped release can never leave a button stuck.
   `nes_pad_presence(p)` returns the last presence.
4. **USB HID gamepad at 1 kHz (`src/usb_hid.c`, `src/main.c`).** TinyUSB init with our device/config/string
   descriptors (`bInterval = NES_HID_POLL_MS`), `tud_hid_descriptor_report_cb` returns the core descriptor,
   `tud_hid_get_report_cb` returns the current report, `tud_hid_set_report_cb` ignores. `tud_mount_cb` calls
   `nes_pad_init` so the host gets a fresh state on every mount. A pad task reads the controller every tick
   with `vTaskDelayUntil(…, 1)` (FreeRTOS is at 1000 Hz), steps the pipeline and sends. Once a second it logs
   `reads=<n> reports=<n> pad=<none|official|other>`; the per-second window is counted by a `core/` helper
   (`nes_rate_t`, `bool nes_rate_tick(nes_rate_t *r, uint32_t now_ms, uint32_t *reads, uint32_t *reports)`
   returns true and the counts once 1000 ms have passed since the window opened, then opens a new one).
5. **Status LED.** `app_rgb_t app_status_colour(nes_presence_t p, uint32_t now_ms)` in `core/`: no pad →
   steady `{40, 0, 0}`; any pad → `app_scale({0, 40, 12}, app_heartbeat_level(now_ms))` (the template's
   heartbeat). Driven from a separate low-priority task every 10 ms so the RMT write never sits in the 1 kHz
   read path.
6. **Docs.** `hardware/WIRING.md` (five wires, 3V3 never 5 V, pins, NES plug pinout, the two USB ports) and
   the README (mapping table from the report section, bench "Check on the board" list, out of scope).

## Acceptance criteria

Run everything from `projects/internal/nes-pad-usb/`. "The tests" = the PC test command above.

Build and structure

1. `pio run` (PowerShell, `GIT_CEILING_DIRECTORIES` set) exits 0 and leaves `.pio/build/esp32s3/firmware.bin`.
2. `src/idf_component.yml` depends on `espressif/esp_tinyusb` with version `^2.0.1~1`.
3. `sdkconfig.defaults` contains `CONFIG_TINYUSB_HID_COUNT=1` and still contains `CONFIG_FREERTOS_HZ=1000`.
4. No file under `core/` includes an `esp_`, `freertos/`, `driver/` or `tusb`/`tinyusb` header
   (`grep -rnE '#include *[<"](esp_|freertos/|driver/|tusb|tinyusb)' core` prints nothing).
5. `TUD_HID_DESCRIPTOR(` in `src/` takes `NES_HID_POLL_MS` as its last argument, and a host test asserts
   `NES_HID_POLL_MS == 1`.
6. `src/board.h` defines `BOARD_NES_LATCH_GPIO 4`, `BOARD_NES_CLOCK_GPIO 5`, `BOARD_NES_DATA_GPIO 6`, and
   `hardware/WIRING.md` has a row for each of those three GPIOs plus rows for 3V3 and GND.
7. No legacy driver API in `src/` (`grep -rnE 'driver/rmt\.h|gpio_pad_select_gpio|driver/periph_ctrl\.h' src`
   prints nothing). New `.c` files and their components are listed in `src/CMakeLists.txt`.
8. The tests exit 0, `ctest` reports 0 failed, and the new tests live in `host/test_nes_pad.c`, registered in
   `host/CMakeLists.txt` as its own CTest test (`nes_pad`), alongside the existing `core` test.

Shift-in (fake CD4021 in the test: while LATCH is high it reloads from its parallel inputs; on each CLOCK
rising edge with LATCH low it shifts toward the output, filling from a configurable serial-in level;
`read_data` returns the current output bit; the inputs are active-low like the real pad)

9. With A held on a fake whose serial-in is 0 (official), `nes_shift_in` returns `0x00FE`; with Right held,
   `0x007F`; with nothing held, `0x00FF`.
10. With nothing held and serial-in 1 (clone or no-pad pull-up), it returns `0xFFFF`.
11. During one `nes_shift_in` the fake sees exactly one LATCH high pulse, exactly 15 CLOCK rising edges, no
    CLOCK edge while LATCH is high, and ends with LATCH and CLOCK low.
12. The `delay_us` calls made while LATCH is high sum to at least 12, and each CLOCK high and CLOCK low phase
    is preceded by a `delay_us` of at least 6.

Decode, presence, debounce

13. `nes_decode` of each single-button raw (`0xFFFE`, `0xFFFD`, … `0xFF7F`) returns the matching `NES_BTN_*`
    alone; `nes_decode(0xFF00) == 0xFF`; `nes_decode(0x00FF) == 0x00`.
14. `nes_presence`: `0xFFFF` → NONE, `0x00FF` → OFFICIAL, `0x0000` → OFFICIAL, `0xFF00` → OTHER, `0x01FF` →
    OTHER.
15. A pipeline stepped with `raw = 0xFFFF` for 100 ms produces report `{0x00, 0x00, 0x00}` every step, and
    `nes_pad_presence` is NONE.
16. Debounce worked example (fresh debouncer, sample → expected output): t=100 A → `0x01`; t=101 none →
    `0x01`; t=102 A → `0x01`; t=104 none → `0x01`; t=105 none → `0x00`; t=106 A → `0x00`; t=110 A → `0x01`.
17. Independent buttons: with A locked by a change at t=100, a B press at t=101 is output at t=101 (`0x03`).
18. Zero added latency: from a settled state (no change for ≥ 5 ms), a press or release appears in the output
    on the same call that first shows it.
19. Wrap: a change accepted at `now = 0xFFFFFFFE`, then the opposite sample at `0x00000002` is ignored and at
    `0x00000003` is accepted.
20. Turbo: A toggling every 16 ms (≈30 Hz) sampled every 1 ms for t = 0..999 gives an output equal to the
    input at every sample. Same for every 33 ms (≈15 Hz).
21. Randomised check (seeded LCG, fixed seed printed on failure, ≥ 10 000 steps at 1 ms, random 8-bit samples
    biased toward holding the previous value). After every step: (a) an output bit only changes when the input
    bit differs from the previous output; (b) no output bit changes less than 5 ms after its previous change;
    (c) if the input has been the same for the last 5 samples (this one included), the output equals the
    input. On failure it prints the step index and the last 6 (t, input, output) rows.

Report and send decision

22. `nes_to_report`: none → `{0,0,0}`; Left → `{0x81,0,0}`; Right → `{0x7F,0,0}`; Left+Right → `{0,0,0}`;
    Up → `{0,0x81,0}`; Down → `{0,0x7F,0}`; Up+Down → `{0,0,0}`; B → `{0,0,0x01}`; A → `{0,0,0x02}`; Select →
    `{0,0,0x04}`; Start → `{0,0,0x08}`; all eight → `{0,0,0x0F}`.
23. Walking `nes_hid_report_descriptor` as HID short items, the Input items' Report Size × Report Count add up
    to 24 bits (= `8 * NES_HID_REPORT_LEN`), Collection/End Collection balance, and the first Logical Minimum
    is `0x81` and first Logical Maximum `0x7F`.
24. After `nes_pad_init`, the first `nes_pad_step` returns true even for an idle pad (`0x00FF`), and false on
    the next step with the same raw once `nes_pad_sent` was called.
25. Lost-report retry: press A (step returns true, report `{0,0,0x02}`), do **not** call `nes_pad_sent`; the
    next step with A still held returns true again with the same report. After `nes_pad_sent`, holding A returns
    false; releasing A (≥ 5 ms later) returns true with `{0,0,0}`.
26. `nes_rate_tick`: window opened at t=0, 1000 reads and 37 reports counted; at t=999 it returns false; at
    t=1000 it returns true with 1000 and 37, and the next window starts at zero counts. Also correct when the
    window spans `0xFFFFFFFF → 0`.

LED

27. `app_status_colour(NES_PAD_NONE, t)` is `{40,0,0}` for t = 0, 75, 200; `app_status_colour(NES_PAD_OFFICIAL,
    75)` is `{0,40,12}`; at t=200 it is `{0,0,0}`. The template's existing `core` test still passes.

Docs

28. `hardware/WIRING.md` says the pad is powered from **3V3, never 5 V**, gives the NES plug pin for each of
    the five wires, and says the gamepad is on the port marked **USB** while flashing and the log use **UART**.
29. `README.md` has the button-mapping table (matching criterion 22), a "Check on the board" list matching the
    one below, and the out-of-scope list. It says the firmware "builds and passes the PC tests" and has not
    been checked on a board.

## Check on the board (does not block this build; a person with the board does these)

- With both cables in, the S3 enumerates as "NES Pad USB" gamepad (Windows `joy.cpl`, Linux `jstest`, or a
  browser gamepad tester).
- Each of the 8 buttons moves the right axis/button per the README table; Left+Right gives X centred.
- Unplugging the pad shows no ghost presses and the log says `pad=none`; replugging recovers.
- The log shows `reads=` ≈ 1000 per second; `reports=` rises only when buttons change.
- `usbview` / `lsusb -v` shows the HID IN endpoint with `bInterval 1`.
- An original Nintendo pad works on 3.3 V (the LED shows the green heartbeat with the pad, steady red without).
- A turbo/clone pad, if one is at hand, passes turbo presses.
- Record what was seen, dated, in `hardware/WIRING.md` "Checked on a real board".

## Out of scope (reviewer: do not ask for these)

- XInput / Xbox mode, Switch or PlayStation modes (vendor descriptors, not HID; RESEARCH pain point 6).
- A second pad, SNES pads, keyboard mode, a hat-switch D-pad option, any configuration UI or NVS settings.
- Wi-Fi or Bluetooth.
- Measuring end-to-end lag with instruments; moving the console to USB-Serial-JTAG.
- Moving to `esp_tinyusb` 3.x.
- A PCB or enclosure.

## Tasks for the builder (Volt)

1. Add `core/include/nes_pad.h` and `core/src/nes_pad.c` with everything in "Fixed decisions" and features
   1–3, plus `nes_rate_t` and `app_status_colour` (the latter can live in `app_core.c`). Add the `.c` to both
   `host/CMakeLists.txt` and `src/CMakeLists.txt`.
2. Write `host/test_nes_pad.c` covering criteria 5 and 9–27 (fake CD4021 included); register it as CTest
   `nes_pad`. Get the tests green before touching `src/`.
3. Add `src/idf_component.yml` (`espressif/esp_tinyusb: "^2.0.1~1"`) and `CONFIG_TINYUSB_HID_COUNT=1`.
   Copy the descriptor and callback skeleton from the local
   `~/.platformio/packages/framework-espidf/examples/peripherals/usb/device/tusb_hid/main/tusb_hid_example_main.c`;
   change `bInterval` to `NES_HID_POLL_MS`.
4. Add `src/nes_pad_gpio.c/.h` (GPIO setup with `driver/gpio.h`, the `nes_io_t` callbacks), `src/usb_hid.c/.h`,
   and rewrite `src/main.c`: 1 kHz pad task, LED task, 1 s rate log. Pins in `src/board.h`.
5. Run `pio run` in PowerShell until it is clean, then the tests once more.
6. Update `hardware/WIRING.md` and `README.md` (criteria 6, 28, 29). Report as "builds and passes the PC
   tests"; nothing here has been seen on a board.
