PASS

# Gates

## install: `pio pkg install && python -m pip install -r tools/requirements.txt` -> exit 0 (7.6s)
```
********************************************************************************
Obsolete PIO Core v6.2.0 is used (previous was 6.2.1)
Please remove multiple PIO Cores from a system:
https://docs.platformio.org/en/latest/core/installation/troubleshooting.html
********************************************************************************
Resolving esp32s3 dependencies...
Already up-to-date.
Defaulting to user installation because normal site-packages is not writeable
Requirement already satisfied: pyserial==3.5 in C:\Users\choat\AppData\Roaming\Python\Python314\site-packages (from -r tools/requirements.txt (line 2)) (3.5)
Requirement already satisfied: pytest==9.0.3 in C:\Python314\Lib\site-packages (from -r tools/requirements.txt (line 3)) (9.0.3)
Requirement already satisfied: colorama>=0.4 in C:\Python314\Lib\site-packages (from pytest==9.0.3->-r tools/requirements.txt (line 3)) (0.4.6)
Requirement already satisfied: iniconfig>=1.0.1 in C:\Python314\Lib\site-packages (from pytest==9.0.3->-r tools/requirements.txt (line 3)) (2.3.0)
Requirement already satisfied: packaging>=22 in C:\Python314\Lib\site-packages (from pytest==9.0.3->-r tools/requirements.txt (line 3)) (26.2)
Requirement already satisfied: pluggy<2,>=1.5 in C:\Python314\Lib\site-packages (from pytest==9.0.3->-r tools/requirements.txt (line 3)) (1.6.0)
Requirement already satisfied: pygments>=2.7.2 in C:\Python314\Lib\site-packages (from pytest==9.0.3->-r tools/requirements.txt (line 3)) (2.20.0)

[notice] A new release of pip is available: 26.3 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

## build: `pio run` -> exit 0 (13.0s)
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
RAM:   [          ]   4.9% (used 16172 bytes from 327680 bytes)
Flash: [          ]   2.7% (used 230273 bytes from 8388608 bytes)
========================= [SUCCESS] Took 12.06 seconds =========================
```

## test: `cmake -S host -B host/build && cmake --build host/build --config Release && ctest --test-dir host/build -C Release --output-on-failure && python -m pytest tools -q` -> exit 0 (19.9s)
```
-- Selecting Windows SDK version 10.0.26100.0 to target Windows 10.0.26300.
-- Configuring done (0.0s)
-- Generating done (0.1s)
-- Build files have been written to: D:/factory/worktrees/internal-factory-status-light/projects/internal/factory-status-light/host/build
MSBuild version 17.14.23+b0019275e for .NET Framework

  1>Checking Build System
  Building Custom Rule D:/factory/worktrees/internal-factory-status-light/projects/internal/factory-status-light/host/CMakeLists.txt
  test_acceptance.vcxproj -> D:\factory\worktrees\internal-factory-status-light\projects\internal\factory-status-light\host\build\Release\test_acceptance.exe
  Building Custom Rule D:/factory/worktrees/internal-factory-status-light/projects/internal/factory-status-light/host/CMakeLists.txt
  test_core.vcxproj -> D:\factory\worktrees\internal-factory-status-light\projects\internal\factory-status-light\host\build\Release\test_core.exe
  Building Custom Rule D:/factory/worktrees/internal-factory-status-light/projects/internal/factory-status-light/host/CMakeLists.txt
Test project D:/factory/worktrees/internal-factory-status-light/projects/internal/factory-status-light/host/build
    Start 1: core
1/2 Test #1: core .............................   Passed    0.02 sec
    Start 2: acceptance
2/2 Test #2: acceptance .......................   Passed    0.09 sec

100% tests passed out of 2

Total Test time (real) =   0.12 sec
........................................................................ [ 14%]
........................................................................ [ 29%]
........................................................................ [ 43%]
........................................................................ [ 58%]
........................................................................ [ 73%]
........................................................................ [ 87%]
..................s..........................................            [100%]
492 passed, 1 skipped in 17.15s
```

