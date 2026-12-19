/* Every pin this firmware uses. Keep hardware/WIRING.md in step with this file. */
#pragma once

/* Onboard addressable RGB LED (WS2812). ESP32-S3-DevKitC-1 v1.0 uses GPIO48, v1.1 uses GPIO38. */
#define BOARD_RGB_LED_GPIO 48

/* Onboard BOOT button, active low (pressing it pulls the pin to GND). GPIO0 is a strapping pin: it is
 * only ever read as an input with the pull-up on, never driven, so the board still boots normally. */
#define BOARD_BOOT_BUTTON_GPIO 0
