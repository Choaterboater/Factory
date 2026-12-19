# Wiring: ha-mqtt-button

Board: **ESP32-S3-DevKitC-1**. Every pin below is defined in `src/board.h`; change both together.

| Signal | GPIO | Connects to | Notes |
|--------|------|-------------|-------|
| RGB LED data | 48 | Onboard WS2812 | Nothing to wire. DevKitC-1 v1.1 boards use GPIO38: change `BOARD_RGB_LED_GPIO`. |
| BOOT button | 0 | Onboard BOOT button | Nothing to wire. Strapping pin: read only as an input with the internal pull-up, active low, never driven. Do not hold BOOT while resetting, or the chip enters download mode. |

## Power and USB

- Plug the USB cable into the port marked **UART**: it flashes the board and carries the serial log.
- The ESP32-S3 is a 3.3 V part. Never put 5 V on a GPIO; use a level shifter for 5 V devices.

## Checked on a real board

Nothing yet. Add a dated line here each time a wire or pin is confirmed on hardware, and record the
results of the "Check on the board" list in `README.md` (B1 to B7) the same way, e.g.
`2027-01-05 B3 pass: one event per press, one for a 5 s hold (name)`.
