/* Every pin this firmware uses. Keep hardware/WIRING.md in step with this file. */
#pragma once

/* Onboard addressable RGB LED (WS2812). ESP32-S3-DevKitC-1 v1.0 uses GPIO48, v1.1 uses GPIO38. */
#define BOARD_RGB_LED_GPIO 48

/* NES controller, powered from 3V3 (never 5 V). Plain GPIOs: no strapping (0, 3, 45, 46), USB (19, 20) or
 * flash/PSRAM (26..37) pins. */
#define BOARD_NES_LATCH_GPIO 4 /* output, idles low */
#define BOARD_NES_CLOCK_GPIO 5 /* output, idles low */
#define BOARD_NES_DATA_GPIO 6  /* input, internal pull-up on: reads all 1s with no pad plugged in */
