/* cartsim.h - simulated NES cartridges (PRG side) for host tests.
 * Models mapper registers, mirroring and discrete-logic bus conflicts so
 * the dumper can be exercised exactly as it drives real hardware. */
#ifndef NESJB_CARTSIM_H
#define NESJB_CARTSIM_H

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include "cartdump.h"

typedef struct {
    const uint8_t *prg;
    size_t len;
    int mapper;
    uint8_t reg[8];      /* generic bank registers */
    uint8_t shift;       /* MMC1 */
    uint8_t mmc1[4];     /* control, chr0, chr1, prg */
    uint8_t mmc3_sel;
    unsigned writes;
    /* Cart pull model: read number k (0-based) with k >= pull_after sees open bus. */
    uint32_t reads;      /* sim_read calls since cartsim_init */
    uint32_t pull_after; /* CARTSIM_NEVER = the cart stays in */
    int open_bus;        /* CARTSIM_OB_* */
    uint32_t rng;        /* xorshift32 state for CARTSIM_OB_RAND (0 is replaced by 1) */
    uint8_t last;        /* last byte the bus returned */
} cartsim_t;

#define CARTSIM_NEVER 0xFFFFFFFFu
enum { CARTSIM_OB_FF = 0, CARTSIM_OB_RAND, CARTSIM_OB_LAST };

/* Set where the cart is pulled: after `pull_after` reads, reads return open bus in `mode`. */
static inline void cartsim_pull(cartsim_t *s, uint32_t pull_after, int mode, uint32_t seed)
{
    s->pull_after = pull_after;
    s->open_bus = mode;
    s->rng = seed;
}

/* 1 once a read has seen the pulled (open) bus. */
static inline int cartsim_pulled(const cartsim_t *s) { return s->pull_after < s->reads; }

static uint8_t sim_open_bus(cartsim_t *s)
{
    switch (s->open_bus) {
    case CARTSIM_OB_RAND: {
        uint32_t x = s->rng ? s->rng : 1;
        x ^= x << 13; x ^= x >> 17; x ^= x << 5;
        s->rng = x;
        return (uint8_t)x;
    }
    case CARTSIM_OB_LAST: return s->last;
    default: return 0xFF;
    }
}

static uint32_t sim_off(const cartsim_t *s, uint16_t a)
{
    uint32_t o = a & 0x7FFF, nb16 = (uint32_t)(s->len / 0x4000), nb8 = (uint32_t)(s->len / 0x2000);
    switch (s->mapper) {
    case 1: {
        uint32_t outer = s->len > 0x40000 ? (uint32_t)((s->mmc1[1] >> 4) & 1) * 16u : 0;
        uint32_t inner = nb16 > 16 ? 16 : nb16;
        uint32_t mode = (s->mmc1[0] >> 2) & 3, bank = s->mmc1[3] & 0x0F, b;
        if (mode < 2) return (outer * 0x4000 + ((bank & ~1u) % inner) * 0x4000 + o) % s->len;
        if (o < 0x4000) b = mode == 2 ? 0 : bank % inner;
        else b = mode == 2 ? bank % inner : inner - 1;
        return ((outer + b) * 0x4000 + (o & 0x3FFF)) % s->len;
    }
    case 2:
        return o < 0x4000 ? (s->reg[0] % nb16) * 0x4000 + o : (nb16 - 1) * 0x4000 + (o & 0x3FFF);
    case 4: {
        uint32_t slot = o >> 13, b, r6 = s->reg[6] % nb8, r7 = s->reg[7] % nb8;
        int mode = (s->mmc3_sel >> 6) & 1;
        if (slot == 0) b = mode ? nb8 - 2 : r6;
        else if (slot == 1) b = r7;
        else if (slot == 2) b = mode ? r6 : nb8 - 2;
        else b = nb8 - 1;
        return b * 0x2000 + (o & 0x1FFF);
    }
    case 7: case 11: case 34: case 66: {
        uint32_t nb32 = (uint32_t)(s->len / 0x8000), b = s->reg[0];
        if (s->mapper == 7) b &= 7;
        if (s->mapper == 11) b &= 3;
        if (s->mapper == 66) b = (b >> 4) & 3;
        return (b % (nb32 ? nb32 : 1)) * 0x8000 + o;
    }
    case 9:
        if (o < 0x2000) return (s->reg[0] % nb8) * 0x2000 + o;
        return (uint32_t)(s->len - 0x8000) + o;
    case 10:
        if (o < 0x4000) return (s->reg[0] % nb16) * 0x4000 + o;
        return (nb16 - 1) * 0x4000 + (o & 0x3FFF);
    default: /* 0, 3 */
        return o % s->len;
    }
}

static uint8_t sim_read(void *ctx, uint16_t a)
{
    cartsim_t *s = (cartsim_t *)ctx;
    uint32_t k = s->reads++;
    uint8_t v;
    if (k >= s->pull_after) v = sim_open_bus(s);
    else if (a < 0x8000) v = 0xFF; /* no PRG RAM modelled */
    else v = s->prg[sim_off(s, a)];
    s->last = v;
    return v;
}

/* Side-effect-free ROM read (bus conflicts), so a conflict does not count as a bus read. */
static inline uint8_t sim_peek(const cartsim_t *s, uint16_t a) { return a < 0x8000 ? 0xFF : s->prg[sim_off(s, a)]; }

static void sim_write(void *ctx, uint16_t a, uint8_t v)
{
    cartsim_t *s = (cartsim_t *)ctx;
    if (a < 0x8000 || s->reads >= s->pull_after) return; /* nothing listens once the cart is out */
    s->writes++;
    switch (s->mapper) {
    case 1:
        if (v & 0x80) { s->shift = 0x10; s->mmc1[0] |= 0x0C; return; }
        {
            int done = s->shift & 1;
            s->shift = (uint8_t)((s->shift >> 1) | ((v & 1) << 4));
            if (done) { s->mmc1[(a >> 13) & 3] = s->shift; s->shift = 0x10; }
        }
        return;
    case 2: case 3: case 7: case 11: case 34: case 66:
        v &= sim_peek(s, a);             /* bus conflict */
        s->reg[0] = v;
        return;
    case 4:
        if (a < 0xA000) {
            if (a & 1) s->reg[s->mmc3_sel & 7] = v;
            else s->mmc3_sel = v;
        }
        return;
    case 9: case 10:
        if (a >= 0xA000 && a < 0xB000) s->reg[0] = v & 0x0F;
        return;
    default:
        return;
    }
}

/* Power-on state deliberately not the "nice" one, to prove the dumper sets it up. */
static void cartsim_init(cartsim_t *s, const uint8_t *prg, size_t len, int mapper)
{
    memset(s, 0, sizeof(*s));
    s->prg = prg; s->len = len; s->mapper = mapper;
    s->shift = 0x10;
    s->mmc1[0] = 0x00; s->mmc1[1] = 0x10; s->mmc1[3] = 5;
    s->mmc3_sel = 0x40; s->reg[6] = 3; s->reg[7] = 1;
    s->reg[0] = 1;
    s->pull_after = CARTSIM_NEVER;
    s->open_bus = CARTSIM_OB_FF;
    s->last = 0xFF;
}

static cart_bus_t cartsim_bus(cartsim_t *s)
{
    cart_bus_t b;
    b.ctx = s; b.prg_read = sim_read; b.prg_write = sim_write;
    return b;
}

#endif
