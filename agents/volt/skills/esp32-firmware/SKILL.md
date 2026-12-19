---
name: esp32-firmware
description: Build and test ESP32-S3 firmware with PlatformIO and ESP-IDF.
tags: [esp32, esp32-s3, esp-idf, platformio]
---

1. Start from the firmware-esp32 template: core/ is plain C (no ESP headers), src/ is the ESP-IDF app, host/ holds the PC tests for core/.
2. Put every decision (state machines, parsing, timing maths, colour and level maths) in core/ and cover it in host/test_core.c; src/ only reads pins and radios and calls core/.
3. `pio run` must build with no warnings you added; the host tests must pass with cmake + ctest.
4. Pins and peripherals go in src/board.h and hardware/WIRING.md together. Use the ESP-IDF 5+ driver APIs (esp_driver_gpio, esp_driver_rmt, esp_driver_i2c...), declared in src/CMakeLists.txt REQUIRES.
5. Wi-Fi names, passwords and hosts come from menuconfig or NVS, never from committed source.
6. No board is wired to this PC by default: never claim it works on hardware. README says how to flash (`pio run -t upload -t monitor`) and what the user should see when it works.
