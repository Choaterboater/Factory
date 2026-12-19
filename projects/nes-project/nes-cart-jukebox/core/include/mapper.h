/* mapper.h - PRG-only cartridge mapper model for the cart-direct player.
 *
 * Supports mapper 0 (NROM, no registers), 1 (MMC1), 2 (UxROM) and 4 (MMC3).
 * The model translates register writes into the player's eight 4 KiB slots
 * (bank[i] = 4 KiB page mapped at $8000 + i*$1000). CHR banking, mirroring,
 * PRG-RAM protect and the MMC3 scanline IRQ are accepted and ignored.
 * The MMC1 consecutive-write (RMW) rule is the caller's job: see nsf.c.
 */
#ifndef NESJB_MAPPER_H
#define NESJB_MAPPER_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int mapper;          /* 0, 1, 2 or 4 */
    uint32_t prg_len;    /* bytes, power of two (or 16 KiB for NROM) */
    /* MMC1 */
    uint8_t shift;       /* 5-bit shift register with a sentinel bit: $10 = empty */
    uint8_t mmc1[4];     /* control, CHR0, CHR1, PRG */
    /* UxROM */
    uint8_t ux_bank;
    /* MMC3 */
    uint8_t mmc3_sel;
    uint8_t mmc3_r[8];
} mapper_t;

/* 1 if the player can bank-switch this mapper number (0, 1, 2, 4). */
int mapper_supported(int mapper);
/* Power-on state chosen by the player: MMC1 control $0C (mode 3), CHR0 0, PRG 0,
 * shift empty; UxROM bank 0; MMC3 select 0, R6 0, R7 1. */
void mapper_reset(mapper_t *m, int mapper, size_t prg_len);
/* A CPU (or injected) write to $8000-$FFFF. Addresses below $8000 are ignored. */
void mapper_write(mapper_t *m, uint16_t addr, uint8_t value);
/* Fill bank[0..7] (4 KiB page numbers) from the current register state.
 * Mapper 0 maps the PRG mirrored across $8000-$FFFF. */
void mapper_apply(const mapper_t *m, int16_t bank[8]);

#ifdef __cplusplus
}
#endif
#endif
