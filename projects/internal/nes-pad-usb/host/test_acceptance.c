/* Independent acceptance tests (Sentinel, QA) for SPEC criteria 9-27. Written from SPEC.md only, separately
 * from the builder's host/test_nes_pad.c: its own fake CD4021 with an event log, a reference model of the
 * debouncer and of the send decision, and seeded random comparisons against them.
 * The exit code is the number of failed checks. */
#include <stdio.h>
#include <string.h>

#include "app_core.h"
#include "nes_pad.h"

static int failures;
static const char *current;

#define EXPECT(cond)                                                                   \
    do {                                                                               \
        if (!(cond)) {                                                                 \
            printf("  FAIL [%s] %s:%d: %s\n", current, __FILE__, __LINE__, #cond);     \
            failures++;                                                                \
        }                                                                              \
    } while (0)

/* ---- Fake CD4021 with an event log --------------------------------------------------------------------
 * LATCH high: parallel load (continuously). CLOCK rising edge with LATCH low: shift one place toward the
 * output, filling from serial_in. DATA = current output bit. Parallel inputs are active-low. */
enum { EV_LATCH_HI, EV_LATCH_LO, EV_CLOCK_HI, EV_CLOCK_LO, EV_DELAY, EV_READ };
typedef struct {
    int kind;
    uint32_t us;
    int latch, clock;
} ev_t;

typedef struct {
    uint8_t pressed;
    int serial_in;
    uint16_t shift; /* bit 0 = output; only the low 8 bits are the register, upper bits model the fill */
    int latch, clock;
    ev_t log[256];
    int n;
} pad4021_t;

static void push(pad4021_t *p, int kind, uint32_t us)
{
    if (p->n < 256) {
        p->log[p->n].kind = kind;
        p->log[p->n].us = us;
        p->log[p->n].latch = p->latch;
        p->log[p->n].clock = p->clock;
    }
    p->n++;
}

static void pad_load(pad4021_t *p) { p->shift = (uint8_t)~p->pressed; }

static void f_latch(void *c, int level)
{
    pad4021_t *p = c;
    level = level ? 1 : 0;
    if (level != p->latch) {
        p->latch = level;
        push(p, level ? EV_LATCH_HI : EV_LATCH_LO, 0);
    }
    if (p->latch) pad_load(p);
}

static void f_clock(void *c, int level)
{
    pad4021_t *p = c;
    level = level ? 1 : 0;
    if (level != p->clock) {
        p->clock = level;
        push(p, level ? EV_CLOCK_HI : EV_CLOCK_LO, 0);
        if (level && !p->latch)
            p->shift = (uint16_t)(((p->shift >> 1) & 0x7F) | (p->serial_in ? 0x80 : 0x00));
    }
}

static int f_read(void *c)
{
    pad4021_t *p = c;
    if (p->latch) pad_load(p);
    push(p, EV_READ, 0);
    return p->shift & 1;
}

static void f_delay(void *c, uint32_t us)
{
    pad4021_t *p = c;
    push(p, EV_DELAY, us);
}

static uint16_t run_shift(pad4021_t *p, uint8_t pressed, int serial_in)
{
    memset(p, 0, sizeof *p);
    p->pressed = pressed;
    p->serial_in = serial_in;
    p->shift = 0xA5; /* garbage left from a previous read */
    nes_io_t io = {f_latch, f_clock, f_read, f_delay, p};
    return nes_shift_in(&io);
}

static void crit_09_10_shift_values(void)
{
    current = "09/10 shift-in values";
    pad4021_t p;
    EXPECT(run_shift(&p, NES_BTN_A, 0) == 0x00FE);
    EXPECT(run_shift(&p, NES_BTN_RIGHT, 0) == 0x007F);
    EXPECT(run_shift(&p, 0, 0) == 0x00FF);
    EXPECT(run_shift(&p, 0, 1) == 0xFFFF);
    /* every combination, both serial-in levels */
    int bad = 0;
    for (unsigned m = 0; m < 256; m++) {
        for (int si = 0; si <= 1; si++) {
            uint16_t want = (uint16_t)((si ? 0xFF00u : 0x0000u) | (uint8_t)~m);
            if (run_shift(&p, (uint8_t)m, si) != want) {
                if (!bad) printf("  first mismatch: pressed=0x%02X si=%d\n", m, si);
                bad++;
            }
        }
    }
    EXPECT(bad == 0);
}

static void crit_11_12_shift_edges_and_timing(void)
{
    current = "11/12 shift-in edges and timing";
    pad4021_t p;
    run_shift(&p, NES_BTN_START, 0);
    EXPECT(p.n <= 256);
    int latch_hi = 0, latch_lo = 0, clock_rise = 0, clock_edge_latched = 0, reads = 0, reads_latched = 0;
    uint32_t latched_delay = 0, since_edge = 0;
    int short_phase = 0, first_clock_before_latch_low = 0, seen_latch_lo = 0;
    for (int i = 0; i < p.n && i < 256; i++) {
        const ev_t *e = &p.log[i];
        switch (e->kind) {
        case EV_LATCH_HI: latch_hi++; since_edge = 0; break;
        case EV_LATCH_LO: latch_lo++; seen_latch_lo = 1; since_edge = 0; break;
        case EV_CLOCK_HI:
        case EV_CLOCK_LO:
            if (e->kind == EV_CLOCK_HI) clock_rise++;
            if (e->latch) clock_edge_latched++;
            if (!seen_latch_lo) first_clock_before_latch_low = 1;
            if (since_edge < 6) short_phase++; /* the phase before this edge lasted < 6 us */
            since_edge = 0;
            break;
        case EV_DELAY:
            since_edge += e->us;
            if (e->latch) latched_delay += e->us;
            break;
        case EV_READ:
            reads++;
            if (e->latch) reads_latched++;
            break;
        }
    }
    /* Criterion 11 */
    EXPECT(latch_hi == 1 && latch_lo == 1);
    EXPECT(clock_rise == 15);
    EXPECT(clock_edge_latched == 0);
    EXPECT(!first_clock_before_latch_low);
    EXPECT(p.latch == 0 && p.clock == 0);
    /* Criterion 12 */
    EXPECT(latched_delay >= 12);
    EXPECT(short_phase == 0);
    /* Fixed decision: 16 reads, all after LATCH falls */
    EXPECT(reads == 16);
    EXPECT(reads_latched == 0);
    /* The last CLOCK low phase also lasts >= 6 us before the 16th read? Spec only requires the high/low phase
     * before each edge; the trailing low phase ends at the final read, which is checked here too. */
    uint32_t tail = 0;
    for (int i = p.n - 1; i >= 0 && p.log[i].kind != EV_CLOCK_LO; i--)
        if (p.log[i].kind == EV_DELAY) tail += p.log[i].us;
    EXPECT(tail >= 6);
}

/* ---- Decode / presence -------------------------------------------------------------------------------- */
static void crit_13_14_decode_presence(void)
{
    current = "13/14 decode and presence";
    const uint16_t singles[8] = {0xFFFE, 0xFFFD, 0xFFFB, 0xFFF7, 0xFFEF, 0xFFDF, 0xFFBF, 0xFF7F};
    const uint8_t btn[8] = {NES_BTN_A, NES_BTN_B, NES_BTN_SELECT, NES_BTN_START,
                            NES_BTN_UP, NES_BTN_DOWN, NES_BTN_LEFT, NES_BTN_RIGHT};
    EXPECT(NES_BTN_A == 0x01 && NES_BTN_B == 0x02 && NES_BTN_SELECT == 0x04 && NES_BTN_START == 0x08 &&
           NES_BTN_UP == 0x10 && NES_BTN_DOWN == 0x20 && NES_BTN_LEFT == 0x40 && NES_BTN_RIGHT == 0x80);
    for (int i = 0; i < 8; i++) EXPECT(nes_decode(singles[i]) == btn[i]);
    EXPECT(nes_decode(0xFF00) == 0xFF);
    EXPECT(nes_decode(0x00FF) == 0x00);
    for (uint32_t r = 0; r <= 0xFFFF; r++) {
        if (nes_decode((uint16_t)r) != (uint8_t)~r) { EXPECT(!"decode != ~raw"); break; }
        nes_presence_t want = r == 0xFFFF ? NES_PAD_NONE : (r >> 8) == 0 ? NES_PAD_OFFICIAL : NES_PAD_OTHER;
        if (nes_presence((uint16_t)r) != want) { printf("  raw=0x%04X\n", (unsigned)r); EXPECT(!"presence"); break; }
    }
    EXPECT(nes_presence(0xFFFF) == NES_PAD_NONE);
    EXPECT(nes_presence(0x00FF) == NES_PAD_OFFICIAL);
    EXPECT(nes_presence(0x0000) == NES_PAD_OFFICIAL);
    EXPECT(nes_presence(0xFF00) == NES_PAD_OTHER);
    EXPECT(nes_presence(0x01FF) == NES_PAD_OTHER);
}

static int rep_eq(const uint8_t *r, uint8_t x, uint8_t y, uint8_t b) { return r[0] == x && r[1] == y && r[2] == b; }

static void crit_15_no_pad(void)
{
    current = "15 no pad, no ghost presses";
    nes_pad_t p;
    uint8_t r[3];
    nes_pad_init(&p);
    /* first a pad holding everything, then it is pulled: the release must still go out and stay at 0 */
    nes_pad_step(&p, 0x0000, 0, r);
    EXPECT(rep_eq(r, 0, 0, 0x0F));
    int bad = 0;
    for (uint32_t t = 10; t < 110; t++) {
        nes_pad_step(&p, 0xFFFF, t, r);
        if (!rep_eq(r, 0, 0, 0)) bad++;
    }
    EXPECT(bad == 0);
    EXPECT(nes_pad_presence(&p) == NES_PAD_NONE);
    /* fresh pipeline, 100 ms of 0xFFFF from t=0 */
    nes_pad_init(&p);
    bad = 0;
    for (uint32_t t = 0; t < 100; t++) {
        nes_pad_step(&p, 0xFFFF, t, r);
        if (!rep_eq(r, 0, 0, 0)) bad++;
    }
    EXPECT(bad == 0);
    EXPECT(nes_pad_presence(&p) == NES_PAD_NONE);
}

/* ---- Debounce reference model, written from the SPEC text ---------------------------------------------- */
typedef struct {
    uint8_t out;
    int has[8];
    uint32_t c[8];
} ref_db_t;

static uint8_t ref_update(ref_db_t *r, uint8_t s, uint32_t now)
{
    for (int i = 0; i < 8; i++) {
        uint8_t b = (uint8_t)(1u << i);
        if (((s ^ r->out) & b) == 0) continue;
        if (r->has[i] && (uint32_t)(now - r->c[i]) < 5u) continue;
        r->out ^= b;
        r->has[i] = 1;
        r->c[i] = now;
    }
    return r->out;
}

static void crit_16_to_19_debounce(void)
{
    current = "16 worked example";
    nes_debounce_t d;
    nes_debounce_init(&d);
    EXPECT(NES_DEBOUNCE_MS == 5);
    const struct { uint32_t t; uint8_t in, out; } ex[] = {
        {100, 1, 1}, {101, 0, 1}, {102, 1, 1}, {104, 0, 1}, {105, 0, 0}, {106, 1, 0}, {110, 1, 1}};
    for (unsigned i = 0; i < sizeof ex / sizeof ex[0]; i++) EXPECT(nes_debounce_update(&d, ex[i].in, ex[i].t) == ex[i].out);

    current = "17 independent buttons";
    nes_debounce_init(&d);
    EXPECT(nes_debounce_update(&d, NES_BTN_A, 100) == 0x01);
    EXPECT(nes_debounce_update(&d, NES_BTN_A | NES_BTN_B, 101) == 0x03);
    /* A is locked: releasing A at 102 while B stays is ignored for A only */
    EXPECT(nes_debounce_update(&d, NES_BTN_B, 102) == 0x03);
    EXPECT(nes_debounce_update(&d, NES_BTN_B, 105) == 0x02);

    current = "18 zero added latency";
    for (int b = 0; b < 8; b++) {
        uint8_t bit = (uint8_t)(1u << b);
        nes_debounce_init(&d);
        EXPECT(nes_debounce_update(&d, 0, 0) == 0);
        EXPECT(nes_debounce_update(&d, 0, 50) == 0);
        EXPECT(nes_debounce_update(&d, bit, 51) == bit);   /* press: same call */
        EXPECT(nes_debounce_update(&d, bit, 56) == bit);
        EXPECT(nes_debounce_update(&d, 0, 57) == 0);       /* release 6 ms later: same call */
        EXPECT(nes_debounce_update(&d, 0, 62) == 0);
        EXPECT(nes_debounce_update(&d, bit, 62) == bit);   /* exactly 5 ms after the release */
    }

    current = "19 wrap";
    nes_debounce_init(&d);
    EXPECT(nes_debounce_update(&d, NES_BTN_A, 0xFFFFFFFEu) == 0x01);
    EXPECT(nes_debounce_update(&d, 0, 0x00000002u) == 0x01);
    EXPECT(nes_debounce_update(&d, 0, 0x00000003u) == 0x00);
    /* also a release accepted just before wrap */
    nes_debounce_init(&d);
    EXPECT(nes_debounce_update(&d, 0xFF, 0xFFFFFFF0u) == 0xFF);
    EXPECT(nes_debounce_update(&d, 0x00, 0xFFFFFFFCu) == 0x00);
    EXPECT(nes_debounce_update(&d, 0xFF, 0x00000000u) == 0x00); /* 4 ms */
    EXPECT(nes_debounce_update(&d, 0xFF, 0x00000001u) == 0xFF); /* 5 ms */
}

static void turbo(uint32_t half)
{
    nes_debounce_t d;
    nes_debounce_init(&d);
    int bad = 0;
    for (uint32_t t = 0; t < 1000; t++) {
        uint8_t in = (uint8_t)(((t / half) & 1) ? NES_BTN_A | NES_BTN_B : 0);
        if (nes_debounce_update(&d, in, t) != in) bad++;
    }
    EXPECT(bad == 0);
    /* also starting pressed (phase shifted) */
    nes_debounce_init(&d);
    bad = 0;
    for (uint32_t t = 0; t < 1000; t++) {
        uint8_t in = (uint8_t)(((t / half) & 1) ? 0 : NES_BTN_A);
        if (nes_debounce_update(&d, in, t) != in) bad++;
    }
    EXPECT(bad == 0);
}

static void crit_20_turbo(void)
{
    current = "20 turbo";
    turbo(16);
    turbo(33);
}

static uint32_t lcg(uint32_t *s)
{
    *s = *s * 22695477u + 1u;
    return *s >> 16;
}

/* Criterion 21 plus a differential check against the reference model, several seeds, random time gaps
 * (0 = same millisecond, 1, a few, large) and starts just before the 32-bit wrap. */
static void crit_21_debounce_random(void)
{
    current = "21 randomised debounce";
    const uint32_t seeds[] = {1u, 0xC0FFEEu, 0xDEADBEEFu, 12345u};
    for (unsigned si = 0; si < sizeof seeds / sizeof seeds[0]; si++) {
        uint32_t s = seeds[si];
        nes_debounce_t d;
        ref_db_t r;
        nes_debounce_init(&d);
        memset(&r, 0, sizeof r);
        uint32_t t = 0xFFFFFFFFu - 20000u;
        uint8_t in = 0, prev_out = 0;
        uint32_t last_ch[8] = {0};
        int ever[8] = {0}, run = 0;
        uint8_t prev_in = 0;
        struct { uint32_t t; uint8_t in, out; } h[6] = {{0, 0, 0}};
        for (int k = 0; k < 60000; k++) {
            uint32_t g = lcg(&s) % 100;
            uint32_t gap = g < 5 ? 0 : g < 85 ? 1 : g < 98 ? 2 + lcg(&s) % 6 : 50 + lcg(&s) % 1000;
            if (k == 0) gap = 0;
            t += gap;
            uint32_t roll = lcg(&s) % 100;
            if (roll < 10) in = (uint8_t)lcg(&s);
            else if (roll < 35) in ^= (uint8_t)(1u << (lcg(&s) % 8));
            /* a run of 5 must cover 5 distinct milliseconds; a same-ms sample cannot start one */
            run = gap == 0 ? 0 : (k > 0 && in == prev_in && gap == 1) ? run + 1 : 1;
            uint8_t out = nes_debounce_update(&d, in, t);
            uint8_t want = ref_update(&r, in, t);
            memmove(h, h + 1, sizeof h - sizeof h[0]);
            h[5].t = t; h[5].in = in; h[5].out = out;
            int bad = out != want ? 8 : 0;
            for (int i = 0; i < 8; i++) {
                uint8_t b = (uint8_t)(1u << i);
                if ((out ^ prev_out) & b) {
                    if (!((in ^ prev_out) & b)) bad |= 1;
                    if (ever[i] && (uint32_t)(t - last_ch[i]) < 5) bad |= 2;
                    ever[i] = 1;
                    last_ch[i] = t;
                }
            }
            if (run >= 5 && out != in) bad |= 4;
            if (bad) {
                printf("  seed 0x%08X step %d bad=%d (8 = differs from reference 0x%02X)\n", (unsigned)seeds[si], k,
                       bad, want);
                for (int j = 0; j < 6; j++) printf("    t=0x%08X in=0x%02X out=0x%02X\n", (unsigned)h[j].t, h[j].in, h[j].out);
                failures++;
                return;
            }
            prev_out = out;
            prev_in = in;
        }
    }
}

/* ---- Report ------------------------------------------------------------------------------------------- */
static void ref_report(uint8_t b, uint8_t o[3])
{
    int l = !!(b & 0x40), rt = !!(b & 0x80), u = !!(b & 0x10), dn = !!(b & 0x20);
    o[0] = (uint8_t)(l && !rt ? 0x81 : rt && !l ? 0x7F : 0);
    o[1] = (uint8_t)(u && !dn ? 0x81 : dn && !u ? 0x7F : 0);
    o[2] = (uint8_t)(((b >> 1) & 1) | ((b & 1) << 1) | (b & 0x04) | (b & 0x08));
}

static void crit_22_report(void)
{
    current = "22 report packing";
    EXPECT(NES_HID_REPORT_LEN == 3);
    const struct { uint8_t b, x, y, k; } c[] = {
        {0, 0, 0, 0},           {0x40, 0x81, 0, 0}, {0x80, 0x7F, 0, 0}, {0xC0, 0, 0, 0},
        {0x10, 0, 0x81, 0},     {0x20, 0, 0x7F, 0}, {0x30, 0, 0, 0},    {0x02, 0, 0, 0x01},
        {0x01, 0, 0, 0x02},     {0x04, 0, 0, 0x04}, {0x08, 0, 0, 0x08}, {0xFF, 0, 0, 0x0F}};
    for (unsigned i = 0; i < sizeof c / sizeof c[0]; i++) {
        uint8_t o[3] = {0xEE, 0xEE, 0xEE};
        nes_to_report(c[i].b, o);
        EXPECT(rep_eq(o, c[i].x, c[i].y, c[i].k));
    }
    for (unsigned b = 0; b < 256; b++) {
        uint8_t o[3], w[3];
        nes_to_report((uint8_t)b, o);
        ref_report((uint8_t)b, w);
        if (memcmp(o, w, 3) != 0) { printf("  buttons=0x%02X\n", b); EXPECT(!"report != reference"); break; }
    }
}

static void crit_23_descriptor(void)
{
    current = "23 report descriptor";
    /* The SPEC's item list, byte for byte */
    static const uint8_t want[] = {
        0x05, 0x01, 0x09, 0x05, 0xA1, 0x01,                         /* GD / Gamepad / Collection(App) */
        0x09, 0x30, 0x09, 0x31, 0x15, 0x81, 0x25, 0x7F, 0x75, 0x08, 0x95, 0x02, 0x81, 0x02,
        0x05, 0x09, 0x19, 0x01, 0x29, 0x04, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x04, 0x81, 0x02,
        0x75, 0x04, 0x95, 0x01, 0x81, 0x03,                         /* Input (Const) padding */
        0xC0};
    const uint8_t *d = nes_hid_report_descriptor;
    unsigned n = nes_hid_report_descriptor_len;
    EXPECT(n == sizeof want);
    EXPECT(n == sizeof want && memcmp(d, want, n) == 0);
    /* Generic walk */
    unsigned i = 0, size = 0, count = 0, bits = 0;
    int depth = 0, neg = 0, lmin = -1, lmax = -1;
    while (i < n) {
        uint8_t pfx = d[i];
        unsigned len = pfx & 3u;
        if (len == 3) len = 4;
        EXPECT(i + 1 + len <= n);
        if (i + 1 + len > n) break;
        uint32_t v = 0;
        for (unsigned k = 0; k < len; k++) v |= (uint32_t)d[i + 1 + k] << (8 * k);
        switch (pfx & 0xFC) {
        case 0x74: size = v; break;
        case 0x94: count = v; break;
        case 0x80: bits += size * count; break;
        case 0xA0: depth++; break;
        case 0xC0: depth--; if (depth < 0) neg = 1; break;
        case 0x14: if (lmin < 0) lmin = (int)v; break;
        case 0x24: if (lmax < 0) lmax = (int)v; break;
        }
        i += 1 + len;
    }
    EXPECT(bits == 8 * NES_HID_REPORT_LEN);
    EXPECT(depth == 0 && !neg);
    EXPECT(lmin == 0x81 && lmax == 0x7F);
}

/* ---- Send decision ------------------------------------------------------------------------------------ */
static void crit_24_25_send(void)
{
    current = "24 first step always sends";
    nes_pad_t p;
    uint8_t r[3];
    nes_pad_init(&p);
    EXPECT(nes_pad_step(&p, 0x00FF, 1000, r));
    EXPECT(rep_eq(r, 0, 0, 0));
    EXPECT(nes_pad_step(&p, 0x00FF, 1001, r)); /* nothing marked sent yet: still true */
    nes_pad_sent(&p, r);
    EXPECT(!nes_pad_step(&p, 0x00FF, 1002, r));
    /* re-init (USB mount) forgets what was sent */
    nes_pad_init(&p);
    EXPECT(nes_pad_step(&p, 0x00FF, 1003, r));
    /* the first step after init with no pad also sends */
    nes_pad_init(&p);
    EXPECT(nes_pad_step(&p, 0xFFFF, 0, r));
    EXPECT(nes_pad_presence(&p) == NES_PAD_NONE);

    current = "25 lost report retry";
    nes_pad_init(&p);
    nes_pad_step(&p, 0x00FF, 0, r);
    nes_pad_sent(&p, r);
    EXPECT(nes_pad_step(&p, 0x00FE, 20, r));
    EXPECT(rep_eq(r, 0, 0, 0x02));
    EXPECT(nes_pad_step(&p, 0x00FE, 21, r));
    EXPECT(rep_eq(r, 0, 0, 0x02));
    nes_pad_sent(&p, r);
    EXPECT(!nes_pad_step(&p, 0x00FE, 22, r));
    EXPECT(nes_pad_step(&p, 0x00FF, 25, r));
    EXPECT(rep_eq(r, 0, 0, 0));
    /* the release is dropped too: retried until accepted */
    EXPECT(nes_pad_step(&p, 0x00FF, 26, r));
    EXPECT(rep_eq(r, 0, 0, 0));
    nes_pad_sent(&p, r);
    EXPECT(!nes_pad_step(&p, 0x00FF, 27, r));
    EXPECT(nes_pad_presence(&p) == NES_PAD_OFFICIAL);
    nes_pad_step(&p, 0x01FE, 40, r);
    EXPECT(nes_pad_presence(&p) == NES_PAD_OTHER);
    EXPECT(rep_eq(r, 0, 0, 0x02));

    /* Model check: random raws (official, clone, no pad), random acceptance by the "USB stack". */
    current = "24/25 pipeline vs reference model";
    uint32_t s = 0x5EED;
    ref_db_t ref;
    memset(&ref, 0, sizeof ref);
    nes_pad_init(&p);
    uint8_t last_sent[3] = {0};
    int any = 0, stuck = 0;
    uint16_t raw = 0x00FF;
    uint32_t held = 0;
    for (uint32_t t = 0; t < 50000; t++) {
        uint32_t roll = lcg(&s) % 100;
        uint16_t old = raw;
        if (roll < 3) raw = 0xFFFF;
        else if (roll < 6) raw = (uint16_t)(0xFF00 | (lcg(&s) & 0xFF));
        else if (roll < 15) raw = (uint16_t)(lcg(&s) & 0xFF);
        else if (roll < 30) raw = (uint16_t)((raw & 0xFF00) | ((raw ^ (1u << (lcg(&s) % 8))) & 0xFF));
        held = raw == old ? held + 1 : 0;
        uint16_t sample_raw = raw;
        uint8_t sample = sample_raw == 0xFFFF ? 0 : (uint8_t)~sample_raw;
        uint8_t want[3];
        ref_report(ref_update(&ref, sample, t), want);
        bool want_send = !any || memcmp(want, last_sent, 3) != 0;
        bool got = nes_pad_step(&p, raw, t, r);
        if (memcmp(r, want, 3) != 0 || got != want_send) {
            printf("  t=%u raw=0x%04X got=%d want=%d report %02X %02X %02X want %02X %02X %02X\n", (unsigned)t, raw,
                   got, want_send, r[0], r[1], r[2], want[0], want[1], want[2]);
            failures++;
            return;
        }
        if (got && lcg(&s) % 100 < 70) { /* stack accepts 70 % */
            nes_pad_sent(&p, r);
            memcpy(last_sent, r, 3);
            any = 1;
        }
        /* no stuck button: once raw has been steady for 20 ms, the host should have the matching report soon */
        if (held == 200 && any) {
            uint8_t exp[3];
            ref_report(sample, exp);
            if (memcmp(last_sent, exp, 3) != 0) stuck++;
        }
    }
    EXPECT(stuck == 0);
}

static void crit_26_rate(void)
{
    current = "26 rate window";
    const uint32_t starts[] = {0, 0xFFFFFC20u /* 0xFFFFFFFF -> 0 inside the window */};
    for (int k = 0; k < 2; k++) {
        uint32_t t0 = starts[k], rd = 7, rp = 7;
        nes_rate_t r;
        nes_rate_init(&r, t0);
        for (int i = 0; i < 1000; i++) nes_rate_add_read(&r);
        for (int i = 0; i < 37; i++) nes_rate_add_report(&r);
        EXPECT(!nes_rate_tick(&r, t0 + 999u, &rd, &rp));
        EXPECT(!nes_rate_tick(&r, t0 + 500u, &rd, &rp));
        EXPECT(nes_rate_tick(&r, t0 + 1000u, &rd, &rp));
        EXPECT(rd == 1000 && rp == 37);
        EXPECT(!nes_rate_tick(&r, t0 + 1001u, &rd, &rp)); /* new window just opened */
        EXPECT(!nes_rate_tick(&r, t0 + 1999u, &rd, &rp));
        EXPECT(nes_rate_tick(&r, t0 + 2000u, &rd, &rp));
        EXPECT(rd == 0 && rp == 0); /* the next window started at zero counts */
    }
}

static void crit_27_led(void)
{
    current = "27 status colour";
    uint32_t ts[] = {0, 75, 200, 999, 12345};
    for (int i = 0; i < 5; i++) {
        app_rgb_t c = app_status_colour(NES_PAD_NONE, ts[i]);
        EXPECT(c.r == 40 && c.g == 0 && c.b == 0);
    }
    app_rgb_t c = app_status_colour(NES_PAD_OFFICIAL, 75);
    EXPECT(c.r == 0 && c.g == 40 && c.b == 12);
    c = app_status_colour(NES_PAD_OFFICIAL, 200);
    EXPECT(c.r == 0 && c.g == 0 && c.b == 0);
    for (uint32_t t = 0; t < 2000; t += 7) {
        app_rgb_t a = app_status_colour(NES_PAD_OTHER, t);
        app_rgb_t w = app_scale((app_rgb_t){0, 40, 12}, app_heartbeat_level(t));
        if (a.r != w.r || a.g != w.g || a.b != w.b) { EXPECT(!"other pad != scaled heartbeat"); break; }
    }
}

int main(void)
{
    crit_09_10_shift_values();
    crit_11_12_shift_edges_and_timing();
    crit_13_14_decode_presence();
    crit_15_no_pad();
    crit_16_to_19_debounce();
    crit_20_turbo();
    crit_21_debounce_random();
    crit_22_report();
    crit_23_descriptor();
    crit_24_25_send();
    crit_26_rate();
    crit_27_led();
    printf("acceptance: %d failed checks\n", failures);
    return failures ? 1 : 0;
}
