/* PC tests for core/nes_pad.c and app_status_colour, one named test per SPEC acceptance criterion.
 * Each test prints PASS or FAIL with its name; the exit code is the number of failed tests. */
#include <stdio.h>
#include <string.h>

#include "app_core.h"
#include "nes_pad.h"

static int test_failures; /* CHECK failures inside the current test */

#define CHECK(cond) \
    do { \
        if (!(cond)) { \
            printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            test_failures++; \
        } \
    } while (0)

static int report_is(const uint8_t r[NES_HID_REPORT_LEN], uint8_t x, uint8_t y, uint8_t b)
{
    return r[0] == x && r[1] == y && r[2] == b;
}

/* ---- Fake CD4021 -------------------------------------------------------------------------------------- */
typedef struct {
    uint8_t pressed;   /* NES_BTN_* held; the parallel inputs are active-low */
    int serial_in;     /* level shifted in behind the 8 parallel bits */
    uint8_t reg;       /* bit 0 is the output (Q8) */
    int latch, clock;
    /* bookkeeping for the timing checks */
    int latch_pulses, clock_rises, clock_edges_while_latched, edges;
    uint32_t delay_while_latched, delay_since_edge;
    int short_clock_phase; /* a CLOCK edge not preceded by >= 6 us of delay */
} fake4021_t;

static void fake_load(fake4021_t *f)
{
    f->reg = (uint8_t)~f->pressed;
}

static void fake_set_latch(void *ctx, int level)
{
    fake4021_t *f = ctx;
    level = level != 0;
    if (level != f->latch) {
        f->edges++;
        f->delay_since_edge = 0;
        if (level) f->latch_pulses++;
    }
    f->latch = level;
    if (f->latch) fake_load(f);
}

static void fake_set_clock(void *ctx, int level)
{
    fake4021_t *f = ctx;
    level = level != 0;
    if (level != f->clock) {
        f->edges++;
        if (f->delay_since_edge < NES_HALF_CLOCK_US) f->short_clock_phase++;
        f->delay_since_edge = 0;
        if (f->latch) f->clock_edges_while_latched++;
        if (level) {
            f->clock_rises++;
            if (!f->latch) f->reg = (uint8_t)((f->reg >> 1) | ((f->serial_in ? 1u : 0u) << 7));
        }
    }
    f->clock = level;
}

static int fake_read_data(void *ctx)
{
    fake4021_t *f = ctx;
    if (f->latch) fake_load(f);
    return f->reg & 1;
}

static void fake_delay_us(void *ctx, uint32_t us)
{
    fake4021_t *f = ctx;
    if (f->latch) f->delay_while_latched += us;
    f->delay_since_edge += us;
}

static uint16_t fake_read(fake4021_t *f, uint8_t pressed, int serial_in)
{
    memset(f, 0, sizeof *f);
    f->pressed = pressed;
    f->serial_in = serial_in;
    f->reg = 0x5A; /* stale contents: the latch pulse must reload them */
    const nes_io_t io = {fake_set_latch, fake_set_clock, fake_read_data, fake_delay_us, f};
    return nes_shift_in(&io);
}

/* ---- Tests -------------------------------------------------------------------------------------------- */
static void test_05_poll_interval_is_1ms(void)
{
    volatile unsigned poll_ms = NES_HID_POLL_MS; /* volatile: keeps MSVC from calling the check constant */
    CHECK(poll_ms == 1);
}

static void test_09_shift_in_official(void)
{
    fake4021_t f;
    CHECK(fake_read(&f, NES_BTN_A, 0) == 0x00FE);
    CHECK(fake_read(&f, NES_BTN_RIGHT, 0) == 0x007F);
    CHECK(fake_read(&f, 0, 0) == 0x00FF);
    CHECK(fake_read(&f, NES_BTN_START | NES_BTN_UP, 0) == 0x00E7);
}

static void test_10_shift_in_pullup_or_clone(void)
{
    fake4021_t f;
    CHECK(fake_read(&f, 0, 1) == 0xFFFF);
}

static void test_11_shift_in_edges(void)
{
    fake4021_t f;
    fake_read(&f, NES_BTN_B, 0);
    CHECK(f.latch_pulses == 1);
    CHECK(f.clock_rises == 15);
    CHECK(f.clock_edges_while_latched == 0);
    CHECK(f.latch == 0);
    CHECK(f.clock == 0);
}

static void test_12_shift_in_timing(void)
{
    fake4021_t f;
    fake_read(&f, 0, 0);
    CHECK(f.delay_while_latched >= 12);
    CHECK(f.short_clock_phase == 0);
    CHECK(f.edges == 2 + 30); /* latch up/down + 15 clock pulses */
}

static void test_13_decode(void)
{
    static const uint8_t btn[8] = {NES_BTN_A,  NES_BTN_B,    NES_BTN_SELECT, NES_BTN_START,
                                   NES_BTN_UP, NES_BTN_DOWN, NES_BTN_LEFT,   NES_BTN_RIGHT};
    for (unsigned i = 0; i < 8; i++) CHECK(nes_decode((uint16_t)(0xFFFFu & ~(1u << i))) == btn[i]);
    CHECK(nes_decode(0xFF00) == 0xFF);
    CHECK(nes_decode(0x00FF) == 0x00);
}

static void test_14_presence(void)
{
    CHECK(nes_presence(0xFFFF) == NES_PAD_NONE);
    CHECK(nes_presence(0x00FF) == NES_PAD_OFFICIAL);
    CHECK(nes_presence(0x0000) == NES_PAD_OFFICIAL);
    CHECK(nes_presence(0xFF00) == NES_PAD_OTHER);
    CHECK(nes_presence(0x01FF) == NES_PAD_OTHER);
    CHECK(strcmp(nes_presence_name(NES_PAD_NONE), "none") == 0);
    CHECK(strcmp(nes_presence_name(NES_PAD_OFFICIAL), "official") == 0);
    CHECK(strcmp(nes_presence_name(NES_PAD_OTHER), "other") == 0);
}

static void test_15_no_pad_no_ghost_presses(void)
{
    nes_pad_t p;
    uint8_t r[NES_HID_REPORT_LEN];
    nes_pad_init(&p);
    for (uint32_t t = 0; t < 100; t++) {
        nes_pad_step(&p, 0xFFFF, t, r);
        CHECK(report_is(r, 0, 0, 0));
    }
    CHECK(nes_pad_presence(&p) == NES_PAD_NONE);
}

static void test_16_debounce_worked_example(void)
{
    nes_debounce_t d;
    nes_debounce_init(&d);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 100) == 0x01);
    CHECK(nes_debounce_update(&d, 0, 101) == 0x01);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 102) == 0x01);
    CHECK(nes_debounce_update(&d, 0, 104) == 0x01);
    CHECK(nes_debounce_update(&d, 0, 105) == 0x00);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 106) == 0x00);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 110) == 0x01);
}

static void test_17_buttons_lock_independently(void)
{
    nes_debounce_t d;
    nes_debounce_init(&d);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 100) == 0x01);
    CHECK(nes_debounce_update(&d, NES_BTN_A | NES_BTN_B, 101) == 0x03);
}

static void test_18_zero_added_latency(void)
{
    for (unsigned i = 0; i < 8; i++) {
        const uint8_t bit = (uint8_t)(1u << i);
        nes_debounce_t d;
        nes_debounce_init(&d);
        CHECK(nes_debounce_update(&d, bit, 0) == bit); /* first change after init: at once */
        CHECK(nes_debounce_update(&d, bit, 10) == bit);
        CHECK(nes_debounce_update(&d, 0, 20) == 0); /* release after settling: same call */
        CHECK(nes_debounce_update(&d, 0, 30) == 0);
        CHECK(nes_debounce_update(&d, bit, 35) == bit); /* exactly 5 ms after the last change */
    }
}

static void test_19_debounce_clock_wrap(void)
{
    nes_debounce_t d;
    nes_debounce_init(&d);
    CHECK(nes_debounce_update(&d, NES_BTN_A, 0xFFFFFFFEu) == NES_BTN_A);
    CHECK(nes_debounce_update(&d, 0, 0x00000002u) == NES_BTN_A);
    CHECK(nes_debounce_update(&d, 0, 0x00000003u) == 0);
}

static void turbo_case(uint32_t half_period_ms)
{
    nes_debounce_t d;
    nes_debounce_init(&d);
    int ok = 1;
    for (uint32_t t = 0; t < 1000; t++) {
        const uint8_t in = ((t / half_period_ms) & 1u) ? NES_BTN_A : 0;
        if (nes_debounce_update(&d, in, t) != in) ok = 0;
    }
    CHECK(ok);
}

static void test_20_turbo_passes(void)
{
    turbo_case(16);
    turbo_case(33);
}

static uint32_t lcg_next(uint32_t *s)
{
    *s = *s * 1664525u + 1013904223u;
    return *s >> 8;
}

static void test_21_debounce_randomised(void)
{
    const uint32_t seed = 0x4E455331u; /* "NES1" */
    const uint32_t steps = 20000, t0 = 0xFFFFD000u; /* crosses the 32-bit wrap */
    struct { uint32_t t; uint8_t in, out; } hist[6];
    uint32_t s = seed, last_change[8], same_run = 0;
    int changed_once[8] = {0};
    uint8_t prev_in = 0, prev_out = 0, in = 0;
    nes_debounce_t d;
    nes_debounce_init(&d);
    memset(hist, 0, sizeof hist);
    memset(last_change, 0, sizeof last_change);

    for (uint32_t k = 0; k < steps; k++) {
        const uint32_t t = t0 + k;
        const uint32_t roll = lcg_next(&s) % 100u;
        if (roll < 20) in = (uint8_t)lcg_next(&s);                  /* new random mask */
        else if (roll < 40) in ^= (uint8_t)(1u << (lcg_next(&s) % 8)); /* one button bounces */
        /* else hold the previous value */
        same_run = (k > 0 && in == prev_in) ? same_run + 1 : 1;
        const uint8_t out = nes_debounce_update(&d, in, t);

        memmove(hist, hist + 1, sizeof hist - sizeof hist[0]);
        hist[5].t = t;
        hist[5].in = in;
        hist[5].out = out;

        int bad = 0;
        for (unsigned i = 0; i < 8; i++) {
            const uint8_t bit = (uint8_t)(1u << i);
            if ((out ^ prev_out) & bit) {
                if (!((in ^ prev_out) & bit)) bad |= 1; /* (a) */
                if (changed_once[i] && (uint32_t)(t - last_change[i]) < NES_DEBOUNCE_MS) bad |= 2; /* (b) */
                changed_once[i] = 1;
                last_change[i] = t;
            }
        }
        if (same_run >= 5 && out != in) bad |= 4; /* (c) */

        if (bad) {
            printf("  randomised debounce failed (mask %d), seed 0x%08X, step %u\n", bad, (unsigned)seed,
                   (unsigned)k);
            for (unsigned j = 0; j < 6; j++)
                printf("    t=0x%08X in=0x%02X out=0x%02X\n", (unsigned)hist[j].t, hist[j].in, hist[j].out);
            test_failures++;
            return;
        }
        prev_in = in;
        prev_out = out;
    }
}

static void test_22_report_packing(void)
{
    uint8_t r[NES_HID_REPORT_LEN];
    nes_to_report(0, r);
    CHECK(report_is(r, 0, 0, 0));
    nes_to_report(NES_BTN_LEFT, r);
    CHECK(report_is(r, 0x81, 0, 0));
    nes_to_report(NES_BTN_RIGHT, r);
    CHECK(report_is(r, 0x7F, 0, 0));
    nes_to_report(NES_BTN_LEFT | NES_BTN_RIGHT, r);
    CHECK(report_is(r, 0, 0, 0));
    nes_to_report(NES_BTN_UP, r);
    CHECK(report_is(r, 0, 0x81, 0));
    nes_to_report(NES_BTN_DOWN, r);
    CHECK(report_is(r, 0, 0x7F, 0));
    nes_to_report(NES_BTN_UP | NES_BTN_DOWN, r);
    CHECK(report_is(r, 0, 0, 0));
    nes_to_report(NES_BTN_B, r);
    CHECK(report_is(r, 0, 0, 0x01));
    nes_to_report(NES_BTN_A, r);
    CHECK(report_is(r, 0, 0, 0x02));
    nes_to_report(NES_BTN_SELECT, r);
    CHECK(report_is(r, 0, 0, 0x04));
    nes_to_report(NES_BTN_START, r);
    CHECK(report_is(r, 0, 0, 0x08));
    nes_to_report(0xFF, r);
    CHECK(report_is(r, 0, 0, 0x0F));
}

static void test_23_report_descriptor(void)
{
    const uint8_t *d = nes_hid_report_descriptor;
    const uint16_t n = nes_hid_report_descriptor_len;
    unsigned size = 0, count = 0, input_bits = 0, i = 0;
    int depth = 0, min_depth = 0, logical_min = -1, logical_max = -1, walked_ok = 1;

    while (i < n) {
        const uint8_t prefix = d[i];
        unsigned len = prefix & 0x03u;
        if (len == 3) len = 4;
        if (prefix == 0xFE || i + 1 + len > n) { /* long items are not used; a truncated item is an error */
            walked_ok = 0;
            break;
        }
        const uint32_t data = len >= 1 ? d[i + 1] : 0;
        switch (prefix & 0xFCu) {
        case 0x74: size = data; break;                       /* Report Size */
        case 0x94: count = data; break;                      /* Report Count */
        case 0x80: input_bits += size * count; break;        /* Input */
        case 0xA0: depth++; break;                           /* Collection */
        case 0xC0: depth--; if (depth < min_depth) min_depth = depth; break; /* End Collection */
        case 0x14: if (logical_min < 0) logical_min = (int)data; break;    /* Logical Minimum */
        case 0x24: if (logical_max < 0) logical_max = (int)data; break;    /* Logical Maximum */
        default: break;
        }
        i += 1 + len;
    }
    CHECK(walked_ok);
    CHECK(n == NES_HID_REPORT_DESC_LEN);
    CHECK(d[NES_HID_REPORT_DESC_LEN - 1] == 0xC0); /* the initializer fills the declared length exactly */
    CHECK(input_bits == 8 * NES_HID_REPORT_LEN);
    CHECK(depth == 0 && min_depth == 0);
    CHECK(logical_min == 0x81);
    CHECK(logical_max == 0x7F);
    CHECK(d[0] == 0x05 && d[1] == 0x01 && d[2] == 0x09 && d[3] == 0x05); /* Generic Desktop / Gamepad */
}

static void test_24_first_step_always_sends(void)
{
    nes_pad_t p;
    uint8_t r[NES_HID_REPORT_LEN];
    nes_pad_init(&p);
    CHECK(nes_pad_step(&p, 0x00FF, 0, r));
    CHECK(report_is(r, 0, 0, 0));
    nes_pad_sent(&p, r);
    CHECK(!nes_pad_step(&p, 0x00FF, 1, r));
    CHECK(nes_pad_presence(&p) == NES_PAD_OFFICIAL);
}

static void test_25_lost_report_is_retried(void)
{
    nes_pad_t p;
    uint8_t r[NES_HID_REPORT_LEN];
    nes_pad_init(&p);
    nes_pad_step(&p, 0x00FF, 0, r);
    nes_pad_sent(&p, r);
    CHECK(nes_pad_step(&p, 0x00FE, 10, r)); /* press A, the stack drops it */
    CHECK(report_is(r, 0, 0, 0x02));
    CHECK(nes_pad_step(&p, 0x00FE, 11, r)); /* retried */
    CHECK(report_is(r, 0, 0, 0x02));
    nes_pad_sent(&p, r);
    CHECK(!nes_pad_step(&p, 0x00FE, 12, r));
    CHECK(nes_pad_step(&p, 0x00FF, 15, r)); /* release, 5 ms after the press */
    CHECK(report_is(r, 0, 0, 0));
}

static void rate_case(uint32_t t0)
{
    nes_rate_t r;
    uint32_t reads = 12345, reports = 12345;
    nes_rate_init(&r, t0);
    for (int i = 0; i < 1000; i++) nes_rate_add_read(&r);
    for (int i = 0; i < 37; i++) nes_rate_add_report(&r);
    CHECK(!nes_rate_tick(&r, t0 + 999u, &reads, &reports));
    CHECK(reads == 12345 && reports == 12345);
    CHECK(nes_rate_tick(&r, t0 + 1000u, &reads, &reports));
    CHECK(reads == 1000 && reports == 37);
    CHECK(r.reads == 0 && r.reports == 0);
    nes_rate_add_read(&r);
    CHECK(!nes_rate_tick(&r, t0 + 1999u, &reads, &reports));
    CHECK(nes_rate_tick(&r, t0 + 2000u, &reads, &reports));
    CHECK(reads == 1 && reports == 0);
}

static void test_26_rate_window(void)
{
    rate_case(0);
    rate_case(0xFFFFFE00u); /* window spans 0xFFFFFFFF -> 0 */
}

static void test_27_status_colour(void)
{
    const uint32_t ts[3] = {0, 75, 200};
    for (int i = 0; i < 3; i++) {
        app_rgb_t c = app_status_colour(NES_PAD_NONE, ts[i]);
        CHECK(c.r == 40 && c.g == 0 && c.b == 0);
    }
    app_rgb_t c = app_status_colour(NES_PAD_OFFICIAL, 75);
    CHECK(c.r == 0 && c.g == 40 && c.b == 12);
    c = app_status_colour(NES_PAD_OFFICIAL, 200);
    CHECK(c.r == 0 && c.g == 0 && c.b == 0);
    c = app_status_colour(NES_PAD_OTHER, 75);
    CHECK(c.r == 0 && c.g == 40 && c.b == 12);
}

typedef struct {
    const char *name;
    void (*fn)(void);
} test_t;

#define T(f) {#f, f}

int main(void)
{
    static const test_t tests[] = {
        T(test_05_poll_interval_is_1ms),   T(test_09_shift_in_official),
        T(test_10_shift_in_pullup_or_clone), T(test_11_shift_in_edges),
        T(test_12_shift_in_timing),        T(test_13_decode),
        T(test_14_presence),               T(test_15_no_pad_no_ghost_presses),
        T(test_16_debounce_worked_example), T(test_17_buttons_lock_independently),
        T(test_18_zero_added_latency),     T(test_19_debounce_clock_wrap),
        T(test_20_turbo_passes),           T(test_21_debounce_randomised),
        T(test_22_report_packing),         T(test_23_report_descriptor),
        T(test_24_first_step_always_sends), T(test_25_lost_report_is_retried),
        T(test_26_rate_window),            T(test_27_status_colour),
    };
    int failed = 0;
    for (size_t i = 0; i < sizeof tests / sizeof tests[0]; i++) {
        test_failures = 0;
        tests[i].fn();
        printf("%s %s\n", test_failures ? "FAIL" : "PASS", tests[i].name);
        if (test_failures) failed++;
    }
    printf("%d of %d tests failed\n", failed, (int)(sizeof tests / sizeof tests[0]));
    return failed;
}
