/* Sentinel's acceptance tests for release 3 (SPEC.md criteria 11-21), independent of test_core.c.
 *
 * Model-based: random sequences of user/device actions (status lines, BOOT presses, time passing, long
 * silences, the 32-bit clock wrapping) run against the real core, and after every step the mode and the
 * LED colour are compared with a reference model written only from the SPEC tables and ack rules. The
 * debounce gets the same treatment with random bouncy button traces, checked against invariants rather
 * than a copy of the algorithm. On a mismatch the failing step and the last actions are printed.
 * Exit code is the failure count. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "app_core.h"
#include "status.h"

static int failures;
#define CHECK(cond) \
    do { \
        if (!(cond)) { \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            failures++; \
        } \
    } while (0)

/* xorshift32: deterministic, seedable */
static uint32_t rng = 0x5E17u;
static uint32_t rnd(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}
static uint32_t below(uint32_t n) { return rnd() % n; }

/* ---- reference model, from the SPEC text only ---- */

typedef enum { R_STALE, R_DAEMON_DOWN, R_QUIET, R_BLOCKED, R_FAILED, R_PAUSED, R_RUNNING, R_IDLE } ref_mode_t;

typedef struct {
    bool have;
    uint32_t last;
    app_status_t s;
    bool acked;
    unsigned mark;
} ref_t;

static unsigned c_of(uint8_t count) { return count == 0xFF ? 0u : count; }

static ref_mode_t ref_mode(const ref_t *r, uint32_t t)
{
    if (!r->have || (uint32_t)(t - r->last) >= 30000u) return R_STALE;
    if (!r->s.daemon) return R_DAEMON_DOWN;
    if (r->s.blocked) return r->acked ? R_QUIET : R_BLOCKED;
    if (r->s.failed) return R_FAILED;
    if (r->s.paused) return R_PAUSED;
    if (r->s.running) return R_RUNNING;
    return R_IDLE;
}

/* The "Counted blinks" table, written as flashes: slot k (600 ms each) is lit for 300 ms, except the 9th
 * slot of a capped count, which is lit for 900 ms. */
static bool ref_counted_on(uint8_t count, uint32_t t)
{
    unsigned c = c_of(count);
    if (c == 0) return t % 4000u < 2000u;
    unsigned flashes = c >= 9 ? 9 : c;
    uint32_t cycle = c >= 9 ? 8000u : c * 600u + 2000u;
    uint32_t p = t % cycle;
    unsigned slot = p / 600u, into = p % 600u;
    if (c >= 9 && p >= 4800u) return p < 4800u + 900u; /* the long 9th flash runs past its slot */
    if (slot >= flashes) return false;
    return into < 300u;
}

static app_rgb_t rgb(uint8_t r, uint8_t g, uint8_t b) { app_rgb_t x = {r, g, b}; return x; }

static app_rgb_t ref_colour(const ref_t *r, uint32_t t)
{
    switch (ref_mode(r, t)) {
    case R_STALE: return rgb(12, 12, 12);
    case R_DAEMON_DOWN: return t % 2000u < 1000u ? rgb(150, 0, 0) : rgb(0, 0, 0);
    case R_QUIET: return rgb(30, 0, 30);
    case R_BLOCKED: return ref_counted_on(r->s.count, t) ? rgb(120, 0, 120) : rgb(0, 0, 0);
    case R_FAILED: return rgb(150, 0, 0);
    case R_PAUSED: return rgb(120, 50, 0);
    case R_RUNNING: return app_scale(rgb(0, 0, 255), app_pulse(t)); /* release 1 rule, unchanged */
    case R_IDLE: return rgb(0, 60, 0);
    }
    return rgb(1, 2, 3);
}

static void ref_feed(ref_t *r, uint32_t t, app_status_t s)
{
    r->have = true;
    r->last = t;
    r->s = s;
    unsigned c = c_of(s.count);
    if (!s.blocked) r->acked = false;
    else if (r->acked && c > r->mark) r->acked = false;
    else if (r->acked) r->mark = c;
}

static bool ref_press(ref_t *r, uint32_t t)
{
    if (ref_mode(r, t) != R_BLOCKED) return false;
    r->acked = true;
    r->mark = c_of(r->s.count);
    return true;
}

static bool same_rgb(app_rgb_t a, app_rgb_t b) { return a.r == b.r && a.g == b.g && a.b == b.b; }

/* ---- criteria 11/12: the encoder against the table, every phase of every count ---- */

static void test_encoder_matches_table(void)
{
    int bad = 0;
    for (unsigned c = 0; c <= 255; c++) {
        uint8_t count = (uint8_t)c;
        if (c > 99 && c != 0xFF) continue; /* not a value the parser can produce */
        uint32_t want_cycle = (c == 0 || c == 0xFF) ? 0u : c >= 9 ? 8000u : c * 600u + 2000u;
        if (app_blink_cycle_ms(count) != want_cycle) {
            printf("FAIL cycle(%u) = %u, want %u\n", c, (unsigned)app_blink_cycle_ms(count), (unsigned)want_cycle);
            bad++;
            continue;
        }
        if (want_cycle == 0) continue;
        unsigned rises = 0, on_ms = 0;
        bool prev = false;
        for (uint32_t p = 0; p < want_cycle; p++) {
            bool on = app_blink_on(count, p);
            if (on != ref_counted_on(count, p) && bad++ < 5) printf("FAIL on(%u, %u) = %d\n", c, (unsigned)p, on);
            rises += on && !prev;
            on_ms += on;
            prev = on;
        }
        unsigned want_rises = c >= 9 ? 9 : c, want_on = c >= 9 ? 8 * 300 + 900 : c * 300;
        if (rises != want_rises || on_ms != want_on) {
            printf("FAIL count %u: %u flashes / %u ms lit, want %u / %u\n", c, rises, on_ms, want_rises, want_on);
            bad++;
        }
        /* the pause: at least 2000 ms dark at the end of every cycle (SPEC: "then at least 2.3 s dark") */
        for (uint32_t p = want_cycle - 2000u; p < want_cycle; p++) {
            if (app_blink_on(count, p)) { printf("FAIL count %u lit at %u in the pause\n", c, (unsigned)p); bad++; break; }
        }
    }
    CHECK(bad == 0);
    printf("pass test_encoder_matches_table\n");
}

/* ---- criteria 13-19: model-based random sequences ---- */

static app_status_t random_status(void)
{
    app_status_t s;
    s.running = (uint8_t)below(2);
    s.paused = (uint8_t)below(2);
    s.failed = (uint8_t)below(2);
    s.daemon = below(8) != 0;            /* mostly up */
    s.blocked = below(4) != 0;           /* mostly blocked: that is where the ack lives */
    uint32_t k = below(10);
    s.count = k == 0 ? 0xFF : k == 1 ? 0 : k < 6 ? (uint8_t)(1 + below(10)) : (uint8_t)below(100);
    return s;
}

static const char *ref_name(ref_mode_t m)
{
    static const char *n[] = {"STALE", "DAEMON_DOWN", "QUIET", "BLOCKED", "FAILED", "PAUSED", "RUNNING", "IDLE"};
    return n[m];
}

static void test_model_sequences(void)
{
    enum { RUNS = 4000, STEPS = 120 };
    long steps = 0, presses_acked = 0, quiet_seen = 0, rearm_seen = 0, mismatches = 0;
    for (int run = 0; run < RUNS && mismatches == 0; run++) {
        app_state_t st;
        app_state_init(&st);
        ref_t ref;
        memset(&ref, 0, sizeof ref);
        uint32_t t = below(4) == 0 ? 0xFFFFFFFFu - below(200000) : rnd(); /* some runs cross the wrap */
        char trace[STEPS][64];
        for (int i = 0; i < STEPS; i++) {
            uint32_t a = below(100);
            if (a < 35) {
                app_status_t s = random_status();
                bool was_quiet = ref_mode(&ref, t) == R_QUIET;
                app_status_feed(&st, t, s);
                ref_feed(&ref, t, s);
                if (was_quiet && ref_mode(&ref, t) == R_BLOCKED) rearm_seen++;
                snprintf(trace[i], sizeof trace[i], "t=%u feed d%u b%u c%u", (unsigned)t, s.daemon, s.blocked, s.count);
            } else if (a < 40 && ref.have) { /* the same status again, with a smaller or larger count */
                app_status_t s = ref.s;
                s.count = (uint8_t)(c_of(s.count) + below(3) > 1 ? c_of(s.count) + below(3) - 1 : 0);
                if (s.count > 99) s.count = 99;
                app_status_feed(&st, t, s);
                ref_feed(&ref, t, s);
                snprintf(trace[i], sizeof trace[i], "t=%u nudge c%u", (unsigned)t, s.count);
            } else if (a < 60) {
                app_press_result_t got = app_status_press(&st, t);
                bool want = ref_press(&ref, t);
                presses_acked += want;
                if ((got == APP_PRESS_ACKED) != want) {
                    printf("FAIL run %d step %d: press returned %d, want %d\n", run, i, (int)got, want);
                    mismatches++;
                }
                snprintf(trace[i], sizeof trace[i], "t=%u press -> %d", (unsigned)t, (int)got);
            } else if (a < 95) {
                t += below(3000);
                snprintf(trace[i], sizeof trace[i], "t=%u wait", (unsigned)t);
            } else {
                t += 29000u + below(3000); /* around the stale edge */
                snprintf(trace[i], sizeof trace[i], "t=%u long wait", (unsigned)t);
            }
            steps++;
            /* check the mode and the colour now and across the next 10 s, without moving time on */
            ref_mode_t want_mode = ref_mode(&ref, t);
            quiet_seen += want_mode == R_QUIET;
            bool bad = (int)app_status_mode(&st, t) != (int)want_mode;
            for (uint32_t dt = 0; dt < 10000u && !bad; dt += 1 + below(97)) {
                if (!same_rgb(app_status_colour(&st, t + dt), ref_colour(&ref, t + dt))) {
                    app_rgb_t g = app_status_colour(&st, t + dt), w = ref_colour(&ref, t + dt);
                    printf("FAIL colour at +%u: (%u,%u,%u), want (%u,%u,%u)\n", (unsigned)dt, g.r, g.g, g.b, w.r, w.g, w.b);
                    bad = true;
                }
            }
            if (bad) {
                printf("FAIL run %d step %d: mode %s, want %s. Last actions:\n", run, i,
                       app_mode_name(app_status_mode(&st, t)), ref_name(want_mode));
                for (int j = i > 8 ? i - 8 : 0; j <= i; j++) printf("    %s\n", trace[j]);
                mismatches++;
                break;
            }
        }
    }
    printf("model: %ld steps, %ld acks, %ld quiet checks, %ld re-arms on a rise, %ld mismatches\n", steps,
           presses_acked, quiet_seen, rearm_seen, mismatches);
    CHECK(mismatches == 0);
    CHECK(presses_acked > 1000 && quiet_seen > 1000 && rearm_seen > 100); /* the generator reached the cases */
    printf("pass test_model_sequences\n");
}

/* ---- criterion 20: ack line for every count and every buffer size ---- */

static void test_ack_format_all(void)
{
    int bad = 0;
    for (unsigned c = 0; c <= 255; c++) {
        char want[32];
        snprintf(want, sizeof want, "ACK count=%u", c == 0xFF ? 0u : c);
        if (c > 99 && c != 0xFF) continue;
        for (size_t size = 1; size <= 20; size++) {
            char buf[32];
            memset(buf, '#', sizeof buf);
            int n = app_ack_format(buf, size, (uint8_t)c);
            size_t keep = strlen(want) < size - 1 ? strlen(want) : size - 1;
            if (n != (int)strlen(want) || memcmp(buf, want, keep) != 0 || buf[keep] != '\0' ||
                buf[size] != '#') {
                if (bad++ < 5) printf("FAIL ack(%u, size %u) = %d '%s'\n", c, (unsigned)size, n, buf);
            }
        }
    }
    CHECK(bad == 0);
    printf("pass test_ack_format_all\n");
}

/* ---- criterion 21: debounce, random bouncy presses, checked by invariants ---- */

static void test_debounce_random_traces(void)
{
    long presses = 0, events = 0, bad = 0;
    for (int run = 0; run < 2000 && bad == 0; run++) {
        app_button_t b;
        uint32_t t = below(3) == 0 ? 0xFFFFFFFFu - below(5000) : rnd();
        bool held_at_boot = below(4) == 0;
        app_button_init(&b, t);
        bool level = held_at_boot;
        /* idle (or held) for a while first */
        for (int i = 0; i < 20; i++, t += 10) {
            if (app_button_update(&b, t, level)) { printf("FAIL run %d: event while %s at boot\n", run, level ? "held" : "released"); bad++; }
        }
        for (int p = 0; p < 10 && bad == 0; p++) {
            /* release (with bounce), stay released >= 40 ms, then press (with bounce), hold for a random time */
            int got = 0;
            for (int phase = 0; phase < 2; phase++) {
                bool target = phase == 1;
                int bounces = (int)below(4);
                for (int k = 0; k < bounces; k++) {
                    level = target; /* each bounce: 10 ms at the new level, 10 ms back */
                    if (app_button_update(&b, t, level)) got++;
                    t += 10;
                    level = !target;
                    if (app_button_update(&b, t, level)) got++;
                    t += 10;
                }
                level = target;
                uint32_t hold = target ? below(200) : 40 + below(200);
                for (uint32_t h = 0; h <= hold; h += 10, t += 10)
                    if (app_button_update(&b, t, level)) got++;
                if (phase == 0 && got != 0) { printf("FAIL run %d press %d: event on release\n", run, p); bad++; }
            }
            /* a settled press (held >= 30 ms after its last bounce) gives exactly one event; shorter, none */
            presses++;
            events += got;
            if (got > 1) { printf("FAIL run %d press %d: %d events\n", run, p, got); bad++; }
        }
    }
    CHECK(bad == 0);
    CHECK(events > presses / 2); /* most random holds are long enough */
    printf("debounce: %ld presses, %ld events, %ld bad\n", presses, events, bad);

    /* exactness: a clean press held h ms (sampled every 10 ms) fires iff h >= 30, at press + 30 */
    for (uint32_t h = 0; h <= 100; h += 10) {
        app_button_t b;
        app_button_init(&b, 0);
        uint32_t t = 0;
        for (; t < 500; t += 10) CHECK(!app_button_update(&b, t, false));
        uint32_t fired_at = 0xFFFFFFFFu;
        int n = 0;
        for (uint32_t k = 0; k <= h; k += 10, t += 10)
            if (app_button_update(&b, t, true)) { n++; fired_at = k; }
        for (int k = 0; k < 20; k++, t += 10)
            if (app_button_update(&b, t, false)) n += 100;
        if (h >= 30) CHECK(n == 1 && fired_at == 30);
        else CHECK(n == 0);
    }
    /* exactness at 1 ms sampling: a bounce-free press fires at exactly +30 ms, never at +29 */
    for (int k = 0; k < 200; k++) {
        app_button_t b;
        uint32_t t0 = k < 100 ? rnd() : 0xFFFFFFFFu - (uint32_t)k; /* half of them straddle the wrap */
        app_button_init(&b, t0);
        uint32_t t = t0;
        for (int i = 0; i < 50; i++, t++) CHECK(!app_button_update(&b, t, false));
        uint32_t down = t;
        int n = 0;
        uint32_t at = 0;
        for (int i = 0; i < 60; i++, t++)
            if (app_button_update(&b, t, true)) { n++; at = t - down; }
        CHECK(n == 1 && at == 30);
    }
    printf("pass test_debounce_random_traces\n");
}

int main(void)
{
    test_encoder_matches_table();
    test_model_sequences();
    test_ack_format_all();
    test_debounce_random_traces();
    printf(failures ? "%d failures\n" : "ok\n", failures);
    return failures;
}
