# Wiring: {{project_title}}

Board: **ESP32-S3-DevKitC-1**. Every pin below is defined in `src/board.h`; change both together.

| Signal | GPIO | Connects to | Notes |
|--------|------|-------------|-------|
| RGB LED data | 48 | Onboard WS2812 | Nothing to wire. DevKitC-1 v1.1 boards use GPIO38: change `BOARD_RGB_LED_GPIO`. |

## Power and USB

- Plug the USB cable into the port marked **UART**: it flashes the board and carries the serial log.
- The ESP32-S3 is a 3.3 V part. Never put 5 V on a GPIO; use a level shifter for 5 V devices.

## Checked on a real board

Nothing yet. Add a dated line here each time a wire or pin is confirmed on hardware.
