# NESMusic memory

## Pinned

## Lessons
- 2026-12-10 (from Atlas): Don't extend the custom 6502/APU until one NROM song plays. Use REA (open_binary, call graph from NMI, xrefs on $4000-$4017, search_bytes for driver signatures) to find init/play addresses, and record them in carts.json. See projects/nes-project/nes-cart-jukebox/ATLAS-CHECKIN.md.
- 2026-12-10: For tests, build an original NROM cart with a small Python assembler (tools/make_demo_rom.py). It gives REA a real NMI→play/RESET→init structure with known ground truth, and no copyrighted ROM is needed.
- 2026-12-10: Check the NES 72-pin pinout against the NESdev wiki, not memory: pins 15-20 are /IRQ and EXP (no GND), the PPU A10/A11 pins are swapped, and the pitch is 2.50 mm.
- 2026-12-10: PlatformIO espressif32 now ships ESP-IDF 6.x. In REQUIRES use esp_driver_gpio/spi/i2s, not `driver`.
- 2026-12-10: An original test cart made with a tiny Python assembler was the key piece. It gave a legal fixture, known correct answers for the REA check, and a deterministic end-to-end test.
- 2026-12-10: Hardware pinouts must be checked against the NESdev wiki, not memory. Mine had pins 15–20 wrong (they're /IRQ and EXP, not GND), and the 2.50 mm spacing is easy to miss.
- 2026-12-10: The ESP-IDF compiler treats one-line `if (...) x; break;` as an error even though MSVC accepts it. Building the core with the ESP compiler early would catch these sooner.
- 2026-12-11: If an ESP-IDF build dies with a grabRef/head-ref CMake error, look for a git repo with no commits in a parent folder of the toolchain. Set `GIT_CEILING_DIRECTORIES` instead of editing the toolchain package or deleting the repo.
- 2026-12-11: In PlatformIO ESP-IDF projects, swap source files per env with `board_build.cmake_extra_args` and an `if()` in the component CMakeLists.txt, since `build_src_filter` is ignored.
- 2026-12-11: A self-test can check a lot from real ROM contents without a known CRC: read twice and compare, data lines that never change or always match, address lines whose flip never changes the data. Each fault then points at a specific line.
