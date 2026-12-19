/* test_core.c - unit tests for the NES Cart Jukebox core.
 * Usage: test_core [DATA_DIR]   (DATA_DIR may hold nestest.nes + nestest.log) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cartdump.h"
#include "cartsim.h"
#include "cpu6502.h"
#include "jukebox.h"
#include "nsf.h"

static int g_fail, g_pass;
#define CHECK(cond, ...) do { if (cond) g_pass++; else { g_fail++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
    printf(__VA_ARGS__); printf("\n"); } } while (0)

/* ---------- flat 64K memory for CPU tests ---------- */
static uint8_t mem[0x10000];
static uint8_t flat_rd(void *c, uint16_t a) { (void)c; return mem[a]; }
static void flat_wr(void *c, uint16_t a, uint8_t v) { (void)c; mem[a] = v; }

static void run_prog(cpu6502_t *c, const uint8_t *code, size_t n, int steps)
{
    memset(mem, 0, sizeof(mem));
    memcpy(mem + 0x8000, code, n);
    mem[0xFFFC] = 0x00; mem[0xFFFD] = 0x80;
    cpu_init(c, NULL, flat_rd, flat_wr);
    cpu_reset(c);
    while (steps-- > 0) cpu_step(c);
}

static void test_cpu_basics(void)
{
    cpu6502_t c;
    /* LDA #$50; ADC #$50 -> $A0, V set, C clear */
    static const uint8_t p1[] = {0xA9, 0x50, 0x69, 0x50};
    /* SEC; LDA #$00; SBC #$01 -> $FF, C clear, N set */
    static const uint8_t p2[] = {0x38, 0xA9, 0x00, 0xE9, 0x01};
    /* LDX #$05; loop: DEX; BNE loop -> X=0, Z set */
    static const uint8_t p3[] = {0xA2, 0x05, 0xCA, 0xD0, 0xFD};
    /* JSR $8006; LDA #$22 ; BRK pad ; sub: LDY #$11; RTS */
    static const uint8_t p4[] = {0x20, 0x06, 0x80, 0xA9, 0x22, 0x00, 0xA0, 0x11, 0x60};
    /* LDA #$C3; PHA; LDA #0; PLA -> A=$C3 */
    static const uint8_t p5[] = {0xA9, 0xC3, 0x48, 0xA9, 0x00, 0x68};

    run_prog(&c, p1, sizeof p1, 2);
    CHECK(c.a == 0xA0 && (c.p & CPU_FLAG_V) && !(c.p & CPU_FLAG_C), "ADC overflow a=%02X p=%02X", c.a, c.p);
    run_prog(&c, p2, sizeof p2, 3);
    CHECK(c.a == 0xFF && !(c.p & CPU_FLAG_C) && (c.p & CPU_FLAG_N), "SBC borrow a=%02X p=%02X", c.a, c.p);
    run_prog(&c, p3, sizeof p3, 1 + 2 * 5);
    CHECK(c.x == 0 && (c.p & CPU_FLAG_Z) && c.pc == 0x8005, "DEX/BNE loop x=%02X pc=%04X", c.x, c.pc);
    run_prog(&c, p4, sizeof p4, 4);
    CHECK(c.y == 0x11 && c.a == 0x22 && c.s == 0xFD, "JSR/RTS y=%02X a=%02X s=%02X", c.y, c.a, c.s);
    run_prog(&c, p5, sizeof p5, 4);
    CHECK(c.a == 0xC3, "PHA/PLA a=%02X", c.a);
    /* cycle counting: LDA abs,X page cross costs 5 */
    {
        static const uint8_t p6[] = {0xA2, 0x01, 0xBD, 0xFF, 0x80};
        uint64_t before;
        run_prog(&c, p6, sizeof p6, 1);
        before = c.cycles;
        cpu_step(&c);
        CHECK(c.cycles - before == 5, "page-cross penalty got %u", (unsigned)(c.cycles - before));
    }
}

/* ---------- nestest ---------- */
static uint8_t nt_ram[0x800], nt_prg[0x4000];
static uint8_t nt_rd(void *c, uint16_t a)
{
    (void)c;
    if (a < 0x2000) return nt_ram[a & 0x7FF];
    if (a >= 0x8000) return nt_prg[a & 0x3FFF];
    return 0xFF;
}
static void nt_wr(void *c, uint16_t a, uint8_t v) { (void)c; if (a < 0x2000) nt_ram[a & 0x7FF] = v; }

static unsigned hexfield(const char *line, const char *key)
{
    const char *p = strstr(line, key);
    return p ? (unsigned)strtoul(p + strlen(key), NULL, 16) : 0xFFFFFFFFu;
}

static void test_nestest(const char *dir)
{
    char path[512], line[256];
    FILE *rom, *log;
    cpu6502_t c;
    unsigned lines = 0, mismatches = 0;
    snprintf(path, sizeof path, "%s/nestest.nes", dir);
    rom = fopen(path, "rb");
    snprintf(path, sizeof path, "%s/nestest.log", dir);
    log = fopen(path, "r");
    if (!rom || !log) {
        printf("SKIP nestest (run tools/fetch_test_data.py to download nestest.nes/log)\n");
        if (rom) fclose(rom);
        if (log) fclose(log);
        return;
    }
    fseek(rom, 16, SEEK_SET);
    if (fread(nt_prg, 1, sizeof nt_prg, rom) != sizeof nt_prg) { fclose(rom); fclose(log); CHECK(0, "short nestest.nes"); return; }
    fclose(rom);
    memset(nt_ram, 0, sizeof nt_ram);
    cpu_init(&c, NULL, nt_rd, nt_wr);
    c.pc = 0xC000; c.s = 0xFD; c.p = 0x24; c.cycles = 7;
    while (fgets(line, sizeof line, log)) {
        unsigned pc = (unsigned)strtoul(line, NULL, 16);
        unsigned a = hexfield(line, "A:"), x = hexfield(line, "X:"), y = hexfield(line, "Y:");
        unsigned p = hexfield(line, "P:"), sp = hexfield(line, "SP:");
        const char *cy = strstr(line, "CYC:");
        unsigned long long cyc = cy ? strtoull(cy + 4, NULL, 10) : 0;
        lines++;
        if (c.pc != pc || c.a != a || c.x != x || c.y != y || c.p != p || c.s != sp || (cy && c.cycles != cyc)) {
            if (mismatches++ < 3)
                printf("nestest line %u: want %04X A:%02X X:%02X Y:%02X P:%02X SP:%02X CYC:%llu | got %04X A:%02X X:%02X "
                       "Y:%02X P:%02X SP:%02X CYC:%llu\n", lines, pc, a, x, y, p, sp, cyc, c.pc, c.a, c.x, c.y, c.p, c.s,
                       (unsigned long long)c.cycles);
            break;
        }
        cpu_step(&c);
    }
    fclose(log);
    CHECK(mismatches == 0 && lines > 8000, "nestest matched %u lines", lines);
    CHECK(nt_ram[2] == 0 && nt_ram[3] == 0, "nestest result codes $02=%02X $03=%02X", nt_ram[2], nt_ram[3]);
    if (!mismatches) printf("nestest: %u lines match\n", lines);
}

/* ---------- APU pitch via a synthetic NSF ---------- */
static void test_apu_pitch(void)
{
    static uint8_t nsf[128 + 32];
    static nsf_player_t p;
    static int16_t buf[44100];
    /* init at $8000: enable pulse1, duty 50%, const vol 15, period 253 -> 440.4 Hz */
    static const uint8_t code[] = {
        0xA9, 0x01, 0x8D, 0x15, 0x40, 0xA9, 0xBF, 0x8D, 0x00, 0x40, 0xA9, 0x08, 0x8D, 0x01, 0x40,
        0xA9, 0xFD, 0x8D, 0x02, 0x40, 0xA9, 0x08, 0x8D, 0x03, 0x40, 0x60, /* play: */ 0x60};
    int i, crossings = 0;
    double hz, want = 1789773.0 / (16.0 * 254.0);
    memset(nsf, 0, sizeof nsf);
    memcpy(nsf, "NESM\x1A", 5);
    nsf[5] = 1; nsf[6] = 1; nsf[7] = 1;
    nsf[8] = 0x00; nsf[9] = 0x80;           /* load */
    nsf[10] = 0x00; nsf[11] = 0x80;         /* init */
    nsf[12] = 26; nsf[13] = 0x80;           /* play = $801A */
    nsf[0x6E] = 0x1F; nsf[0x6F] = 0x41;     /* 16671 us */
    memcpy(nsf + 128, code, sizeof code);
    CHECK(nsf_open(&p, nsf, sizeof nsf, 44100) == NSF_OK, "nsf_open");
    CHECK(nsf_start_song(&p, 0) == NSF_OK, "nsf init");
    nsf_render(&p, buf, 44100);
    for (i = 1; i < 44100; i++) if (buf[i - 1] < 0 && buf[i] >= 0) crossings++;
    hz = crossings;
    CHECK(hz > want * 0.99 && hz < want * 1.01, "pulse pitch %.1f Hz, want %.1f", hz, want);
}

/* ---------- dumper vs simulated carts ---------- */
static void fill_random(uint8_t *b, size_t n, uint32_t seed)
{
    size_t i;
    for (i = 0; i < n; i++) { seed = seed * 1103515245u + 12345u; b[i] = (uint8_t)(seed >> 16); }
    /* tag each 4K page so mirrored banks are never identical by accident */
    for (i = 0; i < n; i += 0x1000) { b[i] = (uint8_t)(i >> 12); b[i + 1] = (uint8_t)(i >> 20); }
}

static void test_dumper(void)
{
    static uint8_t prg[0x80000], out[0x80000];
    static const struct { int mapper; size_t size; } cases[] = {
        {0, 0x4000}, {0, 0x8000}, {3, 0x8000}, {1, 0x20000}, {1, 0x40000}, {1, 0x80000}, {2, 0x20000},
        {2, 0x40000}, {4, 0x40000}, {4, 0x80000}, {7, 0x20000}, {7, 0x40000}, {9, 0x20000}, {10, 0x20000},
        {11, 0x20000}, {34, 0x20000}, {66, 0x10000},
    };
    size_t i;
    for (i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        cartsim_t sim;
        cart_bus_t bus;
        long got;
        uint32_t fp;
        fill_random(prg, cases[i].size, (uint32_t)(i * 7919 + 1));
        cartsim_init(&sim, prg, cases[i].size, cases[i].mapper);
        bus = cartsim_bus(&sim);
        fp = cart_fingerprint(&bus);
        CHECK(fp == cart_fingerprint_rom(prg, cases[i].size, cases[i].mapper), "mapper %d size %u fingerprint",
              cases[i].mapper, (unsigned)cases[i].size);
        cartsim_init(&sim, prg, cases[i].size, cases[i].mapper);
        memset(out, 0, sizeof out);
        got = cart_dump_prg(&bus, cases[i].mapper, 0, out, sizeof out);
        CHECK(got == (long)cases[i].size, "mapper %d (%s) detected size %ld want %u", cases[i].mapper,
              cart_mapper_name(cases[i].mapper), got, (unsigned)cases[i].size);
        CHECK(got > 0 && memcmp(out, prg, cases[i].size) == 0, "mapper %d size %u dump mismatch", cases[i].mapper,
              (unsigned)cases[i].size);
    }
    CHECK(!cart_mapper_supported(5), "MMC5 should be unsupported");
    CHECK(crc32_buf((const uint8_t *)"123456789", 9) == 0xCBF43926u, "crc32 check value");
}

/* ---------- SPEC Part B: CPU RMW double write (criterion 7) ---------- */
static struct { uint16_t addr; uint8_t v, second; } g_wlog[8];
static int g_nw;
static void rec_wr(void *ctx, uint16_t a, uint8_t v)
{
    cpu6502_t *c = (cpu6502_t *)ctx;
    if (g_nw < 8) { g_wlog[g_nw].addr = a; g_wlog[g_nw].v = v; g_wlog[g_nw].second = c->rmw_second; }
    g_nw++;
    mem[a] = v;
}

static void rmw_case(const char *name, uint8_t op, uint8_t before, uint8_t after)
{
    cpu6502_t c;
    memset(mem, 0, sizeof mem);
    mem[0x8000] = op; mem[0x8001] = 0x00; mem[0x8002] = 0x03; /* op $0300 */
    mem[0x0300] = before;
    mem[0xFFFC] = 0x00; mem[0xFFFD] = 0x80;
    cpu_init(&c, &c, flat_rd, rec_wr);
    cpu_reset(&c);
    g_nw = 0;
    cpu_step(&c);
    CHECK(g_nw == 2 && g_wlog[0].addr == 0x0300 && g_wlog[1].addr == 0x0300, "c07 %s: %d writes", name, g_nw);
    CHECK(g_wlog[0].v == before && g_wlog[1].v == after, "c07 %s: wrote %02X then %02X, want %02X then %02X", name,
          g_wlog[0].v, g_wlog[1].v, before, after);
    CHECK(g_wlog[0].second == 0 && g_wlog[1].second == 1, "c07 %s: rmw_second %d,%d want 0,1", name,
          g_wlog[0].second, g_wlog[1].second);
    CHECK(c.rmw_second == 0 && mem[0x0300] == after, "c07 %s: rmw_second %d after, mem %02X", name, c.rmw_second,
          mem[0x0300]);
}

static void test_c07_rmw_double_write(void)
{
    cpu6502_t c;
    rmw_case("INC abs", 0xEE, 0xFF, 0x00);
    rmw_case("ASL abs", 0x0E, 0x81, 0x02);
    rmw_case("ROR abs", 0x6E, 0x01, 0x00);
    rmw_case("DCP abs", 0xCF, 0x10, 0x0F);
    rmw_case("ISC abs", 0xEF, 0x7F, 0x80);
    /* a plain store still writes once, with the flag clear */
    memset(mem, 0, sizeof mem);
    mem[0x8000] = 0x8D; mem[0x8001] = 0x00; mem[0x8002] = 0x03;
    mem[0xFFFC] = 0x00; mem[0xFFFD] = 0x80;
    cpu_init(&c, &c, flat_rd, rec_wr);
    cpu_reset(&c);
    g_nw = 0;
    cpu_step(&c);
    CHECK(g_nw == 1 && g_wlog[0].second == 0, "c07 STA abs: %d writes", g_nw);
}

/* ---------- SPEC Part B: mapper playback (criteria 8-16) ---------- */
static uint8_t g_prg[0x100000];
static nsf_player_t g_p;
#define RTS_ADDR 0xFF00u /* every test PRG has RTS here, in the fixed bank */

/* Each 4 KiB page starts with its page number; everything else 0; RTS at $FF00 of the last bank. */
static void paged_prg(size_t len)
{
    size_t i;
    memset(g_prg, 0, len);
    for (i = 0; i < len; i += 0x1000) g_prg[i] = (uint8_t)(i >> 12);
    g_prg[len - 0x100] = 0x60;
}

static int open_ex(int mapper, size_t len, uint16_t init, uint16_t play, const nsf_bank_write_t *w, uint8_t nw)
{
    nsf_cart_cfg_t cfg;
    memset(&cfg, 0, sizeof cfg);
    cfg.mapper = mapper; cfg.init_addr = init; cfg.play_addr = play; cfg.song_reg = NSF_SONG_REG_A;
    cfg.bank_writes = w; cfg.n_bank_writes = nw;
    return nsf_open_cart_ex(&g_p, g_prg, len, &cfg, 44100);
}

static int page_at(uint16_t addr) { return nsf_mem_read(&g_p, addr); }

/* 1 if the pages at $8000,$9000,...,$F000 equal want[0..7] */
static int layout_is(const int want[8])
{
    int i;
    for (i = 0; i < 8; i++) if (page_at((uint16_t)(0x8000 + i * 0x1000)) != want[i]) return 0;
    return 1;
}

static void mmc1_serial(uint16_t addr, uint8_t value)
{
    int i;
    for (i = 0; i < 5; i++) nsf_mem_write(&g_p, addr, (uint8_t)((value >> i) & 1));
}

static void test_c08_power_on_layout(void)
{
    static const int want[8] = {0, 1, 2, 3, 12, 13, 14, 15};
    static const int mappers[3] = {1, 2, 4};
    int i;
    for (i = 0; i < 3; i++) {
        paged_prg(0x10000);
        CHECK(open_ex(mappers[i], 0x10000, RTS_ADDR, RTS_ADDR, NULL, 0) == NSF_OK, "c08 open mapper %d", mappers[i]);
        CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "c08 start mapper %d", mappers[i]);
        CHECK(layout_is(want), "c08 mapper %d power-on pages %d %d %d %d %d %d %d %d", mappers[i], page_at(0x8000),
              page_at(0x9000), page_at(0xA000), page_at(0xB000), page_at(0xC000), page_at(0xD000), page_at(0xE000),
              page_at(0xF000));
    }
}

static void test_c09_mmc1_direct(void)
{
    paged_prg(0x10000);
    open_ex(1, 0x10000, RTS_ADDR, RTS_ADDR, NULL, 0);
    nsf_start_song(&g_p, 0);
    mmc1_serial(0xE000, 2);
    CHECK(page_at(0x8000) == 8 && page_at(0xC000) == 12, "c09 PRG=2: $8000 page %d, $C000 page %d",
          page_at(0x8000), page_at(0xC000));
    /* reset partway: two stray bits, then $80, then a clean 5-write sequence */
    nsf_mem_write(&g_p, 0xE000, 1);
    nsf_mem_write(&g_p, 0xE000, 1);
    nsf_mem_write(&g_p, 0xE000, 0x80);
    mmc1_serial(0xE000, 1);
    CHECK(page_at(0x8000) == 4 && page_at(0xC000) == 12, "c09 $80 reset: $8000 page %d", page_at(0x8000));
    /* control = $08: mode 2, $8000 fixed to bank 0, $C000 = PRG bank (1) */
    mmc1_serial(0x8000, 0x08);
    CHECK(page_at(0x8000) == 0 && page_at(0xC000) == 4, "c09 mode 2: $8000 page %d $C000 page %d", page_at(0x8000),
          page_at(0xC000));
    /* control = $00: mode 0, PRG 3 -> 32 KiB pair 2/3 */
    mmc1_serial(0x8000, 0x00);
    mmc1_serial(0xE000, 3);
    CHECK(page_at(0x8000) == 8 && page_at(0xB000) == 11 && page_at(0xC000) == 12 && page_at(0xF000) == 15,
          "c09 mode 0: $8000 page %d $C000 page %d", page_at(0x8000), page_at(0xC000));
    /* RTS in the fixed bank is still the one INIT used */
    CHECK(nsf_mem_read(&g_p, 0xFF00) == 0x60, "c09 fixed bank");
}

/* INC $C0FF (ROM $FF), LDA #2, 5x (STA $E000, LSR A), RTS at $C100 */
static void put_mmc1_reset_code(size_t len, int use_rmw)
{
    static const uint8_t rmw[] = {0xEE, 0xFF, 0xC0};
    static const uint8_t two_stores[] = {0xA9, 0xFF, 0x8D, 0xFF, 0xC0, 0xA9, 0x00, 0x8D, 0xFF, 0xC0};
    uint8_t *code = g_prg + len - 0x4000 + 0x100;
    size_t n = 0;
    int i;
    g_prg[len - 0x4000 + 0xFF] = 0xFF; /* $C0FF */
    if (use_rmw) { memcpy(code, rmw, sizeof rmw); n = sizeof rmw; }
    else { memcpy(code, two_stores, sizeof two_stores); n = sizeof two_stores; }
    code[n++] = 0xA9; code[n++] = 0x02;
    for (i = 0; i < 5; i++) { code[n++] = 0x8D; code[n++] = 0x00; code[n++] = 0xE0; code[n++] = 0x4A; }
    code[n] = 0x60;
}

static void test_c10_mmc1_rmw_via_cpu(void)
{
    static const nsf_bank_write_t stray = {0xE000, 0x01};
    int i;
    /* direct path: stray bit by nsf_mem_write, then the code on the CPU */
    paged_prg(0x10000);
    put_mmc1_reset_code(0x10000, 1);
    open_ex(1, 0x10000, RTS_ADDR, RTS_ADDR, NULL, 0);
    nsf_start_song(&g_p, 0);
    nsf_mem_write(&g_p, 0xE000, 1);
    g_p.cpu.pc = 0xC100;
    for (i = 0; i < 12; i++) cpu_step(&g_p.cpu); /* INC, LDA, 5x STA/LSR */
    CHECK(g_p.cpu.pc == 0xC119 && page_at(0x8000) == 8 && page_at(0xC000) == 12,
          "c10 INC reset + 5 writes: pc %04X $8000 page %d $C000 page %d", g_p.cpu.pc, page_at(0x8000),
          page_at(0xC000));
    /* the same as an INIT routine, with the stray bit injected as a bank write */
    CHECK(open_ex(1, 0x10000, 0xC100, RTS_ADDR, &stray, 1) == NSF_OK, "c10 open");
    CHECK(nsf_start_song(&g_p, 0) == NSF_OK && page_at(0x8000) == 8, "c10 INIT: $8000 page %d", page_at(0x8000));
    /* control: two plain stores ($FF then $00) are NOT an RMW, so the $00 counts and the bank is wrong */
    paged_prg(0x10000);
    put_mmc1_reset_code(0x10000, 0);
    open_ex(1, 0x10000, 0xC100, RTS_ADDR, NULL, 0);
    nsf_start_song(&g_p, 0);
    CHECK(page_at(0x8000) != 8, "c10 control: plain $00 store must shift a bit in (page %d)", page_at(0x8000));
}

static void test_c11_mmc1_512k(void)
{
    paged_prg(0x80000);
    g_prg[0x40000 - 0x100] = 0x60; /* RTS at $FF00 of the power-on fixed bank (16K bank 15) */
    CHECK(open_ex(1, 0x80000, RTS_ADDR, RTS_ADDR, NULL, 0) == NSF_OK, "c11 open 512K");
    CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "c11 start");
    CHECK(page_at(0xC000) == 60, "c11 CHR0=0: $C000 page %d want 60 (16K bank 15)", page_at(0xC000));
    mmc1_serial(0xE000, 5);
    mmc1_serial(0xA000, 0x10);
    CHECK(page_at(0xC000) == 124 && page_at(0x8000) == 84, "c11 CHR0=$10: $8000 page %d (want 84) $C000 page %d (want 124)",
          page_at(0x8000), page_at(0xC000));
    mmc1_serial(0xA000, 0x00);
    CHECK(page_at(0x8000) == 20 && page_at(0xC000) == 60, "c11 CHR0=0 again: $8000 page %d", page_at(0x8000));
}

static void test_c12_uxrom_cpu_wins(void)
{
    static const uint16_t addrs[] = {0x8000, 0x8123, 0xBFFF, 0xC000, 0xD456, 0xFFF0};
    size_t i;
    paged_prg(0x10000);
    open_ex(2, 0x10000, RTS_ADDR, RTS_ADDR, NULL, 0);
    nsf_start_song(&g_p, 0);
    for (i = 0; i < sizeof addrs / sizeof addrs[0]; i++) {
        uint8_t rom;
        nsf_mem_write(&g_p, 0x8000, 1);
        rom = (uint8_t)nsf_mem_read(&g_p, addrs[i]);
        nsf_mem_write(&g_p, addrs[i], 2);
        CHECK(page_at(0x8000) == 8 && page_at(0xB000) == 11 && page_at(0xC000) == 12 && page_at(0xF000) == 15,
              "c12 write 2 to %04X (ROM byte %02X): $8000 page %d $C000 page %d", addrs[i], rom, page_at(0x8000),
              page_at(0xC000));
    }
    nsf_mem_write(&g_p, 0x9000, 6); /* 6 % 4 = bank 2 */
    CHECK(page_at(0x8000) == 8, "c12 value wraps modulo bank count");
}

static void test_c13_mmc3(void)
{
    static const uint16_t ignored[] = {0xA000, 0xA001, 0xC000, 0xC001, 0xE000, 0xE001, 0xBFFE, 0xFFFF};
    int before[8], i;
    size_t k;
    paged_prg(0x10000);
    open_ex(4, 0x10000, RTS_ADDR, RTS_ADDR, NULL, 0);
    nsf_start_song(&g_p, 0);
    nsf_mem_write(&g_p, 0x8000, 0x06);
    nsf_mem_write(&g_p, 0x8001, 5);
    CHECK(page_at(0x8000) == 10 && page_at(0x9000) == 11, "c13 R6=5: $8000 page %d", page_at(0x8000));
    nsf_mem_write(&g_p, 0x8000, 0x46);
    CHECK(page_at(0x8000) == 12 && page_at(0xC000) == 10 && page_at(0xE000) == 14,
          "c13 mode 1: $8000 page %d (want 12) $C000 page %d (want 10)", page_at(0x8000), page_at(0xC000));
    nsf_mem_write(&g_p, 0x9FFE, 0x07); /* mirror of $8000: select R7 */
    nsf_mem_write(&g_p, 0x9FFF, 3);    /* mirror of $8001 */
    CHECK(page_at(0xA000) == 6, "c13 R7=3 via mirrors: $A000 page %d", page_at(0xA000));
    for (i = 0; i < 8; i++) before[i] = page_at((uint16_t)(0x8000 + i * 0x1000));
    for (k = 0; k < sizeof ignored / sizeof ignored[0]; k++) {
        nsf_mem_write(&g_p, ignored[k], 0x00);
        nsf_mem_write(&g_p, ignored[k], 0xFF);
        nsf_mem_write(&g_p, ignored[k], 0x41);
    }
    CHECK(layout_is(before), "c13 $A000-$FFFF writes changed the mapping");
}

static void test_c14_mapper0_and_nsf_ignore_writes(void)
{
    static const int want[8] = {0, 1, 2, 3, 4, 5, 6, 7};
    static uint8_t nsf[128 + 0x2000];
    paged_prg(0x8000);
    CHECK(nsf_open_cart(&g_p, g_prg, 0x8000, RTS_ADDR, RTS_ADDR, NSF_SONG_REG_A, 44100) == NSF_OK, "c14 open NROM");
    nsf_start_song(&g_p, 0);
    nsf_mem_write(&g_p, 0x8000, 0x01);
    nsf_mem_write(&g_p, 0xE000, 0x80);
    nsf_mem_write(&g_p, 0xFFFF, 0x03);
    CHECK(layout_is(want), "c14 NROM: $8000+ writes changed reads");
    /* NSF mode, bankswitched: $8000+ writes are ignored; $5FF8 still banks */
    memset(nsf, 0, sizeof nsf);
    memcpy(nsf, "NESM\x1A", 5);
    nsf[5] = 1; nsf[6] = 1; nsf[7] = 1;
    nsf[8] = 0x00; nsf[9] = 0x80; nsf[10] = 0x00; nsf[11] = 0x80; nsf[12] = 0x00; nsf[13] = 0x80;
    nsf[0x70] = 0; nsf[0x71] = 1;
    nsf[128] = 0x60;               /* page 0: RTS */
    nsf[128 + 0x1000] = 0xAB;      /* page 1 marker */
    CHECK(nsf_open(&g_p, nsf, sizeof nsf, 44100) == NSF_OK && nsf_start_song(&g_p, 0) == NSF_OK, "c14 nsf open");
    nsf_mem_write(&g_p, 0x8000, 0x01);
    nsf_mem_write(&g_p, 0x8001, 0x01);
    CHECK(nsf_mem_read(&g_p, 0x8000) == 0x60 && nsf_mem_read(&g_p, 0x9000) == 0xAB, "c14 NSF: $8000+ write changed reads");
    nsf_mem_write(&g_p, 0x5FF8, 1);
    CHECK(nsf_mem_read(&g_p, 0x8000) == 0xAB, "c14 NSF: $5FF8 banking still works");
}

static void test_c15_open_errors(void)
{
    nsf_bank_write_t nine[9];
    static const nsf_bank_write_t low = {0x7FFF, 0};
    static const int ok_mappers[3] = {1, 2, 4};
    static const size_t ok_sizes[3] = {0x8000, 0x20000, 0x80000};
    int i, j;
    for (i = 0; i < 9; i++) { nine[i].addr = (uint16_t)(0x8000 + i); nine[i].value = (uint8_t)i; }
    memset(g_prg, 0, 0x100000);
    CHECK(open_ex(3, 0x8000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_MAPPER, "c15 mapper 3");
    CHECK(open_ex(5, 0x8000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_MAPPER, "c15 mapper 5");
    CHECK(open_ex(4, 0x10000, 0x8000, 0x8000, nine, 9) == NSF_ERR_MAPPER, "c15 9 bank writes");
    CHECK(open_ex(4, 0x10000, 0x8000, 0x8000, nine, 8) == NSF_OK, "c15 8 bank writes");
    CHECK(open_ex(1, 0x4000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_SIZE, "c15 mapper 1 at 16K");
    CHECK(open_ex(4, 0xC000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_SIZE, "c15 mapper 4 at 48K");
    CHECK(open_ex(2, 0x100000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_SIZE, "c15 mapper 2 at 1M");
    CHECK(open_ex(0, 0x10000, 0x8000, 0x8000, NULL, 0) == NSF_ERR_SIZE, "c15 mapper 0 at 64K");
    CHECK(open_ex(1, 0x8000, 0x7FFF, 0x8000, NULL, 0) == NSF_ERR_ADDR, "c15 init below $8000");
    CHECK(open_ex(1, 0x8000, 0x8000, 0x6000, NULL, 0) == NSF_ERR_ADDR, "c15 play below $8000");
    CHECK(open_ex(1, 0x8000, 0x8000, 0x8000, &low, 1) == NSF_ERR_ADDR, "c15 bank write below $8000");
    for (i = 0; i < 3; i++)
        for (j = 0; j < 3; j++)
            CHECK(open_ex(ok_mappers[i], ok_sizes[j], 0x8000, 0x8000, NULL, 0) == NSF_OK, "c15 mapper %d size %u",
                  ok_mappers[i], (unsigned)ok_sizes[j]);
}

static void test_c16_bank_writes(void)
{
    /* MMC3, code in the fixed 8K bank 7 ($E000). INIT: enable pulse 1. PLAY: record the page at $8000,
     * map R6 = 0, record again, play a note from the page at $A000, then step R7 (so a missing
     * power-on reset in nsf_start_song would change the next render). */
    static const uint8_t init[] = {0xA9, 0x0F, 0x8D, 0x15, 0x40, 0xA9, 0xBF, 0x8D, 0x00, 0x40, 0x60};
    static const uint8_t play[] = {
        0xAD, 0x00, 0x80, 0x85, 0x10,             /* LDA $8000; STA $10 */
        0xA9, 0x06, 0x8D, 0x00, 0x80,             /* LDA #6; STA $8000 */
        0xA9, 0x00, 0x8D, 0x01, 0x80,             /* LDA #0; STA $8001  (R6 = 0) */
        0xAD, 0x00, 0x80, 0x85, 0x11,             /* LDA $8000; STA $11 */
        0xAD, 0x00, 0xA0, 0x09, 0x80, 0x8D, 0x02, 0x40, /* LDA $A000; ORA #$80; STA $4002 */
        0xA9, 0x08, 0x8D, 0x03, 0x40,             /* LDA #8; STA $4003 */
        0xA9, 0x07, 0x8D, 0x00, 0x80,             /* LDA #7; STA $8000 */
        0xAD, 0x00, 0xA0, 0x4A, 0x18, 0x69, 0x01, 0x8D, 0x01, 0x80, /* R7 = page/2 + 1 */
        0x60};
    static const nsf_bank_write_t w[2] = {{0x8000, 0x06}, {0x8001, 0x05}};
    static int16_t a[6000], b[6000];
    paged_prg(0x10000);
    memcpy(g_prg + 0xE100, init, sizeof init);
    memcpy(g_prg + 0xE200, play, sizeof play);
    CHECK(open_ex(4, 0x10000, 0xE100, 0xE200, w, 2) == NSF_OK, "c16 open");
    CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "c16 start");
    CHECK(page_at(0x8000) == 10, "c16 bank writes before INIT: $8000 page %d want 10", page_at(0x8000));
    nsf_render(&g_p, a, sizeof a / sizeof a[0]);
    CHECK(g_p.frames >= 5, "c16 frames %u", (unsigned)g_p.frames);
    CHECK(g_p.ram[0x10] == 10 && g_p.ram[0x11] == 0, "c16 PLAY started with page %d (want 10), remapped to %d",
          g_p.ram[0x10], g_p.ram[0x11]);
    CHECK(page_at(0x8000) == 0, "c16 no restore after PLAY: $8000 page %d", page_at(0x8000));
    CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "c16 restart");
    nsf_render(&g_p, b, sizeof b / sizeof b[0]);
    CHECK(memcmp(a, b, sizeof a) == 0, "c16 two nsf_start_song renders differ");
    /* caller's array may go away: the player copied it */
    CHECK(g_p.n_bank_writes == 2 && g_p.bank_writes[1].addr == 0x8001 && g_p.bank_writes[1].value == 5,
          "c16 bank writes copied");
}

/* ---------- SPEC Part B: player mapper vs host/cartsim.h (criterion 17) ---------- */
static void test_c17_cross_check_cartsim(void)
{
    static const struct { int mapper; size_t size; uint32_t seed; } cases[] = {
        {1, 0x20000, 101}, {1, 0x80000, 202}, {2, 0x20000, 303}, {4, 0x20000, 404},
    };
    size_t i;
    for (i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        cartsim_t sim;
        uint32_t rng = cases[i].seed;
        size_t len = cases[i].size;
        /* RTS in the power-on fixed bank (MMC1 512K: last bank of the lower 256K) */
        size_t rts = (cases[i].mapper == 1 && len == 0x80000) ? 0x40000 - 0x100 : len - 0x100;
        int step, bad = -1, k;
        fill_random(g_prg, len, cases[i].seed);
        g_prg[rts] = 0x60;
        if (cases[i].mapper == 2) g_prg[len - 0x10] = 0xFF; /* $FFF0: no bus-conflict effect in cartsim */
        CHECK(open_ex(cases[i].mapper, len, RTS_ADDR, RTS_ADDR, NULL, 0) == NSF_OK, "c17 open");
        CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "c17 start mapper %d", cases[i].mapper);
        cartsim_init(&sim, g_prg, len, cases[i].mapper);
        sim.shift = 0x10;
        sim.mmc1[0] = 0x0C; sim.mmc1[1] = 0; sim.mmc1[2] = 0; sim.mmc1[3] = 0;
        sim.reg[0] = 0;
        sim.mmc3_sel = 0; sim.reg[6] = 0; sim.reg[7] = 1;
        for (step = -1; step < 10000 && bad < 0; step++) {
            if (step >= 0) {
                uint16_t a;
                uint8_t v;
                rng = rng * 1103515245u + 12345u;
                a = (uint16_t)(0x8000 | ((rng >> 8) & 0x7FFF));
                rng = rng * 1103515245u + 12345u;
                v = (uint8_t)(rng >> 16);
                if (cases[i].mapper == 1 && ((rng >> 24) & 7)) v &= 0x7F; /* mostly data bits, some resets */
                if (cases[i].mapper == 2) a = 0xFFF0;
                nsf_mem_write(&g_p, a, v);
                sim_write(&sim, a, v);
            }
            for (k = 0; k < 16; k++) {
                uint16_t a = (uint16_t)(0x8000 + (k >> 1) * 0x1000 + ((k & 1) ? 0x0FFF : 0));
                if (nsf_mem_read(&g_p, a) != sim_read(&sim, a)) {
                    printf("c17 mismatch: mapper %d size %u seed %u step %d addr %04X player %02X cartsim %02X\n",
                           cases[i].mapper, (unsigned)len, (unsigned)cases[i].seed, step, a, nsf_mem_read(&g_p, a),
                           sim_read(&sim, a));
                    bad = step;
                    break;
                }
            }
        }
        CHECK(bad < 0, "c17 mapper %d size %u seed %u diverged at step %d", cases[i].mapper, (unsigned)len,
              (unsigned)cases[i].seed, bad);
    }
}

/* ---------- Sentinel (QA) additions: D5 edge cases the builder's tests don't reach ---------- */
/* D5: bank writes are NOT applied while PLAY is still running from the previous frame (in_play).
 * PLAY reads $8000, maps R6 = 0, busy-waits ~2 frames, then reads $8000 again. If the player
 * re-applied the bank writes at the frame boundary mid-PLAY, the second read would see bank 5. */
static void test_s16_no_bank_writes_while_in_play(void)
{
    static const uint8_t play[] = {
        0xAD, 0x00, 0x80, 0x85, 0x10,       /* E200 LDA $8000; STA $10 */
        0xA9, 0x06, 0x8D, 0x00, 0x80,       /* E205 LDA #6; STA $8000 */
        0xA9, 0x00, 0x8D, 0x01, 0x80,       /* E20A LDA #0; STA $8001 (R6 = 0) */
        0xA0, 0x28,                         /* E20F LDY #40 */
        0xA2, 0x00,                         /* E211 LDX #0 */
        0xCA, 0xD0, 0xFD,                   /* E213 DEX; BNE E213 */
        0x88, 0xD0, 0xF8,                   /* E216 DEY; BNE E211 */
        0xAD, 0x00, 0x80, 0x85, 0x11,       /* E219 LDA $8000; STA $11 */
        0xE6, 0x12,                         /* E21E INC $12 */
        0x60};                              /* E220 RTS */
    static const nsf_bank_write_t w[2] = {{0x8000, 0x06}, {0x8001, 0x05}};
    static int16_t buf[44100 / 2];
    paged_prg(0x10000);
    memcpy(g_prg + 0xE200, play, sizeof play);
    CHECK(open_ex(4, 0x10000, RTS_ADDR, 0xE200, w, 2) == NSF_OK, "s16a open");
    CHECK(nsf_start_song(&g_p, 0) == NSF_OK, "s16a start");
    nsf_render(&g_p, buf, sizeof buf / sizeof buf[0]);
    CHECK(g_p.ram[0x12] >= 2, "s16a PLAY completed %d times (want >= 2)", g_p.ram[0x12]);
    CHECK(g_p.ram[0x10] == 10, "s16a new PLAY started with page %d (want 10)", g_p.ram[0x10]);
    CHECK(g_p.ram[0x11] == 0, "s16a bank writes re-applied mid-PLAY: $8000 page %d at PLAY end (want 0)",
          g_p.ram[0x11]);
}

/* D5: bank writes go in after the power-on reset and before INIT, with the song in the register.
 * MMC1, bank writes select 16K bank 2 serially; INIT reads $8000 and stores A (song) and the page. */
static void test_s16_bank_writes_before_init_reach_init(void)
{
    static const uint8_t init[] = {0x85, 0x20, 0xAD, 0x00, 0x80, 0x85, 0x21, 0x60}; /* STA $20; LDA $8000; STA $21; RTS */
    static const nsf_bank_write_t w[5] = {{0xE000, 0}, {0xE000, 1}, {0xE000, 0}, {0xE000, 0}, {0xE000, 0}};
    int song;
    paged_prg(0x10000);
    memcpy(g_prg + 0xE100, init, sizeof init); /* 16K bank 3 = $C000 in mode 3: $E100 */
    CHECK(open_ex(1, 0x10000, 0xE100, RTS_ADDR, w, 5) == NSF_OK, "s16b open");
    for (song = 0; song < 3; song++) {
        CHECK(nsf_start_song(&g_p, song) == NSF_OK, "s16b start %d", song);
        CHECK(g_p.ram[0x20] == song && g_p.ram[0x21] == 8, "s16b song %d: INIT saw A=%d page %d (want page 8)", song,
              g_p.ram[0x20], g_p.ram[0x21]);
    }
}

/* ---------- SPEC Part C: jukebox.c state machine on fake ops (criteria 31-35) ---------- */
typedef struct {
    long dump_n;
    uint32_t dump_crc;
    int open_rc;
    uint8_t fail_song[256];   /* start(song) fails when set */
    char log[512];            /* "DUMP,OPEN,START 7,STOP,BEEP 1," ... */
    int n_dump, n_open, n_start, n_stop, n_beep_unknown, n_beep_error;
    int loaded_at_dump;       /* jb->loaded seen when dump was called */
    const jb_t *jb;
} fake_t;

static void fk_log(fake_t *f, const char *item)
{
    size_t n = strlen(f->log);
    snprintf(f->log + n, sizeof f->log - n, "%s,", item);
}
static long fk_dump(void *ctx, uint32_t *crc)
{
    fake_t *f = (fake_t *)ctx;
    f->n_dump++;
    f->loaded_at_dump = f->jb ? f->jb->loaded : -1;
    fk_log(f, "DUMP");
    *crc = f->dump_crc;
    return f->dump_n;
}
static int fk_open(void *ctx, const jb_cart_t *c, size_t len)
{
    fake_t *f = (fake_t *)ctx;
    (void)c; (void)len;
    f->n_open++;
    fk_log(f, "OPEN");
    return f->open_rc;
}
static int fk_start(void *ctx, int song)
{
    fake_t *f = (fake_t *)ctx;
    char item[32];
    f->n_start++;
    snprintf(item, sizeof item, "START %d %s", song, f->fail_song[song & 255] ? "err" : "ok");
    fk_log(f, item);
    return f->fail_song[song & 255] ? NSF_ERR_SONG : NSF_OK;
}
static void fk_stop(void *ctx) { fake_t *f = (fake_t *)ctx; f->n_stop++; fk_log(f, "STOP"); }
static void fk_beep(void *ctx, int kind)
{
    fake_t *f = (fake_t *)ctx;
    if (kind == JB_BEEP_UNKNOWN) { f->n_beep_unknown++; fk_log(f, "BEEP UNKNOWN"); }
    else { f->n_beep_error++; fk_log(f, "BEEP ERROR"); }
}
static void fk_clear(fake_t *f)
{
    f->log[0] = 0;
    f->n_dump = f->n_open = f->n_start = f->n_stop = f->n_beep_unknown = f->n_beep_error = 0;
}

static uint8_t g_jb_tracks[3] = {10, 11, 12};
static jb_cart_t g_jb_db[2];

/* Fresh box with a 3-track known cart (CRC 1234ABCD, 32 KiB) and a decoy entry. */
static void jb_setup(jb_t *jb, fake_t *f, uint16_t max_seconds)
{
    jb_ops_t ops;
    memset(f, 0, sizeof *f);
    memset(g_jb_db, 0, sizeof g_jb_db);
    g_jb_db[0].crc32 = 0x0BADF00Du; g_jb_db[0].prg_size = 0x4000; g_jb_db[0].tracks = g_jb_tracks;
    g_jb_db[0].track_count = 1; g_jb_db[0].max_seconds = 150;
    g_jb_db[1].crc32 = 0x1234ABCDu; g_jb_db[1].prg_size = 0x8000; g_jb_db[1].tracks = g_jb_tracks;
    g_jb_db[1].track_count = 3; g_jb_db[1].max_seconds = max_seconds; g_jb_db[1].init = 0x8000; g_jb_db[1].play = 0x8003;
    f->dump_n = 0x8000; f->dump_crc = 0x1234ABCDu; f->open_rc = NSF_OK;
    ops.ctx = f; ops.dump = fk_dump; ops.open = fk_open; ops.start = fk_start; ops.stop = fk_stop; ops.beep = fk_beep;
    jb_init(jb, &ops, g_jb_db, 2, 44100);
    f->jb = jb;
}

/* Put the box into each state: INSERT, PLAYING, PAUSED, UNKNOWN, ERROR. */
static void jb_reach(jb_t *jb, fake_t *f, int state)
{
    jb_setup(jb, f, 150);
    if (state == JB_UNKNOWN) f->dump_crc = 0xDEADBEEFu;
    if (state == JB_ERROR) f->open_rc = NSF_ERR_ADDR;
    if (state != JB_INSERT) jb_cart_in(jb);
    if (state == JB_PAUSED) jb_button(jb, JB_BTN_PLAY);
    fk_clear(f);
}

static void test_c31_load_and_lookup(void)
{
    jb_t jb;
    fake_t f;
    static const int others[4] = {JB_PLAYING, JB_PAUSED, JB_UNKNOWN, JB_ERROR};
    int i;
    jb_setup(&jb, &f, 150);
    jb_cart_in(&jb);
    CHECK(!strcmp(f.log, "DUMP,OPEN,START 10 ok,") && jb.state == JB_PLAYING && jb.track == 0 && jb.loaded == 1,
          "c31 known cart: log '%s' state %d track %d", f.log, jb.state, jb.track);
    CHECK(jb_audio_running(&jb), "c31 audio running in PLAYING");

    jb_setup(&jb, &f, 150);
    f.dump_n = 0x4000; /* DB CRC, different size */
    jb_cart_in(&jb);
    CHECK(jb.state == JB_UNKNOWN && f.n_beep_unknown == 1 && f.n_open == 0 && !strcmp(f.log, "DUMP,BEEP UNKNOWN,"),
          "c31 wrong size: state %d log '%s'", jb.state, f.log);
    for (i = 0; i < 2; i++) {
        jb_setup(&jb, &f, 150);
        f.dump_n = i ? 0 : -2; /* n <= 0 never looks up, even with a matching CRC */
        jb_cart_in(&jb);
        CHECK(jb.state == JB_UNKNOWN && f.n_beep_unknown == 1 && f.n_open == 0, "c31 n=%ld: state %d log '%s'",
              f.dump_n, jb.state, f.log);
    }
    jb_setup(&jb, &f, 150);
    f.open_rc = NSF_ERR_ADDR;
    jb_cart_in(&jb);
    CHECK(jb.state == JB_ERROR && f.n_beep_error == 1 && f.n_start == 0 && f.n_stop == 0 && jb.loaded == 0 &&
          !strcmp(f.log, "DUMP,OPEN,BEEP ERROR,"), "c31 open fails: state %d log '%s'", jb.state, f.log);
    CHECK(!jb_audio_running(&jb), "c31 no audio in ERROR");

    for (i = 0; i < 4; i++) {
        int before;
        jb_reach(&jb, &f, others[i]);
        before = jb.state;
        jb_cart_in(&jb);
        CHECK(jb.state == before && f.log[0] == 0, "c31 cart_in in state %d: now %d, log '%s'", before, jb.state, f.log);
    }
}

static void test_c32_buttons(void)
{
    jb_t jb;
    fake_t f;
    static const int idle[3] = {JB_INSERT, JB_UNKNOWN, JB_ERROR};
    int i, b;
    jb_reach(&jb, &f, JB_PLAYING);
    jb_button(&jb, JB_BTN_NEXT); CHECK(jb.track == 1, "c32 NEXT 1: track %d", jb.track);
    jb_button(&jb, JB_BTN_NEXT); CHECK(jb.track == 2, "c32 NEXT 2: track %d", jb.track);
    jb_button(&jb, JB_BTN_NEXT); CHECK(jb.track == 0, "c32 NEXT 3: track %d (wrap)", jb.track);
    CHECK(!strcmp(f.log, "START 11 ok,START 12 ok,START 10 ok,"), "c32 NEXT x3 log '%s'", f.log);
    fk_clear(&f);
    jb_button(&jb, JB_BTN_PREV);
    CHECK(jb.track == 2 && jb.state == JB_PLAYING && !strcmp(f.log, "START 12 ok,"), "c32 PREV from 0: track %d log '%s'",
          jb.track, f.log);
    fk_clear(&f);
    jb_button(&jb, JB_BTN_PLAY);
    CHECK(jb.state == JB_PAUSED && f.log[0] == 0 && !jb_audio_running(&jb), "c32 PLAY -> PAUSED: state %d log '%s'",
          jb.state, f.log);
    jb_button(&jb, JB_BTN_PLAY);
    CHECK(jb.state == JB_PLAYING && f.log[0] == 0, "c32 PLAY -> PLAYING: state %d", jb.state);
    jb_button(&jb, JB_BTN_PLAY);
    jb_button(&jb, JB_BTN_NEXT);
    CHECK(jb.state == JB_PLAYING && jb.track == 0, "c32 NEXT from PAUSED: state %d track %d", jb.state, jb.track);
    jb_button(&jb, JB_BTN_PLAY);
    jb_button(&jb, JB_BTN_PREV);
    CHECK(jb.state == JB_PLAYING && jb.track == 2, "c32 PREV from PAUSED: state %d track %d", jb.state, jb.track);
    for (i = 0; i < 3; i++) {
        for (b = JB_BTN_PREV; b <= JB_BTN_NEXT; b++) {
            jb_reach(&jb, &f, idle[i]);
            jb_button(&jb, b);
            CHECK(jb.state == idle[i] && f.log[0] == 0, "c32 button %d in state %d: now %d, log '%s'", b, idle[i],
                  jb.state, f.log);
        }
    }
}

static void test_c33_auto_advance(void)
{
    jb_t jb;
    fake_t f;
    int i;
    jb_setup(&jb, &f, 1);
    jb_cart_in(&jb);
    for (i = 0; i < 172; i++) jb_rendered(&jb, 256, 0.0f);
    CHECK(jb.track == 0 && jb.track_samples == 44032, "c33 max_seconds 1: after 172 chunks track %d samples %u",
          jb.track, (unsigned)jb.track_samples);
    jb_rendered(&jb, 256, 0.0f);
    CHECK(jb.track == 1 && jb.track_samples == 0, "c33 max_seconds 1: 173rd chunk -> track %d samples %u", jb.track,
          (unsigned)jb.track_samples);

    jb_setup(&jb, &f, 60);
    jb_cart_in(&jb);
    for (i = 0; i < 861; i++) jb_rendered(&jb, 256, 3.01f);
    CHECK(jb.track == 0 && jb.track_samples == 220416, "c33 silence: after 861 chunks track %d samples %u", jb.track,
          (unsigned)jb.track_samples);
    jb_rendered(&jb, 256, 3.01f);
    CHECK(jb.track == 1 && jb.track_samples == 0, "c33 silence: 862nd chunk -> track %d", jb.track);

    jb_setup(&jb, &f, 60);
    jb_cart_in(&jb);
    for (i = 0; i < 1000; i++) jb_rendered(&jb, 256, 3.0f);
    CHECK(jb.track == 0 && jb.track_samples == 256000, "c33 silence exactly 3.0: track %d samples %u", jb.track,
          (unsigned)jb.track_samples);

    jb_reach(&jb, &f, JB_PAUSED);
    jb_rendered(&jb, 256, 9.0f);
    CHECK(jb.state == JB_PAUSED && jb.track_samples == 0 && f.log[0] == 0, "c33 rendered in PAUSED changed state");
    jb_reach(&jb, &f, JB_INSERT);
    jb_rendered(&jb, 100000000u, 9.0f);
    CHECK(jb.state == JB_INSERT && jb.track_samples == 0 && f.log[0] == 0, "c33 rendered in INSERT changed state");
}

static void test_c34_skip_rule(void)
{
    jb_t jb;
    fake_t f;
    jb_setup(&jb, &f, 1);
    f.fail_song[10] = 1;
    jb_cart_in(&jb);
    CHECK(jb.state == JB_PLAYING && jb.track == 1 && !strcmp(f.log, "DUMP,OPEN,START 10 err,START 11 ok,"),
          "c34 a fails on load: track %d log '%s'", jb.track, f.log);

    jb_setup(&jb, &f, 1);
    jb_cart_in(&jb);
    jb_button(&jb, JB_BTN_PREV); /* -> c */
    f.fail_song[11] = 1;
    fk_clear(&f);
    jb_button(&jb, JB_BTN_PREV);
    CHECK(jb.state == JB_PLAYING && jb.track == 0 && !strcmp(f.log, "START 11 err,START 10 ok,"),
          "c34 PREV from c with b failing: track %d log '%s'", jb.track, f.log);

    jb_setup(&jb, &f, 1);
    jb_cart_in(&jb);
    jb_button(&jb, JB_BTN_PREV); /* -> c */
    f.fail_song[10] = 1;
    fk_clear(&f);
    while (jb.track == 2) jb_rendered(&jb, 256, 0.0f);
    CHECK(jb.state == JB_PLAYING && jb.track == 1 && !strcmp(f.log, "START 10 err,START 11 ok,"),
          "c34 auto-advance from c with a failing: track %d log '%s'", jb.track, f.log);

    jb_setup(&jb, &f, 1);
    f.fail_song[10] = f.fail_song[11] = f.fail_song[12] = 1;
    jb_cart_in(&jb);
    CHECK(f.n_start == 3 && jb.state == JB_ERROR && jb.loaded == 0 && jb.track == -1 &&
          !strcmp(f.log, "DUMP,OPEN,START 10 err,START 11 err,START 12 err,STOP,BEEP ERROR,"),
          "c34 all fail: state %d loaded %d log '%s'", jb.state, jb.loaded, f.log);
}

static void test_c35_cart_out(void)
{
    jb_t jb;
    fake_t f;
    static const int states[5] = {JB_PLAYING, JB_PAUSED, JB_UNKNOWN, JB_ERROR, JB_INSERT};
    int i;
    for (i = 0; i < 5; i++) {
        int want_stop = states[i] == JB_PLAYING || states[i] == JB_PAUSED;
        jb_reach(&jb, &f, states[i]);
        jb_cart_out(&jb);
        CHECK(f.n_stop == want_stop && jb.state == JB_INSERT && jb.track == -1 && jb.cart == NULL && jb.loaded == 0,
              "c35 cart_out from %d: %d stop(s), state %d track %d", states[i], f.n_stop, jb.state, jb.track);
        jb_cart_out(&jb);
        CHECK(f.n_stop == want_stop, "c35 second cart_out from %d called stop again", states[i]);
    }
    jb_reach(&jb, &f, JB_PLAYING);
    jb_cart_out(&jb);
    fk_clear(&f);
    jb_cart_in(&jb);
    CHECK(f.n_dump == 1 && f.loaded_at_dump == 0 && jb.state == JB_PLAYING, "c35 re-insert: dumps %d loaded %d",
          f.n_dump, f.loaded_at_dump);
}

/* ---------- SPEC Part C: the dumper under cart pulls (criterion 47) ---------- */
static void test_c47_dumper_pulls(void)
{
    static uint8_t prg[0x80000], out[0x80000 + 64];
    static const struct { int mapper; size_t size; } cases[] = {
        {0, 0x4000}, {0, 0x8000}, {3, 0x8000}, {1, 0x20000}, {1, 0x40000}, {1, 0x80000}, {2, 0x20000},
        {2, 0x40000}, {4, 0x40000}, {4, 0x80000}, {7, 0x20000}, {7, 0x40000}, {9, 0x20000}, {10, 0x20000},
        {11, 0x20000}, {34, 0x20000}, {66, 0x10000},
    };
    static const char *const mode_name[3] = {"FF", "RAND", "LAST"};
    static const size_t caps[2] = {0x80000, 0x4000};
    size_t i;
    uint32_t max_reads = 0;
    int bad = 0;
    for (i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        uint32_t size = (uint32_t)cases[i].size;
        uint32_t pulls[7];
        int p, m, c;
        pulls[0] = 0; pulls[1] = 1; pulls[2] = 100; pulls[3] = 4096; pulls[4] = size / 2; pulls[5] = size - 1;
        pulls[6] = CARTSIM_NEVER;
        fill_random(prg, size, (uint32_t)(i * 7919 + 1));
        for (p = 0; p < 7; p++) {
            for (m = 0; m < 3; m++) {
                for (c = 0; c < 2; c++) {
                    cartsim_t sim;
                    cart_bus_t bus;
                    long got;
                    int k, canary_ok = 1;
                    size_t cap = caps[c];
                    for (k = 0; k < 64; k++) out[cap + k] = (uint8_t)(0x5A ^ k);
                    cartsim_init(&sim, prg, size, cases[i].mapper);
                    cartsim_pull(&sim, pulls[p], m, 0x9E3779B9u ^ (uint32_t)(i * 31 + (size_t)p));
                    bus = cartsim_bus(&sim);
                    got = cart_dump_prg(&bus, cases[i].mapper, 0, out, cap);
                    for (k = 0; k < 64; k++) if (out[cap + k] != (uint8_t)(0x5A ^ k)) canary_ok = 0;
                    if (sim.reads > max_reads) max_reads = sim.reads;
                    if (!(got <= (long)cap && canary_ok && sim.reads <= 4194304u) ||
                        (pulls[p] == CARTSIM_NEVER && c == 0 && (got != (long)size || memcmp(out, prg, size)))) {
                        if (bad++ < 5)
                            printf("c47 mapper %d size %u pull %u mode %s cap %u: got %ld canary %s reads %u\n",
                                   cases[i].mapper, (unsigned)size, (unsigned)pulls[p], mode_name[m], (unsigned)cap,
                                   got, canary_ok ? "ok" : "CHANGED", (unsigned)sim.reads);
                    }
                    CHECK(got <= (long)cap && canary_ok,
                          "c47 mapper %d size %u pull %u mode %s cap %u: got %ld, canary %s", cases[i].mapper,
                          (unsigned)size, (unsigned)pulls[p], mode_name[m], (unsigned)cap, got,
                          canary_ok ? "ok" : "CHANGED");
                    CHECK(sim.reads <= 4194304u, "c47 mapper %d size %u pull %u mode %s cap %u: %u reads",
                          cases[i].mapper, (unsigned)size, (unsigned)pulls[p], mode_name[m], (unsigned)cap,
                          (unsigned)sim.reads);
                    if (pulls[p] == CARTSIM_NEVER && c == 0)
                        CHECK(got == (long)size && memcmp(out, prg, size) == 0,
                              "c47 mapper %d size %u pull never mode %s cap %u: dump differs from the ROM (got %ld)",
                              cases[i].mapper, (unsigned)size, mode_name[m], (unsigned)cap, got);
                }
            }
        }
    }
    printf("c47 dumper under pulls: %d case(s) failed, at most %u bus reads per dump\n", bad, (unsigned)max_reads);
}

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : "tests/data";
    test_cpu_basics();
    test_nestest(dir);
    test_apu_pitch();
    test_dumper();
    test_c07_rmw_double_write();
    test_c08_power_on_layout();
    test_c09_mmc1_direct();
    test_c10_mmc1_rmw_via_cpu();
    test_c11_mmc1_512k();
    test_c12_uxrom_cpu_wins();
    test_c13_mmc3();
    test_c14_mapper0_and_nsf_ignore_writes();
    test_c15_open_errors();
    test_c16_bank_writes();
    test_c17_cross_check_cartsim();
    test_s16_no_bank_writes_while_in_play();
    test_s16_bank_writes_before_init_reach_init();
    test_c31_load_and_lookup();
    test_c32_buttons();
    test_c33_auto_advance();
    test_c34_skip_rule();
    test_c35_cart_out();
    test_c47_dumper_pulls();
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
