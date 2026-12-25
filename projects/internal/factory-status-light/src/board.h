/* Every pin this firmware uses. Keep hardware/WIRING.md in step with this file. */
#pragma once

/* Onboard addressable RGB LED (WS2812). ESP32-S3-DevKitC-1 v1.0 uses GPIO48, v1.1 uses GPIO38. */
#define BOARD_RGB_LED_GPIO 48

/* Console UART: the CP210x/CH343 bridge behind the USB port marked UART. The status lines arrive here
 * and the ESP_LOG output leaves here. These are UART0's default pins on the ESP32-S3. */
#define BOARD_CONSOLE_UART_NUM 0
#define BOARD_CONSOLE_UART_TX_GPIO 43
#define BOARD_CONSOLE_UART_RX_GPIO 44
#define BOARD_CONSOLE_UART_BAUD 115200

/* Onboard BOOT button. GPIO0 is a strapping pin: holding the button DURING RESET enters download mode,
 * which is expected. Read only after boot, as an input with the internal pull-up; active low (pressed
 * reads 0). A press acknowledges the "needs you" count (SPEC release 3). */
#define BOARD_BOOT_BUTTON_GPIO 0
