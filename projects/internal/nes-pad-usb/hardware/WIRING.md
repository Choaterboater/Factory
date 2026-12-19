# Wiring: nes-pad-usb

Board: **ESP32-S3-DevKitC-1**. Every pin below is defined in `src/board.h`; change both together.

The NES controller needs five wires. **Power the pad from 3V3, never 5 V.** The pad's CD4021 shift register
drives DATA at its own supply voltage, so a pad on 5 V would put 5 V on GPIO6. The CD4021B is rated from 3 V,
so at 3.3 V it needs no level shifter.

| Signal | GPIO | NES plug pin | Usual wire colour (Nintendo pad) | Direction | Notes |
|--------|------|--------------|----------------------------------|-----------|-------|
| 3V3 | 3V3 pin | 7 (+5V on a console) | white | power | **3V3, never 5 V.** |
| GND | GND pin | 1 | brown | ground | |
| LATCH | 4 | 3 (OUT0 / strobe) | orange | S3 → pad | Idles low; 12 µs high pulse per read. `BOARD_NES_LATCH_GPIO` |
| CLOCK | 5 | 2 (CLK) | red | S3 → pad | Idles low; 15 pulses of 6 µs high / 6 µs low. `BOARD_NES_CLOCK_GPIO` |
| DATA | 6 | 4 (D0) | yellow | pad → S3 | Internal pull-up on, so no pad reads as all 1s ("none"). `BOARD_NES_DATA_GPIO` |
| RGB LED data | 48 | — | — | onboard | Onboard WS2812. Nothing to wire. DevKitC-1 v1.1 boards use GPIO38: change `BOARD_RGB_LED_GPIO`. |

Pins 5 and 6 of the plug are not used by a standard pad. Wire colours differ between cables and clones, so check
each wire against the plug pin with a multimeter before you power it.

NES controller plug, looking into the connector on the console (or at the front of the pad's plug,
mirror-imaged):

```
   .-
   | 1 \        1 GND        5 (unused)
   | 2  7 |     2 CLOCK      6 (unused)
   | 3  6 |     3 LATCH      7 power (+5V on a console; wire it to 3V3 here)
   | 4  5 |     4 DATA
   '------'
```

GPIO4, 5 and 6 are plain GPIOs: they are not strapping pins (0, 3, 45, 46), not USB (19, 20) and not taken
by flash or PSRAM (26 to 37).

## Power and USB: two cables

The S3 has a single internal USB PHY. TinyUSB (the gamepad) takes it, so the board's two USB ports do
different jobs:

- **USB** port (GPIO19/20, the S3's native USB): this is **the gamepad**. Plug it into the PC that plays.
- **UART** port (CP2102 bridge): **flashing and the serial log** (`pio run -t upload -t monitor`). The log
  prints `reads=<n> reports=<n> pad=<none|official|other>` once a second.

On the bench, use both cables. In normal use only the **USB** port is needed: it powers the board too.

## Checked on a real board

Nothing yet. Add a dated line here each time a wire or pin is confirmed on hardware, using the "Check on the
board" list in `README.md`.
