PASS

# REVIEW: nes-pad-usb

Sentinel, 2026-12-18. I reviewed the code against `SPEC.md` (features 1–6, acceptance criteria 1–29) and
changed no code. **Scope:** the firmware builds and passes the PC tests. Nobody has flashed it on a board, and
the SPEC's "Check on the board" list is still open.

## What I checked

- `core/src/nes_pad.c` line by line against "Fixed decisions":
  - `nes_shift_in` (lines 5–25) matches the specified timing: LATCH 12 µs, then 6 µs, then 16 reads with 15
    CLOCK pulses of 6 µs high and 6 µs low.
  - `nes_decode` and `nes_presence` (27–37) match the spec.
  - The debouncer (53–68) passes a change on the first sample and uses a wrap-safe `(uint32_t)(now - c) < 5`
    lockout per button. It also clears expired locks, so a button left alone for 49 days can't look locked
    after the clock wraps.
  - `nes_to_report` (70–79) gives 0 on the X axis for Left+Right and 0 on the Y axis for Up+Down, and maps
    bit0 = B, bit1 = A.
  - The 43-byte descriptor (81–104) has exactly the items listed in the spec.
  - The pipeline (115–127) forces the mask to 0 when presence is NONE. It returns true until a report is
    marked sent, then whenever the report differs from the last one sent.
  - `nes_rate_tick` (151–158) is wrap-safe.
- `src/main.c`: the pad task uses `xTaskDelayUntil(…, 1)` (line 42) and only calls `nes_pad_sent` after
  `usb_hid_send` returns true (lines 52–55). A dropped release is therefore retried on the next tick, so a
  button can't stay stuck. The LED runs in its own priority-1 task every 10 ms, and presence is passed to it
  through an atomic.
- `src/usb_hid.c`:
  - `TUD_HID_DESCRIPTOR(…, NES_HID_POLL_MS)` is at lines 35–36.
  - The strings are "Factory" and "NES Pad USB". I checked them against the component's default device
    descriptor in `usb_descriptors.c` (Espressif VID; iManufacturer 1, iProduct 2, iSerial 3), which this
    code uses through `device = NULL`.
  - `usb_hid_send` checks `tud_mounted() && tud_hid_ready()` before `tud_hid_report`.
- `src/nes_pad_gpio.c` uses `driver/gpio.h` and `esp_rom_delay_us`. Both lines are driven low before
  `gpio_config`, so neither glitches high at boot. DATA has the internal pull-up on.
- `src/board.h` has pins 4, 5 and 6, which are not strapping, USB or flash pins. `src/CMakeLists.txt` lists
  every new `.c` file and its components. `src/idf_component.yml` has `^2.0.1~1`. `sdkconfig.defaults` has
  both required lines.
- Docs: `hardware/WIRING.md` covers 3V3 (never 5 V), the NES plug pins and the USB/UART ports. The README has
  the mapping table, the bench list and the out-of-scope list, and says "builds and passes the PC tests".

## Commands run

```
Remove-Item host/build; cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure
  -> 100% tests passed out of 4 (core, nes_pad, acceptance, static_checks)
.pio/build/esp32s3/firmware.bin present (239 312 bytes, from the pio run recorded in GATES.md / TESTS.md)
```

I reused the planted-bug run in `TESTS.md` (20 mutants, each caught) and did not repeat it.

## Problems

None.

## Later

1. The spec asks for `tud_mount_cb` to call `nes_pad_init`. esp_tinyusb 2.x defines `tud_mount_cb` itself
   (`managed_components/espressif__esp_tinyusb/tinyusb.c:62`), so the code does the same thing another way:
   it uses `TINYUSB_EVENT_ATTACHED`, which raises a flag that the pad task consumes (`usb_hid.c:49`, `usb_hid.c:119`,
   `main.c:43`). The comment at `usb_hid.c:43-44` documents this. It is a sound deviation, but someone should
   record it in SPEC.md the next time it is edited.
2. When the device is unmounted or suspended, `usb_hid_send` fails every tick, so the pipeline keeps
   reporting "changed" and retries 1000 times a second. That is harmless and cheap. Remote wakeup on a button
   press is not implemented, and the spec does not ask for it.
3. The pad task (core 0, priority 6) busy-waits about 200 µs per ms, which is about 20 % of core 0. That is
   fine for this firmware. If Wi-Fi or other core-0 work is ever added, switch to RMT or dedicated GPIO.
4. The CI `firmware` job caches `~/.platformio` using only `platformio.ini` as the key. The first run
   downloads ESP-IDF, which is slow but correct.
5. The board-only items (enumeration, `bInterval 1` in `usbview`, original pad on 3.3 V, turbo pads) are
   open, as SPEC.md and the README say. Record the results in `hardware/WIRING.md` "Checked on a real board".
