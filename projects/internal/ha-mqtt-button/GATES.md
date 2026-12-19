PASS

# Gates

## install: `pio pkg install` -> exit 0 (2.1s)
```
********************************************************************************
Obsolete PIO Core v6.2.0 is used (previous was 6.2.1)
Please remove multiple PIO Cores from a system:
https://docs.platformio.org/en/latest/core/installation/troubleshooting.html
********************************************************************************
Resolving esp32s3 dependencies...
Already up-to-date.
```

## build: `pio run` -> exit 0 (8.3s)
```
********************************************************************************
Obsolete PIO Core v6.2.0 is used (previous was 6.2.1)
Please remove multiple PIO Cores from a system:
https://docs.platformio.org/en/latest/core/installation/troubleshooting.html
********************************************************************************
Processing esp32s3 (platform: espressif32; board: esp32-s3-devkitc-1; framework: espidf)
--------------------------------------------------------------------------------
Verbose mode can be enabled via `-v, --verbose` option
CONFIGURATION: https://docs.platformio.org/page/boards/espressif32/esp32-s3-devkitc-1.html
PLATFORM: Espressif 32 (61.4.0) > Espressif ESP32-S3-DevKitC-1-N8 (8 MB QD, No PSRAM)
HARDWARE: ESP32S3 240MHz, 320KB RAM, 8MB Flash
DEBUG: Current (esp-builtin) On-board (esp-builtin) External (cmsis-dap, esp-bridge, esp-prog, esp-prog-2, iot-bus-jtag, jlink, minimodule, olimex-arm-usb-ocd, olimex-arm-usb-ocd-h, olimex-arm-usb-tiny-h, olimex-jtag-tiny, tumpa)
PACKAGES: 
 - contrib-piohome @ 3.4.4 
 - framework-espidf @ 3.60101.0 (6.1.1) 
 - tool-cmake @ 4.0.3 
 - tool-esp-rom-elfs @ 2026.5.28 
 - tool-esptoolpy @ 5.6.0 
 - tool-ninja @ 1.13.1 
 - tool-scons @ 4.41101.0 (4.11.1) 
 - tool-xtensa-esp-elf-gdb @ 17.1.0+20260402 
 - toolchain-xtensa-esp-elf @ 15.2.0+20251204
Using Python 3.14.0 environment at: C:\Users\choat\.platformio\penv\.espidf-6.1.1
Reading CMake configuration...
Warning! Flash memory size mismatch detected. Expected 8MB, found 2MB!
Please select a proper value in your `sdkconfig.defaults` or via the `menuconfig` target!
LDF: Library Dependency Finder -> https://bit.ly/configure-pio-ldf
LDF Modes: Finder ~ chain, Compatibility ~ soft
Found 0 compatible libraries
Scanning dependencies...
No dependencies
Building in release mode
Retrieving maximum program size .pio\build\esp32s3\firmware.elf
Checking size .pio\build\esp32s3\firmware.elf
Advanced Memory Usage is available via "PlatformIO Home > Project Inspect"
RAM:   [=         ]   6.8% (used 22316 bytes from 327680 bytes)
Flash: [=         ]   6.8% (used 567569 bytes from 8388608 bytes)
========================= [SUCCESS] Took 7.64 seconds =========================
```

## test: `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure` -> exit 0 (1.2s)
```
-- Selecting Windows SDK version 10.0.26100.0 to target Windows 10.0.26300.
-- Configuring done (0.0s)
-- Generating done (0.1s)
-- Build files have been written to: D:/factory/worktrees/internal-ha-mqtt-button/projects/internal/ha-mqtt-button/host/build
MSBuild version 17.14.23+b0019275e for .NET Framework

  1>Checking Build System
  Building Custom Rule D:/factory/worktrees/internal-ha-mqtt-button/projects/internal/ha-mqtt-button/host/CMakeLists.txt
  test_core.vcxproj -> D:\factory\worktrees\internal-ha-mqtt-button\projects\internal\ha-mqtt-button\host\build\Release\test_core.exe
  Building Custom Rule D:/factory/worktrees/internal-ha-mqtt-button/projects/internal/ha-mqtt-button/host/CMakeLists.txt
  test_ha.vcxproj -> D:\factory\worktrees\internal-ha-mqtt-button\projects\internal\ha-mqtt-button\host\build\Release\test_ha.exe
  Building Custom Rule D:/factory/worktrees/internal-ha-mqtt-button/projects/internal/ha-mqtt-button/host/CMakeLists.txt
Test project D:/factory/worktrees/internal-ha-mqtt-button/projects/internal/ha-mqtt-button/host/build
    Start 1: core
1/2 Test #1: core .............................   Passed    0.01 sec
    Start 2: ha
2/2 Test #2: ha ...............................   Passed    0.02 sec

100% tests passed out of 2

Total Test time (real) =   0.04 sec
```

