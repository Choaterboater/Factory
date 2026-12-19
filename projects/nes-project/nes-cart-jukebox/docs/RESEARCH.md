# Prior art (2026-12-10)

| Project | What it is | Usable for us? |
|---|---|---|
| [aquova/songbird](https://github.com/aquova/songbird) | Rust **Game Boy** emulator (GPL-3). The README lists audio as unimplemented. | No. Different console, and the name clash with the Kickstarter is a coincidence. |
| [Retro Song Bird](https://www.timeextension.com/news/2026/09/retro-song-bird-is-a-new-device-that-unlocks-the-music-of-your-game-boy-cartridges) (Bird Cartel, Kickstarter ends 2026-12-15, ships ~Apr 2027) | A closed-source speaker with a **Game Boy/GBC** slot. An emulator runs the cart's music for about 1,900 supported titles; it also has alarm, ROM backup and per-channel USB audio. | Product model only. We copied its architecture: emulate the game's own driver, plus a per-title database. |
| [connornishijima/Cartridge](https://www.github.com/connornishijima/Cartridge) | ESP32 library that plays **VGM** files through an emulated NES APU. | Shows the ESP32 can emulate the APU. It needs pre-extracted VGM files, not carts. |
| [vlad-the-compiler/pretendo](https://github.com/vlad-the-compiler/pretendo) | Arduino/ESP32 APU emulator fed APU logs captured with FCEUX Lua. | Same limitation: it needs logs from a PC. |
| [sanni/cartreader (OSCR)](https://github.com/sanni/cartreader) and forks | Open-source multi-console cart dumper on an Arduino Mega. It supports NES with a mapper list. | Reference for NES mapper dumping. Too big and slow for our box, and it dumps but doesn't play. |
| [bbbradsmith/nsfplay](https://github.com/bbbradsmith/nsfplay) | The reference NSF player on PC. | Accuracy reference. |
| ESP32 NES emulators ([esp32-nesemu](https://github.com/ly0/esp32-nesemu), retro-go) | Full NES emulation from ROM files on SD. | Shows a 6502 plus APU fits on the ESP32. They don't read carts. |

**Conclusion:** nobody has built an open "plug in an NES cart, hear its music" box. All the pieces exist
separately: cart dumping (OSCR), APU emulation (Cartridge, pretendo), and NSF players. So we built the
integration: a slot reader, an identification database, and a 2A03 that runs the game's own sound driver.

**Why not just ship NSF files?** NSFs are rips of copyrighted game code. The box stores only the
addresses of each game's driver (`carts.json`). The music data comes from the cart the user owns.
