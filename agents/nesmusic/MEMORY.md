# NESMusic memory

## Pinned

## Lessons
- 2026-12-10 (from Atlas): Don't extend the custom 6502/APU until one NROM song plays. Use REA (open_binary, call graph from NMI, xrefs on $4000-$4017, search_bytes for driver signatures) to find init/play addresses, and record them in carts.json. See projects/nes-project/nes-cart-jukebox/ATLAS-CHECKIN.md.
- 2026-12-10: For tests, build an original NROM cart with a small Python assembler (tools/make_demo_rom.py). It gives REA a real NMI→play/RESET→init structure with known ground truth, and no copyrighted ROM is needed.
- 2026-12-10: Check the NES 72-pin pinout against the NESdev wiki, not memory: pins 15-20 are /IRQ and EXP (no GND), the PPU A10/A11 pins are swapped, and the pitch is 2.50 mm.
- 2026-12-10: PlatformIO espressif32 now ships ESP-IDF 6.x. In REQUIRES use esp_driver_gpio/spi/i2s, not `driver`.
