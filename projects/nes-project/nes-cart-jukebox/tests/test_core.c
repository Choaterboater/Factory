/* test_core.c - unit tests for the NES Cart Jukebox core.
 * Usage: test_core [DATA_DIR]   (DATA_DIR may hold nestest.nes + nestest.log) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cartdump.h"
#include "cartsim.h"
#include "cpu6502.h"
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

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : "tests/data";
    test_cpu_basics();
    test_nestest(dir);
    test_apu_pitch();
    test_dumper();
    printf("%d passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
