/* cartdump.h - read PRG ROM from a physical NES cartridge through its mapper.
 *
 * The hardware layer supplies one primitive pair: a CPU-bus read and write in
 * $8000-$FFFF (the cart only sees /ROMSEL + A0-A14). Everything else - mapper
 * bank switching, bus-conflict-safe writes, size detection by mirroring, and
 * the power-on fingerprint used to look a cart up - lives here and is shared
 * by the ESP32 firmware and the host simulator tests.
 */
#ifndef NESJB_CARTDUMP_H
#define NESJB_CARTDUMP_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    void *ctx;
    uint8_t (*prg_read)(void *ctx, uint16_t addr);          /* addr in $6000-$FFFF */
    void (*prg_write)(void *ctx, uint16_t addr, uint8_t v);  /* addr in $6000-$FFFF */
} cart_bus_t;

enum {
    CART_OK = 0,
    CART_ERR_MAPPER = -1,
    CART_ERR_SIZE = -2,
    CART_ERR_BUFFER = -3
};

/* Mappers the dumper can bank-switch: NROM, MMC1, UxROM, CNROM, MMC3, AxROM,
 * MMC2, MMC4, Color Dreams, BxROM, GxROM. Together these cover the large
 * majority of the licensed NES library. */
int cart_mapper_supported(int mapper);
const char *cart_mapper_name(int mapper);

/* Power-on fingerprint: write $80 to the mapper area (resets MMC1, selects
 * bank 0 on discrete-logic mappers), then CRC32 the 8 KiB at $E000-$FFFF.
 * The same value is computed offline from a ROM file by cart_fingerprint_rom. */
uint32_t cart_fingerprint(const cart_bus_t *bus);
uint32_t cart_fingerprint_rom(const uint8_t *prg, size_t prg_len, int mapper);

/* Dump PRG ROM. If prg_size is 0 it is detected by bank mirroring.
 * Returns bytes written (>0) or a CART_ERR_* code. */
long cart_dump_prg(const cart_bus_t *bus, int mapper, size_t prg_size, uint8_t *out, size_t out_cap);

/* Detect PRG size by mirroring (helper, exposed for tests). */
size_t cart_detect_prg_size(const cart_bus_t *bus, int mapper);

uint32_t crc32_update(uint32_t crc, const uint8_t *buf, size_t len);
static inline uint32_t crc32_buf(const uint8_t *buf, size_t len) { return crc32_update(0, buf, len); }

#ifdef __cplusplus
}
#endif
#endif
