# {{project_title}}

{{description}}

Customer: **{{customer}}** · Template: `firmware-esp32` (ESP32-S3, PlatformIO + ESP-IDF)

## Quick start

```sh
pio run                          # build the firmware
pio run -t upload -t monitor     # flash the board and watch its log (USB port marked UART)
```

Out of the box the onboard RGB LED pulses like a heartbeat.

| Task | Command |
|------|---------|
| Build | `pio run` |
| PC tests | `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` |
| Flash | `pio run -t upload` |
| Serial log | `pio device monitor` |

The PC tests need CMake and a C compiler (MSVC, gcc or clang). They do not need the board.

In the factory dashboard, this project's build page has **Flash** and **Monitor** buttons that do the
same over USB.

## Layout

```
core/       logic with no ESP-IDF headers: builds on the PC and on the board
host/       PC tests for core/ (CMake + CTest)
src/        ESP-IDF app: main.c, led.c (onboard RGB LED), board.h (every pin)
hardware/   WIRING.md: what connects to which pin
```

## What is checked where

The build and the PC tests run on every change. Nothing here proves the firmware works on a real board:
flash it and note what you saw in `hardware/WIRING.md`.
