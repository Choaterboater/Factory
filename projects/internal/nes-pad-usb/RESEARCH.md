# RESEARCH: nes-pad-usb

An NES controller becomes a USB HID gamepad on an ESP32-S3-DevKitC-1 (ESP-IDF via PlatformIO).

## How this was researched

**`research/` came back empty.** Reddit and Bluesky returned 403, X and Firecrawl were skipped (no keys),
and Hacker News, GitHub and Stack Overflow found 0 items in the 30-day window (see `research/SOURCES.md`).
NES-to-USB is an old, settled niche, so a month with no posts is expected. Everything below comes from my
own web searches, the nesdev wiki, Espressif's docs and component registry, and the **ESP-IDF 6.1.1 that
PlatformIO has installed on this machine** (`~/.platformio/packages/framework-espidf`, package 3.60101).
For the build step, that last source matters most.

## Who wants this and why

- **Emulator and MiSTer players with original pads.** They want the real NES feel with no added lag. The
  libretro "input lag investigation" thread shows people measuring adapters down to the millisecond.
  One adapter's poll setting moved average lag from 4 ms to 0.5 ms
  ([libretro forum](https://forums.libretro.com/t/an-input-lag-investigation/4407/524)).
- **DIY builders.** Today the default is an Arduino Pro Micro running DaemonBite. Its README sells the
  build on "very low lag", and the parts are a Pro Micro and an NES extension cable
  ([DaemonBite NES README](https://code.moparisthebest.com/mirror/DaemonBite-Retro-Controllers-USB/src/commit/43c600592310bdeaaaff8824024ecc477afb2852/NESControllersUSB/README.md)).
  An ESP32-S3 devkit is the board many makers already own, and it has native USB.
- **Us (internal).** This is a small reference project for TinyUSB HID on the S3, with logic tested on
  the PC. Later firmware jobs (other retro pads, the jukebox's input) can reuse it.

## Pain points and feature requests

| # | Pain point | Evidence |
|---|------------|----------|
| 1 | **Lag.** Users judge adapters on it, and the good ones poll at 1000 Hz. | [libretro thread](https://forums.libretro.com/t/an-input-lag-investigation/4407/524); DaemonBite arcade fork measured 0.74 ms avg / 1.28 ms max at 1 ms polling ([DaemonBite encoder](https://github.com/antoniovillena/DaemonBiteArcadeEncoder)); GP2040-CE advertises <1 ms at 1000 Hz ([GP2040-CE](https://github.com/OpenStickCommunity/GP2040-CE)); CH551 port of raphnet's 4NES4SNES reports 1 ms interval ([CH551-4NES4SNES](https://github.com/ishiyakazuo/CH551-4NES4SNES)) |
| 2 | **Ghost presses when nothing is plugged in.** A floating DATA line reads as random buttons. | [digiSNES bug-fix log](https://hackaday.io/project/9770-digisnes/log/216355-bug-fixes) |
| 3 | **Inverted polarity.** The 4021 holds an unpressed button as 1 and a pressed one as 0. Decoders that get this wrong show every button stuck. | [nesdev Standard controller](https://www.nesdev.org/wiki/Standard_controller) |
| 4 | **Clone pads behave differently.** After the 8th bit, official pads read 1 at the CPU (raw line 0), but third-party pads "may report other values". Turbo pads toggle at 15–30 Hz. | [nesdev Standard controller](https://www.nesdev.org/wiki/Standard_controller) |
| 5 | **D-pad reported as a hat on one device and as axes on another** breaks emulator mappings. Some NES-style USB pads use axes and others a hat. | [RetroPie forum](https://retropie.org.uk/forum/post/127482), [Microsoft DirectInput/XUSB](https://learn.microsoft.com/en-ie/Windows/Win32/xinput/directinput-and-xusb-devices), [parallel-launcher #34](https://gitlab.com/parallel-launcher/parallel-launcher/-/issues/34) |
| 6 | **Generic HID (DirectInput) pads don't work in XInput-only PC games** without Steam's "generic controller" setting or x360ce. | [Steam forum (Brigador)](https://steamcommunity.com/app/274500/discussions/1/1368380934239127393), [PC Gamer](https://pcgamer.com/how-to-use-old-directinput-controllers-in-new-xinput-games), [MS: XInput vs DirectInput](https://learn.microsoft.com/en-ie/Windows/Win32/xinput/xinput-and-directinput) |
| 7 | **5 V on a 3.3 V GPIO.** A pad powered from 5 V drives 5 V onto DATA. | [RetroPie forum](https://retropie.org.uk/forum/post/67075) (this is why our job powers the pad from 3.3 V) |
| 8 | **Commercial adapters are one pad only and not tested for lag.** Reviews are mostly affiliate listicles. | [RetroPie forum (Mayflash)](https://retropie.org.uk/forum/post/202483) |

## Existing tools

| Tool | Key features | Weaknesses |
|------|--------------|------------|
| **raphnet NES/SNES to USB** (and its CH551 port) | 1 ms polling, updatable firmware, config tool; on Linux it avoided a bug that RetroUSB's adapter had ([MiSTer forum](https://www.misterfpga.org/viewtopic.php?p=5382)) | Paid, closed hardware; HID only (no XInput) |
| **DaemonBite Retro Controllers USB** (Pro Micro, ATmega32u4) | Open source, cheap, measured sub-ms lag, D-pad on axes | AVR/Arduino only, no tests, no presence detection |
| **GP2040-CE** (RP2040) | 13 output modes (XInput, Switch, PS, D-Input, keyboard), web configurator, <1 ms | Built for arcade buttons on GPIOs; I found no NES shift-register input path |
| **8BitDo Retro Receiver for NES** | Wireless, XInput on PC | Goes into the console, not a reader for original wired pads; wireless lag varies |
| **Mayflash NES/SNES adapter** | Cheap, plug and play | One pad, no lag data, mixed reviews |
| **`manuel-alvarez-alvarez/esp-hid-gamepad`** (ESP component) | TinyUSB gamepad wrapper for S2/S3, 1000 Hz default | Third-party; we don't need a dependency for one report descriptor |

**Why build our own:** none of these is ESP32-S3 + ESP-IDF with decode logic that can be tested on a PC.
The S3's native USB makes it a one-board build. This is a small project. Nothing here needs to beat raphnet
on features, only to match it on lag and correctness.

## Technical facts the plan and build steps need (checked, not guessed)

1. **TinyUSB is not inside ESP-IDF 6.1.1.** The installed `components/` has no tinyusb. Add a managed
   component: `src/idf_component.yml` with `espressif/esp_tinyusb`. The bundled example
   `examples/peripherals/usb/device/tusb_hid` pins **`^2.0.1~1`**. The registry's latest is **3.0.1** (needs
   IDF ≥ 5.3, so either works). **Recommendation: pin `^2.0.1~1` like the bundled example**, so the API
   matches local reference code. If someone moves to 3.x: Slave mode is removed, the app must **not** define
   `tud_suspend_cb`/`tud_resume_cb`, and the serial string now comes from the eFuse MAC.
   ([registry](https://components.espressif.com/components/espressif/esp_tinyusb))
2. **2.x API** (from the bundled example): `tinyusb_config_t c = TINYUSB_DEFAULT_CONFIG();`, then
   `c.descriptor.device = NULL; c.descriptor.full_speed_config = …; c.descriptor.string = …;
   c.descriptor.string_count = …;`, then `tinyusb_driver_install(&c)`. Implement
   `tud_hid_descriptor_report_cb`, `tud_hid_get_report_cb` and `tud_hid_set_report_cb`. Set
   **`CONFIG_TINYUSB_HID_COUNT=1`** in `sdkconfig.defaults` (default 0 means no HID). There is no default
   HID config descriptor, so we must supply one.
3. **The bundled example uses `bInterval = 10`** in `TUD_HID_DESCRIPTOR(..., 16, 10)`. That polls at
   100 Hz. **We need `bInterval = 1`** to get the 1 kHz the job promises. This is the single most likely
   way to ship a "laggy" adapter by accident.
4. **The PHY is shared.** USB-OTG (TinyUSB) and USB-Serial-JTAG share the S3's single internal PHY, so
   only one runs at a time ([esp-usb docs](https://docs.espressif.com/projects/esp-usb/en/latest/esp32s3/usb_device.html)).
   On the DevKitC-1 this means the HID gamepad appears on the port marked **USB** (GPIO19/20).
   Flashing and logs stay on the port marked **UART** (CP2102 bridge, console on UART0). Bench use needs
   **two cables**, and WIRING.md and the README must say so. Don't move the console to USB-Serial-JTAG.
5. **VID/PID defaults:** Espressif's VID plus a TinyUSB default PID (`CONFIG_TINYUSB_DESC_USE_ESPRESSIF_VID`
   and `_USE_DEFAULT_PID`, both on by default). That's fine for an internal device. Set the product string
   to "NES Pad USB". Don't borrow another vendor's VID/PID.
6. **Controller protocol** ([nesdev](https://www.nesdev.org/wiki/Standard_controller)): bit order is
   **A, B, Select, Start, Up, Down, Left, Right**. Raw DATA is **low = pressed**. The shift happens on
   CLK's rising edge, and while latch is high the register keeps reloading. Raw bits 9+ on an **official**
   pad are **0** (the 4021's serial-in is tied to GND). With a pull-up and **no pad connected**, every bit
   reads **1**. nesdev gives no µs timing. Conservative bit-banging (latch ≈12 µs, then ~6 µs CLK half
   periods via `esp_rom_delay_us`) costs about 200 µs per 16-bit read, which fits easily in 1 ms. The
   CD4021B is rated from 3 V, so an original pad at 3.3 V gives 3.3 V-level DATA with no level shifter.
7. **Pins:** use plain GPIOs that avoid strapping pins (0, 3, 45, 46), USB (19, 20) and flash/PSRAM (26–37).
   For example **GPIO4 = LATCH, GPIO5 = CLOCK, GPIO6 = DATA** (input with the internal pull-up enabled). Put
   them in `src/board.h` and `hardware/WIRING.md` together. The five wires are 3V3, GND, LATCH, CLOCK and DATA.

## Recommendations (what we must build)

1. **Real 1 kHz end to end.** Use `bInterval = 1` and read the pad once per 1 ms tick (FreeRTOS is already at
   1000 Hz, so `vTaskDelayUntil` works; an `esp_timer` periodic is also fine). Send the report right after
   the read, when `tud_hid_ready()`. Sending only on change is enough; HID needs no keep-alive. Add a debug log
   counter of reads/s and reports/s so a person with the board can confirm the rate.
2. **Pure decode in `core/`, fully tested on the PC.**
   - `nes_decode(raw16)`: inverts the polarity into an 8-bit button mask in nesdev order.
   - Presence detection: an official pad has raw bit 9 = 0. All 16 bits = 1 means "no pad". Anything else
     means "pad of unknown type, trust the first 8 bits". Never fail closed on clones.
   - While no pad is present, report all buttons released. This fixes ghost presses (pain point 2).
   - Tests cover every button alone, all pressed, polarity, unplugged, official vs clone tail bits, and
     turbo toggling.
3. **Low-latency debounce, or none.** If we debounce, make it **eager**: a change is reported on the first
   sample, then further changes to that button are ignored for a short window. The window must be
   **≤ 5 ms**, because turbo pads toggle at 15–30 Hz (33–66 ms per cycle) and a longer window would eat
   turbo presses. The debouncer is a `core/` state machine that takes `now_ms` as an argument, with tests
   for bounce suppression, zero added press latency, and turbo pass-through.
4. **One fixed, documented HID report.** Gamepad usage, **X/Y axes for the D-pad** (−127/0/+127, matching
   DaemonBite and the common NES-style USB pads, so existing RetroArch habits carry over) plus **4 buttons**
   (B, A, Select, Start, in a documented order). Pack the report in `core/` (`nes_to_report()`) and test the
   bytes. If both Left and Right ever arrive (worn or clone pads), report centre for that axis. Write the
   mapping table in the README.
5. **Honest wiring and two-port docs.** WIRING.md lists the five wires (pad powered from **3V3, never 5V**),
   the pin choices, and that the gamepad is on the **USB** port while flashing and logs are on **UART**.
   The README gets a "needs a board" checklist: enumerates as a gamepad (joy.cpl / `jstest` / gamepad-tester),
   every button maps correctly, unplug leaves no ghost presses, the rate log shows ~1000/s, and an
   original pad works at 3.3 V.
6. **Out of scope for v1, noted in the README:** XInput mode (needs a vendor-class descriptor, not HID;
   until then, Windows users turn on Steam's "generic gamepad" support or use x360ce, see pain point 6), a
   second pad, SNES pads (same protocol with 16 bits, so a cheap follow-up idea), and a keyboard mode.

## Sources

- [nesdev: Standard controller](https://www.nesdev.org/wiki/Standard_controller) · [nesdev: Controller port pinout](https://nesdev.org/wiki/Controller_port_pinout)
- [Espressif esp_tinyusb registry](https://components.espressif.com/components/espressif/esp_tinyusb) · [ESP-USB device stack docs (S3)](https://docs.espressif.com/projects/esp-usb/en/latest/esp32s3/usb_device.html) · [ESP-IDF v6.0 USB device docs](https://docs.espressif.com/projects/esp-idf/en/v6.0/esp32s3/api-reference/peripherals/usb_device.html) · [USB Serial/JTAG console](https://docs.espressif.com/projects/esp-idf/en/v5.3.2/esp32s3/api-guides/usb-serial-jtag-console.html)
- Local: `framework-espidf` 6.1.1, `examples/peripherals/usb/device/tusb_hid` (`main/idf_component.yml`, `tusb_hid_example_main.c`)
- [libretro input lag investigation](https://forums.libretro.com/t/an-input-lag-investigation/4407/524) · [DaemonBite NES README](https://code.moparisthebest.com/mirror/DaemonBite-Retro-Controllers-USB/src/commit/43c600592310bdeaaaff8824024ecc477afb2852/NESControllersUSB/README.md) · [DaemonBite Arcade Encoder](https://github.com/antoniovillena/DaemonBiteArcadeEncoder) · [GP2040-CE](https://github.com/OpenStickCommunity/GP2040-CE) · [CH551-4NES4SNES](https://github.com/ishiyakazuo/CH551-4NES4SNES) · [esp-hid-gamepad](https://components.espressif.com/components/manuel-alvarez-alvarez/esp-hid-gamepad/versions/3.1.0/readme)
- [digiSNES bug fixes](https://hackaday.io/project/9770-digisnes/log/216355-bug-fixes) · [RetroPie: NES socket on a Pi](https://retropie.org.uk/forum/post/67075) · [RetroPie: Mayflash](https://retropie.org.uk/forum/post/202483) · [RetroPie: D-pad axes](https://retropie.org.uk/forum/post/127482) · [MiSTer forum](https://www.misterfpga.org/viewtopic.php?p=5382)
- [Steam forum: generic controllers](https://steamcommunity.com/app/274500/discussions/1/1368380934239127393) · [PC Gamer: DirectInput in XInput games](https://pcgamer.com/how-to-use-old-directinput-controllers-in-new-xinput-games) · [Microsoft: XInput and DirectInput](https://learn.microsoft.com/en-ie/Windows/Win32/xinput/xinput-and-directinput) · [Microsoft: DirectInput and XUSB devices](https://learn.microsoft.com/en-ie/Windows/Win32/xinput/directinput-and-xusb-devices)
