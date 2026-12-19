# Hardware: ESP32-S3 + NES 72-pin slot + speaker

> **Before you power anything:** check every connection with a multimeter on a donor/junk cart first.
> The NES cart side is **5 V** and the ESP32-S3 GPIOs are **3.3 V and not 5 V tolerant**. Every
> signal crosses a level shifter as listed below. A wrong pin can kill the ESP32 or the cart.

## Block diagram

```
                 +5V (USB-C PD or 5V/2A) ──┬───────────── MAX98357A VIN ── 3 W 4 Ω speaker
                                            │
                                     P-MOSFET (AO3401) ◄── NPN ◄── GPIO21 CART_PWR
                                            │ (switched +5V_CART)
                                            ▼
 ESP32-S3-DevKitC-1 N16R8        ┌───────────────────────────────┐
  GPIO12 MOSI ─┐                 │  NES 72-pin slot (2.50 mm!)   │
  GPIO13 SCK  ─┼─► 2× 74HCT595 ─►│  CPU A0-A14                   │
  GPIO14 LATCH─┘   (5 V)         │                               │
  GPIO4-11 D0-7 ◄─► 74LVC8T245 ◄►│  CPU D0-D7                    │
  GPIO18 DIR  ──►  (A=3V3 B=5V)  │                               │
  GPIO15 /ROMSEL ┐               │  /ROMSEL (50)                 │
  GPIO16 M2      ├─► 74AHCT125 ─►│  M2 (38)                      │
  GPIO17 R/W     ┘   (5 V)       │  R/W (14)                     │
  GPIO47 ◄── slot microswitch    └───────────────────────────────┘
  GPIO38/39/40 ─► MAX98357A BCLK/LRC/DIN
  GPIO1/2/42 ◄── PREV / PLAY / NEXT buttons (to GND)
```

## NES 72-pin connector: the pins we use

From the [NESdev wiki: Cartridge connector](https://www.nesdev.org/wiki/Cartridge_connector). Pins 1-36 are
on the **label side** of the cart, pins 37-72 on the back, and pin 1 sits opposite pin 37. **The pitch is
2.50 mm, not 2.54 mm**, so a generic 0.1" card-edge connector will not fit. Use a replacement NES 72-pin
slot, sold for front-loader repairs and repro boards.

| Cart pin | Signal | Goes to |
|---|---|---|
| 1, 72 | GND | GND |
| 36 | +5V | +5V_CART (switched) |
| 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2 | CPU A0 … A11 | 74HCT595 #1 Q0-Q7 (A0-A7), #2 Q0-Q3 (A8-A11) |
| 39, 40, 41 | CPU A12, A13, A14 | 74HCT595 #2 Q4, Q5, Q6 (Q7 unused) |
| 49, 48, 47, 46, 45, 44, 43, 42 | CPU D0 … D7 | 74LVC8T245 B0 … B7 |
| 14 | CPU R/W | 74AHCT125 out (from GPIO17) |
| 38 | M2 | 74AHCT125 out (from GPIO16) |
| 50 | /ROMSEL | 74AHCT125 out (from GPIO15) + 10 kΩ pull-up to +5V_CART |
| 15 | /IRQ | not connected |
| 70 | CIC +RST | tie to +5V_CART, as the NES-101 does (CIC disabled) |
| 71 | CIC CLK | not connected |
| everything else | PPU / CHR / EXP | not connected (music needs only the CPU side) |

Notes:
- A15 is not on the connector. The cart sees $8000-$FFFF as **/ROMSEL low while M2 is high**. The firmware
  raises M2, then pulls /ROMSEL low, waits 1 µs, samples D0-D7, and releases both. See `firmware/src/cartbus.c`.
- R/W only changes while M2 is low, as on the real CPU. MMC1 needs separate M2 pulses per write, and it gets them.
- Expansion audio (VRC6, MMC5 and so on) does not exist on NES carts: the 72-pin connector has no audio pins.

## GPIO map (`firmware/src/board.h`)

| GPIO | Function | GPIO | Function |
|---|---|---|---|
| 4-11 | D0-D7 (via 8T245 A side) | 21 | cart power enable |
| 12 / 13 / 14 | 595 SER / SRCLK / RCLK | 47 | cart-detect switch (pull-up, low = inserted) |
| 15 | /ROMSEL | 38 / 39 / 40 | I2S BCLK / LRCK / DOUT |
| 16 | M2 | 1 / 2 / 42 | PREV / PLAY / NEXT (pull-up, to GND) |
| 17 | R/W | 18 | 8T245 DIR (0 = cart → ESP) |

The map avoids the strapping pins (0, 3, 45, 46), USB (19, 20) and the octal-PSRAM pins (35-37).

## Level shifting

| Direction | Part | Why |
|---|---|---|
| ESP → cart address | 74HCT595 ×2 at 5 V | HCT inputs read 3.3 V as a logic 1 (V_IH 2.0 V), and the outputs swing to full 5 V |
| ESP → cart control | 74AHCT125 at 5 V | same reason, and it is fast (~5 ns) |
| data, both ways | 74LVC8T245 (VCCA = 3.3 V, VCCB = 5 V) | proper dual-supply translator. DIR is referenced to VCCA. Tie /OE low |

Do not use a 3.3 V-only 74LVC245 to *drive* the cart. Some mapper ASICs need 3.5 V for a logic 1.

## Cart power and hot-swap

- The cart's +5 V passes through a P-MOSFET (AO3401, gate pulled up to 5 V and pulled down by an NPN
  from GPIO21). The firmware powers the cart only while dumping, which takes under 0.1 s for NROM. It then
  plays from the RAM copy, so pulling the cart mid-song is harmless.
- The slot microswitch (or a spare cart-sense leaf) goes to GPIO47.
- Put 100 nF next to every logic IC, plus 47 µF on +5V_CART.

## Bill of materials (about $25-35)

Links checked 2026-12-10. DigiKey links are keyword searches, so they keep working when stock or part IDs change.
Pick the **through-hole (DIP)** version wherever you can, because it's easier to use on perfboard.

| Qty | Part | Exact part # | Where to buy | Notes |
|---|---|---|---|---|
| 1 | ESP32-S3 dev board, **N16R8** (16 MB flash / 8 MB PSRAM) | ESP32-S3-DevKitC-1-N16R8 | [Tinytronics](https://www.tinytronics.nl/en/development-boards/microcontroller-boards/with-wi-fi/espressif-esp32-s3-devkitc-1-n16r8-16mb-flash-8mb-psram) · [Waveshare clone (~$10)](https://www.waveshare.com/esp32-s3-dev-kit-n8r8.htm) · [DigiKey N8R8](https://www.digikey.com/en/products/result?keywords=ESP32-S3-DEVKITC-1-N8R8) | DigiKey doesn't stock N16R8, but N8R8 works. If you use N8R8, change `flash_size` in `firmware/platformio.ini` and `sdkconfig.defaults` to 8MB |
| 1 | NES 72-pin cartridge slot (2.50 mm pitch) | NES-001 replacement connector | [eBay search](https://www.ebay.com/sch/i.html?_nkw=nes+72+pin+connector+replacement) · [eBay listing](https://www.ebay.com/itm/72-PIN-CONNECTOR-REPLACEMENT-NINTENDO-NES-CONSOLE-GAME-CARTRIDGE-SLOT-SOCKET-/176054148296) | Front-loader repair part, about $8-12. **Don't use a generic 2.54 mm edge connector** |
| 2 | 74HCT595 shift register (address) | SN74HCT595N (DIP-16) | [DigiKey](https://www.digikey.com/en/products/result?keywords=SN74HCT595N) | Must be **HCT**, not HC |
| 1 | 74LVC8T245 dual-supply level shifter (data) | SN74LVC8T245PWR (TSSOP-24) | [DigiKey](https://www.digikey.com/en/products/result?keywords=SN74LVC8T245PWR) | Only comes in SMD, so you also need the adapter below |
| 1 | TSSOP-24 to DIP adapter board | any 24/28-pin TSSOP breakout | [DigiKey](https://www.digikey.com/en/products/result?keywords=TSSOP-24%20adapter) | Or use a pre-built "8-bit bidirectional level shifter" module **only if it uses the LVC8T245** (not TXB0108 or BSS138) |
| 1 | 74AHCT125 quad buffer (control) | SN74AHCT125N (DIP-14) | [DigiKey](https://www.digikey.com/en/products/result?keywords=SN74AHCT125N) | |
| 1 | MAX98357A I2S 3 W amp breakout | Adafruit #3006 | [Adafruit](https://www.adafruit.com/product/3006) · [Micro Center](https://microcenter.com/product/613583/MAX98357A_I2S_3W_Class_D_Amplifier_Breakout) | $5.95 |
| 1 | 3 W 4 Ω speaker | Adafruit #3351 | [Adafruit](https://www.adafruit.com/product/3351) | $3.95, comes with a JST lead (cut it off and screw it into the amp terminal) |
| 1 | P-MOSFET (cart power switch) | AO3401A (SOT-23) | [DigiKey](https://www.digikey.com/en/products/result?keywords=AO3401A) | SMD, so solder it to a SOT-23 adapter. A through-hole alternative is NDP6020P |
| 1 | NPN transistor | 2N3904 (TO-92) | [DigiKey](https://www.digikey.com/en/products/result?keywords=2N3904) | |
| 5 | Resistors: 10 kΩ ×4, 1 kΩ ×1 | 1/4 W | [DigiKey 10k](https://www.digikey.com/en/products/result?keywords=CFR-25JB-52-10K) · [1k](https://www.digikey.com/en/products/result?keywords=CFR-25JB-52-1K) | Or any resistor kit |
| 3 | 6 mm tactile buttons | PREV / PLAY / NEXT | [DigiKey](https://www.digikey.com/en/products/result?keywords=6mm%20tactile%20switch%20through%20hole) | |
| 1 | Microswitch (cart detect) | small lever switch | [DigiKey](https://www.digikey.com/en/products/result?keywords=snap%20action%20switch%20lever) | |
| 6 | 100 nF ceramic caps | 1 next to each IC | [DigiKey](https://www.digikey.com/en/products/result?keywords=100nF%20ceramic%20capacitor%20through%20hole) | |
| 2 | 47 µF electrolytic caps | 16 V or higher | [DigiKey](https://www.digikey.com/en/products/result?keywords=47uF%2016V%20electrolytic) | |
| 1 | Perfboard + wire | | [DigiKey](https://www.digikey.com/en/products/result?keywords=perfboard) | |
| 1 | USB-C 5 V supply, ≥2 A | | any phone charger | The dev board's USB-C port can power everything for a first test |

## Bring-up checklist

Before flashing the jukebox firmware, run the self-test (`firmware/selftest/selftest_main.c`), which runs the steps below in code:
`cd firmware && pio run -e selftest -t upload -t monitor`. It checks the ESP-side data pins, buttons, audio, cart detect,
cart power, A0-A14/M2/ROMSEL (counter + walking-one for a probe), then, with a cart in, read stability, stuck or bridged
D0-D7, A0-A13 decode, vectors and the PRG CRC. It ends with a PASS/FAIL table. Answer manual rows with PLAY = yes and NEXT = no,
or type y/n/s on the monitor. Fix the first FAIL row before anything else.

1. With no cart and the ESP32 off, power 5 V and check that +5V_CART is 0 V, then turns on when GPIO21 is driven high.
2. With the ESP32 on and no cart, use the monitor to confirm the slot address pins follow `set_addr()`.
   Probe with a logic analyser: a 5 V swing on A0-A14, /ROMSEL and M2.
3. Insert the cart (a cheap NROM game: *Excitebike*, *Balloon Fight*, *Ice Climber*, *Donkey Kong*).
   The monitor log prints `PRG 16384|32768 bytes crc32=…`. Compare it with the No-Intro PRG CRC. A mismatch
   usually means a data or address line is swapped or the wait is too short.
4. If the CRC is not in `carts.json`, the box beeps twice. Add the game using `docs/DISCOVERY.md`.
