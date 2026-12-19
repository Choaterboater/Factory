/* nsf.c - NSF player. See nsf.h. */
#include "nsf.h"
#include <string.h>

/* The host build compiles mapper.c as its own unit (CMake defines NESJB_HAVE_MAPPER_C).
 * The firmware component lists only cpu6502/apu/nsf/cartdump, so there the mapper
 * model is compiled into this unit instead. */
#ifndef NESJB_HAVE_MAPPER_C
#include "mapper.c"
#endif

/* RTS from INIT/PLAY lands here; nothing is mapped at $3FF8 so it is a safe sentinel. */
#define NSF_TRAP 0x3FF8u
#define INIT_CYCLE_LIMIT (APU_CPU_HZ_NTSC * 4u) /* 4 s of CPU time for INIT */

static uint16_t le16(const uint8_t *b) { return (uint16_t)(b[0] | (b[1] << 8)); }

static void copy_str(char *dst, const uint8_t *src)
{
    int i;
    for (i = 0; i < 32 && src[i]; i++) dst[i] = (char)src[i];
    dst[i] = 0;
}

int nsf_parse_header(const uint8_t *f, size_t len, nsf_header_t *h)
{
    int i;
    if (len < NSF_HEADER_SIZE) return NSF_ERR_SIZE;
    if (memcmp(f, "NESM\x1A", 5) != 0) return NSF_ERR_MAGIC;
    memset(h, 0, sizeof(*h));
    h->version = f[5];
    h->total_songs = f[6];
    h->start_song = f[7] ? f[7] : 1;
    h->load_addr = le16(f + 8);
    h->init_addr = le16(f + 0x0A);
    h->play_addr = le16(f + 0x0C);
    copy_str(h->name, f + 0x0E);
    copy_str(h->artist, f + 0x2E);
    copy_str(h->copyright, f + 0x4E);
    h->speed_ntsc_us = le16(f + 0x6E);
    for (i = 0; i < 8; i++) {
        h->banks[i] = f[0x70 + i];
        if (h->banks[i]) h->bankswitched = 1;
    }
    h->region = f[0x7A];
    h->expansion = f[0x7B];
    if (h->total_songs == 0) return NSF_ERR_SONG;
    if (h->load_addr < 0x6000 && !h->bankswitched) return NSF_ERR_ADDR;
    if (h->init_addr < 0x6000 || h->play_addr < 0x6000) return NSF_ERR_ADDR;
    return NSF_OK;
}

static uint8_t rom_byte(const nsf_player_t *p, uint16_t addr)
{
    int16_t b = p->bank[(addr - 0x8000) >> 12];
    long off;
    if (b < 0) return 0;
    off = (long)b * 4096 + (addr & 0x0FFF) - (long)p->pad;
    if (off < 0 || (size_t)off >= p->data_len) return 0;
    return p->data[off];
}

uint8_t nsf_mem_read(void *ctx, uint16_t addr)
{
    nsf_player_t *p = (nsf_player_t *)ctx;
    if (addr < 0x2000) return p->ram[addr & 0x7FF];
    if (addr >= 0x8000) return rom_byte(p, addr);
    if (addr >= 0x6000) return p->wram[addr - 0x6000];
    if (addr == 0x4015) return apu_read_status(&p->apu);
    if (p->cart_mode && addr < 0x4000 && (addr & 7) == 2) {
        /* PPUSTATUS: alternate vblank/sprite-0 set and clear so wait loops in game code exit */
        p->ppustatus_toggle ^= 1;
        return p->ppustatus_toggle ? 0xC0 : 0x00;
    }
    return 0;
}

void nsf_mem_write(void *ctx, uint16_t addr, uint8_t v)
{
    nsf_player_t *p = (nsf_player_t *)ctx;
    if (addr < 0x2000) { p->ram[addr & 0x7FF] = v; return; }
    if (addr >= 0x6000 && addr < 0x8000) { p->wram[addr - 0x6000] = v; return; }
    if (addr >= 0x4000 && addr <= 0x4017) { apu_write(&p->apu, addr, v); return; }
    if (addr >= 0x5FF8 && addr <= 0x5FFF && p->hdr.bankswitched && !p->cart_mode) p->bank[addr - 0x5FF8] = v;
    if (addr >= 0x8000 && p->cart_mode && p->map.mapper != 0) {
        /* MMC1 ignores a write on the cycle after another write: the 2nd write of an RMW */
        if (p->map.mapper == 1 && p->cpu.rmw_second) return;
        mapper_write(&p->map, addr, v);
        mapper_apply(&p->map, p->bank);
    }
}

/* Injected writes from carts.json bank_writes: straight to the mapper, never via the CPU. */
static void apply_bank_writes(nsf_player_t *p)
{
    int i;
    if (p->map.mapper == 0 || p->n_bank_writes == 0) return;
    for (i = 0; i < p->n_bank_writes; i++) mapper_write(&p->map, p->bank_writes[i].addr, p->bank_writes[i].value);
    mapper_apply(&p->map, p->bank);
}

static uint8_t dmc_read(void *ctx, uint16_t addr) { return nsf_mem_read(ctx, addr); }

int nsf_open(nsf_player_t *p, const uint8_t *file, size_t len, uint32_t sample_rate)
{
    int rc;
    uint32_t us;
    memset(p, 0, sizeof(*p));
    rc = nsf_parse_header(file, len, &p->hdr);
    if (rc) return rc;
    p->data = file + NSF_HEADER_SIZE;
    p->data_len = len - NSF_HEADER_SIZE;
    p->pad = p->hdr.load_addr & 0x0FFF;
    apu_init(&p->apu, sample_rate, dmc_read, p);
    cpu_init(&p->cpu, p, nsf_mem_read, nsf_mem_write);
    us = p->hdr.speed_ntsc_us ? p->hdr.speed_ntsc_us : 16639;
    /* cycles = us * 1.789773 ; Q8 */
    p->frame_cycles_q8 = (uint32_t)(((uint64_t)us * APU_CPU_HZ_NTSC * 256u) / 1000000u);
    return NSF_OK;
}

static int is_pow2(size_t n) { return n && !(n & (n - 1)); }

int nsf_open_cart_ex(nsf_player_t *p, const uint8_t *prg, size_t prg_len,
                     const nsf_cart_cfg_t *cfg, uint32_t sample_rate)
{
    int i, nb;
    if (!cfg || !mapper_supported(cfg->mapper) || cfg->n_bank_writes > NSF_MAX_BANK_WRITES) return NSF_ERR_MAPPER;
    if (cfg->n_bank_writes && !cfg->bank_writes) return NSF_ERR_MAPPER;
    if (cfg->mapper == 0) {
        if (prg_len != 0x4000 && prg_len != 0x8000) return NSF_ERR_SIZE;
    } else if (!is_pow2(prg_len) || prg_len < 0x8000 || prg_len > 0x80000) {
        return NSF_ERR_SIZE;
    }
    if (cfg->init_addr < 0x8000 || cfg->play_addr < 0x8000) return NSF_ERR_ADDR;
    for (i = 0; i < cfg->n_bank_writes; i++)
        if (cfg->bank_writes[i].addr < 0x8000) return NSF_ERR_ADDR;
    memset(p, 0, sizeof(*p));
    p->hdr.total_songs = 255;
    p->hdr.start_song = 1;
    p->hdr.load_addr = 0x8000;
    p->hdr.init_addr = cfg->init_addr;
    p->hdr.play_addr = cfg->play_addr;
    p->hdr.speed_ntsc_us = 16639;
    p->hdr.bankswitched = 1;
    nb = (int)(prg_len / 4096);
    for (i = 0; i < 8; i++) p->hdr.banks[i] = (uint8_t)(i % nb);
    p->data = prg;
    p->data_len = prg_len;
    p->pad = 0;
    p->cart_mode = 1;
    p->song_reg = cfg->song_reg;
    mapper_reset(&p->map, cfg->mapper, prg_len);
    for (i = 0; i < cfg->n_bank_writes; i++) p->bank_writes[i] = cfg->bank_writes[i];
    p->n_bank_writes = cfg->n_bank_writes;
    apu_init(&p->apu, sample_rate, dmc_read, p);
    cpu_init(&p->cpu, p, nsf_mem_read, nsf_mem_write);
    p->frame_cycles_q8 = (uint32_t)(((uint64_t)16639 * APU_CPU_HZ_NTSC * 256u) / 1000000u);
    return NSF_OK;
}

int nsf_open_cart(nsf_player_t *p, const uint8_t *prg, size_t prg_len,
                  uint16_t init_addr, uint16_t play_addr, uint8_t song_reg, uint32_t sample_rate)
{
    nsf_cart_cfg_t cfg;
    memset(&cfg, 0, sizeof cfg);
    cfg.mapper = 0;
    cfg.init_addr = init_addr;
    cfg.play_addr = play_addr;
    cfg.song_reg = song_reg;
    return nsf_open_cart_ex(p, prg, prg_len, &cfg, sample_rate);
}

static void map_initial_banks(nsf_player_t *p)
{
    int i;
    if (p->cart_mode && p->map.mapper != 0) {
        /* power-on mapper state, then the entry's bank writes (before INIT) */
        mapper_reset(&p->map, p->map.mapper, p->data_len);
        mapper_apply(&p->map, p->bank);
        apply_bank_writes(p);
    } else if (p->hdr.bankswitched) {
        for (i = 0; i < 8; i++) p->bank[i] = p->hdr.banks[i];
    } else {
        int first = (p->hdr.load_addr - 0x8000) >> 12;
        if (p->hdr.load_addr < 0x8000) first = 0;
        for (i = 0; i < 8; i++) p->bank[i] = (int16_t)(i >= first ? i - first : -1);
    }
}

/* Run the CPU until it returns to the trap or the cycle budget is spent. */
static int run_until_trap(nsf_player_t *p, uint32_t budget, uint32_t *used)
{
    uint32_t spent = 0;
    while (spent < budget) {
        int c;
        if (p->cpu.pc == NSF_TRAP) { *used = spent; return 1; }
        c = cpu_step(&p->cpu);
        apu_run(&p->apu, (uint32_t)c);
        spent += (uint32_t)c;
        if (p->cpu.jammed) break;
    }
    *used = spent;
    return p->cpu.pc == NSF_TRAP;
}

static void call(nsf_player_t *p, uint16_t addr)
{
    p->cpu.s = 0xFF;
    cpu_push16(&p->cpu, (uint16_t)(NSF_TRAP - 1));
    p->cpu.pc = addr;
}

int nsf_start_song(nsf_player_t *p, int song)
{
    uint16_t r;
    uint32_t used;
    uint32_t rate = p->apu.sample_rate;
    if (song < 0 || song >= p->hdr.total_songs) return NSF_ERR_SONG;

    memset(p->ram, 0, sizeof(p->ram));
    memset(p->wram, 0, sizeof(p->wram));
    apu_init(&p->apu, rate, dmc_read, p);
    cpu_init(&p->cpu, p, nsf_mem_read, nsf_mem_write);
    map_initial_banks(p);
    for (r = 0x4000; r <= 0x4013; r++) apu_write(&p->apu, r, 0);
    apu_write(&p->apu, 0x4015, 0x00);
    apu_write(&p->apu, 0x4015, 0x0F);
    apu_write(&p->apu, 0x4017, 0x40);

    p->song = song;
    p->frames = 0;
    p->frame_acc_q8 = 0;
    p->in_play = 0;
    p->silent_samples = 0;

    p->cpu.a = (uint8_t)song;
    p->cpu.x = 0; /* NTSC */
    p->cpu.y = 0;
    if (p->cart_mode) {
        p->cpu.a = 0;
        if (p->song_reg == NSF_SONG_REG_X) p->cpu.x = (uint8_t)song;
        else if (p->song_reg == NSF_SONG_REG_Y) p->cpu.y = (uint8_t)song;
        else p->cpu.a = (uint8_t)song;
    }
    p->cpu.p = 0x24;
    call(p, p->hdr.init_addr);
    if (!run_until_trap(p, INIT_CYCLE_LIMIT, &used)) return NSF_ERR_INIT_TIMEOUT;
    /* discard audio produced during INIT */
    p->apu.ring_r = p->apu.ring_w;
    return NSF_OK;
}

static void run_frame(nsf_player_t *p)
{
    uint32_t budget, used = 0;
    p->frame_acc_q8 += p->frame_cycles_q8;
    budget = p->frame_acc_q8 >> 8;
    p->frame_acc_q8 &= 0xFF;

    if (!p->in_play) {
        apply_bank_writes(p);
        call(p, p->hdr.play_addr);
    }
    p->in_play = !run_until_trap(p, budget, &used);
    if (used < budget) apu_run(&p->apu, budget - used);
    p->frames++;
}

void nsf_render(nsf_player_t *p, int16_t *out, size_t n)
{
    size_t done = 0;
    while (done < n) {
        size_t got;
        if (apu_samples_available(&p->apu) == 0) run_frame(p);
        got = apu_take_samples(&p->apu, out + done, n - done);
        {
            size_t i;
            for (i = 0; i < got; i++) {
                int16_t s = out[done + i];
                if (s > 96 || s < -96) p->silent_samples = 0;
                else p->silent_samples++;
            }
        }
        done += got;
    }
}

float nsf_silence_seconds(const nsf_player_t *p)
{
    return (float)p->silent_samples / (float)p->apu.sample_rate;
}
