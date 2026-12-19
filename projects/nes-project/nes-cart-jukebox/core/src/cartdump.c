/* cartdump.c - mapper-aware PRG dumping. See cartdump.h. */
#include "cartdump.h"
#include <string.h>

/* ---------- CRC32 (IEEE, reflected) ---------- */

static uint32_t k_crc_table[256];
static int k_crc_ready;

uint32_t crc32_update(uint32_t crc, const uint8_t *buf, size_t len)
{
    size_t i;
    if (!k_crc_ready) {
        uint32_t n, k, c;
        for (n = 0; n < 256; n++) {
            c = n;
            for (k = 0; k < 8; k++) c = (c & 1) ? 0xEDB88320u ^ (c >> 1) : c >> 1;
            k_crc_table[n] = c;
        }
        k_crc_ready = 1;
    }
    crc = ~crc;
    for (i = 0; i < len; i++) crc = k_crc_table[(crc ^ buf[i]) & 0xFF] ^ (crc >> 8);
    return ~crc;
}

/* ---------- mapper descriptions ---------- */

typedef enum { K_FIXED, K_MMC1, K_UXROM, K_MMC3, K_SW32, K_MMC2, K_MMC4 } kind_t;

typedef struct {
    int id;
    const char *name;
    kind_t kind;
    uint16_t win_base;     /* switchable window */
    uint32_t win_size;
    uint32_t max_prg;
} mapper_desc_t;

static const mapper_desc_t k_mappers[] = {
    {0, "NROM", K_FIXED, 0x8000, 0x8000, 0x8000},
    {1, "MMC1 (SxROM)", K_MMC1, 0x8000, 0x4000, 0x80000},
    {2, "UxROM", K_UXROM, 0x8000, 0x4000, 0x80000},
    {3, "CNROM", K_FIXED, 0x8000, 0x8000, 0x8000},
    {4, "MMC3 (TxROM)", K_MMC3, 0x8000, 0x2000, 0x80000},
    {7, "AxROM", K_SW32, 0x8000, 0x8000, 0x40000},
    {9, "MMC2 (PxROM)", K_MMC2, 0x8000, 0x2000, 0x20000},
    {10, "MMC4 (FxROM)", K_MMC4, 0x8000, 0x4000, 0x40000},
    {11, "Color Dreams", K_SW32, 0x8000, 0x8000, 0x20000},
    {34, "BxROM", K_SW32, 0x8000, 0x8000, 0x80000},
    {66, "GxROM", K_SW32, 0x8000, 0x8000, 0x20000},
};

static const mapper_desc_t *find_mapper(int id)
{
    size_t i;
    for (i = 0; i < sizeof(k_mappers) / sizeof(k_mappers[0]); i++)
        if (k_mappers[i].id == id) return &k_mappers[i];
    return NULL;
}

int cart_mapper_supported(int mapper) { return find_mapper(mapper) != NULL; }

const char *cart_mapper_name(int mapper)
{
    const mapper_desc_t *m = find_mapper(mapper);
    return m ? m->name : "unsupported";
}

/* ---------- bus helpers ---------- */

typedef struct {
    const cart_bus_t *bus;
    const mapper_desc_t *m;
    uint16_t conflict_addr[256]; /* address in the visible ROM holding each byte value, 0 = none */
} dumper_t;

static uint8_t rd(const dumper_t *d, uint16_t a) { return d->bus->prg_read(d->bus->ctx, a); }
static void wr(const dumper_t *d, uint16_t a, uint8_t v) { d->bus->prg_write(d->bus->ctx, a, v); }

/* Read [base, base+len) into dst (may be NULL), optionally indexing byte
 * positions for bus-conflict-safe writes. Returns CRC32 of the range. */
static uint32_t read_range(dumper_t *d, uint16_t base, uint32_t len, uint8_t *dst, int index)
{
    uint8_t chunk[256];
    uint32_t crc = 0, off = 0;
    if (index) memset(d->conflict_addr, 0, sizeof(d->conflict_addr));
    while (off < len) {
        uint32_t n = len - off < sizeof(chunk) ? len - off : (uint32_t)sizeof(chunk), i;
        for (i = 0; i < n; i++) {
            uint16_t a = (uint16_t)(base + off + i);
            uint8_t v = rd(d, a);
            chunk[i] = v;
            if (index && !d->conflict_addr[v]) d->conflict_addr[v] = a;
        }
        if (dst) memcpy(dst + off, chunk, n);
        crc = crc32_update(crc, chunk, n);
        off += n;
    }
    return crc;
}

/* Discrete-logic mappers AND the written value with the ROM byte at the same
 * address; writing where the ROM already holds that value avoids corruption. */
static void conflict_write(const dumper_t *d, uint8_t v)
{
    uint16_t a = d->conflict_addr[v];
    wr(d, a ? a : 0x8000, v);
}

static void mmc1_write(const dumper_t *d, uint16_t addr, uint8_t v)
{
    int i;
    for (i = 0; i < 5; i++) wr(d, addr, (uint8_t)((v >> i) & 1));
}

static void mapper_prepare(dumper_t *d)
{
    switch (d->m->kind) {
    case K_MMC1:
        wr(d, 0x8000, 0x80);            /* reset shift register */
        mmc1_write(d, 0x8000, 0x0C);    /* 16K PRG at $8000, last bank fixed */
        break;
    case K_MMC3:
        wr(d, 0x8000, 0x06);            /* PRG mode 0, select R6 */
        break;
    case K_UXROM:
        read_range(d, 0xC000, 0x4000, NULL, 1); /* fixed bank: index once */
        break;
    case K_SW32:
        read_range(d, 0x8000, 0x8000, NULL, 1);
        break;
    default: break;
    }
}

/* Select switchable bank b. For K_SW32 the caller must re-index after reading. */
static void mapper_select(dumper_t *d, uint32_t b)
{
    switch (d->m->kind) {
    case K_MMC1:
        mmc1_write(d, 0xA000, (uint8_t)((b >> 4) << 4)); /* SUROM outer 256K bank */
        mmc1_write(d, 0xE000, (uint8_t)(b & 0x0F));
        break;
    case K_UXROM:
        conflict_write(d, (uint8_t)b);
        break;
    case K_MMC3:
        wr(d, 0x8000, 0x06);
        wr(d, 0x8001, (uint8_t)b);
        break;
    case K_MMC2:
    case K_MMC4:
        wr(d, 0xA000, (uint8_t)(b & 0x0F));
        break;
    case K_SW32:
        if (d->m->id == 11) conflict_write(d, (uint8_t)(b & 0x03));
        else if (d->m->id == 66) conflict_write(d, (uint8_t)((b & 0x03) << 4));
        else conflict_write(d, (uint8_t)b);
        break;
    default: break;
    }
}

static uint32_t window_crc(dumper_t *d, uint32_t b)
{
    mapper_select(d, b);
    return read_range(d, d->m->win_base, d->m->win_size, NULL, d->m->kind == K_SW32);
}

static size_t detect_size(dumper_t *d)
{
    uint32_t crc0, crc1, n, nbanks_max;
    if (d->m->kind == K_FIXED) {
        uint8_t lo = 0;
        uint32_t a = read_range(d, 0x8000, 0x4000, NULL, 0);
        uint32_t b = read_range(d, 0xC000, 0x4000, NULL, 0);
        (void)lo;
        return a == b ? 0x4000 : 0x8000;
    }
    nbanks_max = d->m->max_prg / d->m->win_size;
    crc0 = window_crc(d, 0);
    crc1 = window_crc(d, 1);
    for (n = 2; n < nbanks_max; n <<= 1) {
        /* bank n mirrors bank 0 and n+1 mirrors 1 => ROM has n banks */
        if (window_crc(d, n) == crc0 && window_crc(d, n + 1) == crc1) return (size_t)n * d->m->win_size;
    }
    if (window_crc(d, 1) == crc0 && nbanks_max >= 2) {
        /* single-bank boards (e.g. 32K AxROM) mirror every bank */
        if (window_crc(d, 0) == crc0) return d->m->win_size;
    }
    return d->m->max_prg;
}

size_t cart_detect_prg_size(const cart_bus_t *bus, int mapper)
{
    dumper_t d;
    d.bus = bus;
    d.m = find_mapper(mapper);
    if (!d.m) return 0;
    mapper_prepare(&d);
    return detect_size(&d);
}

long cart_dump_prg(const cart_bus_t *bus, int mapper, size_t prg_size, uint8_t *out, size_t out_cap)
{
    dumper_t d;
    uint32_t b, nbanks;
    d.bus = bus;
    d.m = find_mapper(mapper);
    if (!d.m) return CART_ERR_MAPPER;
    mapper_prepare(&d);
    if (prg_size == 0) prg_size = detect_size(&d);
    if (prg_size == 0 || prg_size > d.m->max_prg || (prg_size & 0x3FFF)) return CART_ERR_SIZE;
    if (prg_size > out_cap) return CART_ERR_BUFFER;

    if (d.m->kind == K_FIXED) {
        read_range(&d, (uint16_t)(0x10000 - prg_size), (uint32_t)prg_size, out, 0);
        return (long)prg_size;
    }
    if (prg_size < d.m->win_size) return CART_ERR_SIZE;
    nbanks = (uint32_t)(prg_size / d.m->win_size);
    for (b = 0; b < nbanks; b++) {
        mapper_select(&d, b);
        read_range(&d, d.m->win_base, d.m->win_size, out + (size_t)b * d.m->win_size, d.m->kind == K_SW32);
    }
    return (long)prg_size;
}

/* ---------- fingerprint ---------- */

uint32_t cart_fingerprint(const cart_bus_t *bus)
{
    dumper_t d;
    d.bus = bus;
    d.m = &k_mappers[0];
    /* index the whole $8000-$FFFF so the $80 write avoids bus conflicts */
    read_range(&d, 0x8000, 0x8000, NULL, 1);
    conflict_write(&d, 0x80);
    return read_range(&d, 0xE000, 0x2000, NULL, 0);
}

uint32_t cart_fingerprint_rom(const uint8_t *prg, size_t prg_len, int mapper)
{
    size_t off;
    if (prg_len < 0x2000) return 0;
    switch (mapper) {
    case 7: case 11: case 34: case 66:
        off = prg_len >= 0x8000 ? 0x6000 : prg_len - 0x2000; /* bank 0 after writing $80 */
        break;
    default:
        off = prg_len - 0x2000;                               /* last 8 KiB is fixed at $E000 */
        break;
    }
    return crc32_buf(prg + off, 0x2000);
}
