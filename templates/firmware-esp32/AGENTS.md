# Agent guide: {{project_title}}

ESP32-S3 firmware for customer `{{customer}}`. PlatformIO with the ESP-IDF framework, board
`esp32-s3-devkitc-1`, C99.

## Commands (run from this directory)

- Install: `pio pkg install`
- Build: `pio run`
- PC tests: `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure`
- Flash and watch: `pio run -t upload -t monitor` (needs the board on USB; the user does this)

## How to extend

- **Logic goes in `core/`**: state machines, parsers, protocol encoders, timing maths. No ESP-IDF or
  FreeRTOS headers there, only `<stdint.h>` and friends, so it builds on the PC. Pass time and inputs in
  as arguments instead of reading them.
- **Every `core/` function gets a test** in `host/test_core.c` (or a new file added to
  `host/CMakeLists.txt`). The tests are the only automatic check of behaviour: there is no board in CI.
- **Hardware goes in `src/`**: one small driver file per device (`led.c` is the model), called from
  `main.c`. Add each new `.c` file and its ESP-IDF component to `src/CMakeLists.txt`.
- **Pins**: define every pin in `src/board.h` and list it in `hardware/WIRING.md` in the same change.
  Check the DevKitC-1 pinout first: GPIO0, 3, 45 and 46 are strapping pins, 19 and 20 are USB, and
  26 to 37 are taken by flash and PSRAM on most modules.
- **Wi-Fi and secrets**: read the SSID, passwords and URLs from Kconfig options or NVS. Never commit
  real credentials; put placeholders in `sdkconfig.defaults`.
- Use the current ESP-IDF driver APIs (`driver/rmt_tx.h`, `driver/gpio.h`, `esp_driver_*` components),
  not the legacy ones.

## Be honest about hardware

Say "builds and passes the PC tests" when that is what you checked. Do not write that something works
on the board unless a person flashed it and told you. Add what still needs a board to the README.

CI for this project lives in the repository root under `.github/workflows/` (path-filtered).
