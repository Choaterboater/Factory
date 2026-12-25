# Wiring: factory-status-light

Board: **ESP32-S3-DevKitC-1**. Every pin below is defined in `src/board.h`; change both together.

| Signal | GPIO | Connects to | Notes |
|--------|------|-------------|-------|
| RGB LED data | 48 | Onboard WS2812 | Nothing to wire. DevKitC-1 v1.1 boards use GPIO38: change `BOARD_RGB_LED_GPIO`. |
| Console UART0 TX | 43 | Onboard USB-to-UART bridge (port marked **UART**) | Nothing to wire. `BOARD_CONSOLE_UART_TX_GPIO`. Carries the `ESP_LOG` output to the PC. |
| Console UART0 RX | 44 | Onboard USB-to-UART bridge (port marked **UART**) | Nothing to wire. `BOARD_CONSOLE_UART_RX_GPIO`. Receives the status lines from `tools/status_bridge.py`. |
| BOOT button | 0 | Onboard **BOOT** button to GND | Nothing to wire. `BOARD_BOOT_BUTTON_GPIO`. Input, internal pull-up, active low; a press acknowledges the magenta count. Strapping pin: holding BOOT **during reset** enters download mode, so press it only after the light is on. |

UART0 runs at 115200 baud, 8N1 (`BOARD_CONSOLE_UART_BAUD`, `CONFIG_ESP_CONSOLE_UART_BAUDRATE`).

## Power and USB

- Plug the USB cable into the port marked **UART**: it flashes the board, carries the serial log, and
  is where the bridge sends status lines. Do not use the port marked **USB** (native USB-Serial-JTAG):
  opening it from the PC can reset the chip.
- The ESP32-S3 is a 3.3 V part. Never put 5 V on a GPIO; use a level shifter for 5 V devices.

## Checked on a real board

Nothing yet. Add a dated line here each time a wire or pin is confirmed on hardware.
