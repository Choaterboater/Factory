/* board.h - GPIO map for the NES Cart Jukebox carrier board (ESP32-S3-DevKitC-1 N16R8).
 * See hardware/WIRING.md for the full schematic description. */
#pragma once

/* Cart data bus D0-D7 via 74LVC8T245 (A side 3.3 V, B side 5 V). Must be contiguous. */
#define PIN_D0          4   /* D0..D7 = GPIO4..GPIO11 */
#define PIN_DATA_SHIFT  4
#define PIN_BUS_DIR     18  /* 74LVC8T245 DIR: 0 = cart->ESP (B->A), 1 = ESP->cart */

/* Address A0-A14 via two daisy-chained 74HCT595 (5 V) on SPI2 */
#define PIN_ADDR_MOSI   12
#define PIN_ADDR_SCK    13
#define PIN_ADDR_LATCH  14  /* RCLK */

/* Control lines via 74AHCT125 buffer (5 V outputs) */
#define PIN_ROMSEL_N    15  /* /ROMSEL: low = PRG ROM ($8000-$FFFF) selected */
#define PIN_M2          16  /* CPU clock phase 2 */
#define PIN_RW          17  /* 1 = read, 0 = write */

/* Slot power + detect */
#define PIN_CART_PWR    21  /* drives P-MOSFET gate through NPN: 1 = cart powered */
#define PIN_CART_DETECT 47  /* slot microswitch to GND, internal pull-up: 0 = cart inserted */

/* I2S to MAX98357A */
#define PIN_I2S_BCLK    38
#define PIN_I2S_LRCK    39
#define PIN_I2S_DOUT    40

/* Buttons to GND, internal pull-ups */
#define PIN_BTN_PREV    1
#define PIN_BTN_PLAY    2
#define PIN_BTN_NEXT    42

#define AUDIO_RATE      44100
