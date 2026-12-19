/* mapper.c - PRG-only mapper model (MMC1, UxROM, MMC3). See mapper.h.
 *
 * Decoding follows SPEC.md D3. host/cartsim.h implements the same boards
 * independently for the dumper tests; test_core cross-checks the two.
 */
#include "mapper.h"
#include <string.h>

int mapper_supported(int mapper)
{
    return mapper == 0 || mapper == 1 || mapper == 2 || mapper == 4;
}

void mapper_reset(mapper_t *m, int mapper, size_t prg_len)
{
    memset(m, 0, sizeof(*m));
    m->mapper = mapper;
    m->prg_len = (uint32_t)prg_len;
    m->shift = 0x10;
    m->mmc1[0] = 0x0C;
    m->mmc3_r[7] = 1;
}

void mapper_write(mapper_t *m, uint16_t addr, uint8_t v)
{
    if (addr < 0x8000) return;
    switch (m->mapper) {
    case 1:
        if (v & 0x80) {
            m->shift = 0x10;
            m->mmc1[0] |= 0x0C;
        } else {
            int last = m->shift & 1; /* sentinel reached bit 0: this is the 5th write */
            m->shift = (uint8_t)((m->shift >> 1) | ((v & 1) << 4));
            if (last) {
                m->mmc1[(addr >> 13) & 3] = m->shift;
                m->shift = 0x10;
            }
        }
        break;
    case 2:
        m->ux_bank = v; /* the CPU value wins: no bus-conflict AND in the player */
        break;
    case 4:
        if (addr < 0xA000) {
            if (addr & 1) m->mmc3_r[m->mmc3_sel & 7] = v;
            else m->mmc3_sel = v;
        }
        /* $A000-$FFFF: mirroring, PRG-RAM protect, IRQ: accepted, ignored */
        break;
    default:
        break;
    }
}

/* Map a 16 KiB bank into slots s..s+3. */
static void put16(int16_t bank[8], int slot, uint32_t b16)
{
    int i;
    for (i = 0; i < 4; i++) bank[slot + i] = (int16_t)(b16 * 4 + (uint32_t)i);
}

/* Map an 8 KiB bank into slots s, s+1. */
static void put8(int16_t bank[8], int slot, uint32_t b8)
{
    bank[slot] = (int16_t)(b8 * 2);
    bank[slot + 1] = (int16_t)(b8 * 2 + 1);
}

void mapper_apply(const mapper_t *m, int16_t bank[8])
{
    uint32_t nb16 = m->prg_len / 0x4000, nb8 = m->prg_len / 0x2000;
    int i;
    if (nb16 == 0) nb16 = 1;
    if (nb8 == 0) nb8 = 1;
    switch (m->mapper) {
    case 1: {
        uint32_t inner = nb16 > 16 ? 16 : nb16;
        uint32_t outer = m->prg_len == 0x80000 ? (uint32_t)((m->mmc1[1] >> 4) & 1) * 16u : 0;
        uint32_t mode = (m->mmc1[0] >> 2) & 3, b = m->mmc1[3] & 0x0F;
        if (mode < 2) {
            uint32_t lo = outer + ((b & ~1u) % inner);
            put16(bank, 0, lo);
            put16(bank, 4, lo + 1);
        } else if (mode == 2) {
            put16(bank, 0, outer);
            put16(bank, 4, outer + b % inner);
        } else {
            put16(bank, 0, outer + b % inner);
            put16(bank, 4, outer + inner - 1);
        }
        break;
    }
    case 2:
        put16(bank, 0, m->ux_bank % nb16);
        put16(bank, 4, nb16 - 1);
        break;
    case 4: {
        uint32_t r6 = (m->mmc3_r[6] & 0x3Fu) % nb8, r7 = (m->mmc3_r[7] & 0x3Fu) % nb8;
        int mode = (m->mmc3_sel >> 6) & 1;
        put8(bank, 0, mode ? nb8 - 2 : r6);
        put8(bank, 2, r7);
        put8(bank, 4, mode ? r6 : nb8 - 2);
        put8(bank, 6, nb8 - 1);
        break;
    }
    default: {
        uint32_t pages = m->prg_len / 0x1000;
        if (pages == 0) pages = 1;
        for (i = 0; i < 8; i++) bank[i] = (int16_t)((uint32_t)i % pages);
        break;
    }
    }
}
