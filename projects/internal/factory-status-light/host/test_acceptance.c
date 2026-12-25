/* Sentinel's acceptance tests for core/ (SPEC.md protocol rules 1-6 and criteria 6-18).
 * Independent of test_core.c: a differential fuzz of accumulator + parser against a small reference
 * model written straight from the SPEC text, plus boundary cases. Release 3 adds count=<0..99>. Exit code is the failure count. */
#include <stdio.h>
#include <stdlib.h>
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

/* ---- reference model, from the SPEC text only ---- */

/* Returns 1 and fills *out if the raw line (bytes before '\n') is accepted. */
static int ref_line(const char *raw, size_t raw_len, app_status_t *out)
{
    char line[256];
    size_t len = raw_len;
    if (len > 0 && raw[len - 1] == '\r') len--;       /* rule 1: a '\r' before '\n' is ignored */
    if (len > 64) return 0;                              /* rule 1: over 64 characters rejected */
    memcpy(line, raw, len);
    line[len] = '\0';
    if (len < 2 || line[0] != 'S' || line[1] != ' ') return 0; /* rule 2 */
    app_status_t s = {0, 0, 0, 1, 0, APP_COUNT_NONE};    /* rule 5 (r2: blocked=0; r3: count=NONE) */
    char *p = line + 2;
    while (*p) {
        if (*p == ' ') { p++; continue; }
        char *tok = p;
        while (*p && *p != ' ') p++;
        size_t tlen = (size_t)(p - tok);
        char *eq = memchr(tok, '=', tlen);
        if (!eq || eq == tok) return 0; /* rule 2: token without "=" (or "key=value" with no key) */
        size_t klen = (size_t)(eq - tok), vlen = tlen - klen - 1;
        if (klen == 5 && !memcmp(tok, "count", 5)) {    /* release 3: value must fully match 0|[1-9][0-9]? */
            const char *v = eq + 1;
            if (vlen == 1 && v[0] >= '0' && v[0] <= '9') s.count = (uint8_t)(v[0] - '0');
            else if (vlen == 2 && v[0] >= '1' && v[0] <= '9' && v[1] >= '0' && v[1] <= '9')
                s.count = (uint8_t)(10 * (v[0] - '0') + (v[1] - '0'));
            else return 0;
            continue;
        }
        uint8_t *f = NULL;
        if (klen == 7 && !memcmp(tok, "running", 7)) f = &s.running;
        else if (klen == 6 && !memcmp(tok, "paused", 6)) f = &s.paused;
        else if (klen == 6 && !memcmp(tok, "failed", 6)) f = &s.failed;
        else if (klen == 6 && !memcmp(tok, "daemon", 6)) f = &s.daemon;
        else if (klen == 7 && !memcmp(tok, "blocked", 7)) f = &s.blocked;
        if (!f) continue;                                /* rule 4 */
        if (vlen != 1 || (eq[1] != '0' && eq[1] != '1')) return 0; /* rule 3 */
        *f = (uint8_t)(eq[1] - '0');
    }
    *out = s;
    return 1;
}

/* The priority table, rows 2-7 (row 1, STALE, is timing and is tested separately). */
static app_mode_t ref_mode(app_status_t s)
{
    if (!s.daemon) return APP_MODE_DAEMON_DOWN;
    if (s.blocked) return APP_MODE_BLOCKED;
    if (s.failed) return APP_MODE_FAILED;
    if (s.paused) return APP_MODE_PAUSED;
    if (s.running) return APP_MODE_RUNNING;
    return APP_MODE_IDLE;
}

static unsigned rng_state = 12345u;
static unsigned rnd(unsigned n)
{
    rng_state = rng_state * 1103515245u + 12345u;
    return (rng_state >> 8) % n;
}

static const char *PIECES[] = {"running=", "paused=", "failed=", "daemon=", "blocked=", "limited=", "foo=",
                               "0", "1", "2", "", " ", " ", "x", "=", "bar", "running", "blocked", "\r", "S",
                               "11", "count=", "count", "07", "100", "-1", "99", "count=1.0"};

static size_t gen_line(char *buf)
{
    size_t n = 0;
    if (rnd(10)) { buf[n++] = 'S'; buf[n++] = ' '; }
    else buf[n++] = (char)("sSX "[rnd(4)]);
    unsigned tokens = rnd(12);
    for (unsigned i = 0; i < tokens && n < 180; i++) {
        if (rnd(3) == 0) {
            const char *pc = PIECES[rnd(sizeof PIECES / sizeof PIECES[0])];
            size_t l = strlen(pc);
            memcpy(buf + n, pc, l);
            n += l;
        } else {
            static const char *KEYS[] = {"running=", "paused=", "failed=", "daemon=", "blocked=", "pad=",
                                         "count="};
            const char *k = KEYS[rnd(7)];
            size_t l = strlen(k);
            memcpy(buf + n, k, l);
            n += l;
            if (k[0] == 'p' && k[1] == 'a' && k[2] == 'd') {
                unsigned pad = rnd(40);
                for (unsigned j = 0; j < pad; j++) buf[n++] = 'z';
            } else if (k[0] == 'c') { /* count: mostly 0..99, sometimes a bad form */
                static const char *BAD[] = {"07", "100", "-1", "", "x", "1.0", "00", "+5"};
                if (rnd(6)) n += (size_t)sprintf(buf + n, "%u", rnd(100));
                else {
                    const char *v = BAD[rnd(8)];
                    memcpy(buf + n, v, strlen(v));
                    n += strlen(v);
                }
            } else {
                buf[n++] = rnd(8) ? (char)('0' + rnd(2)) : '7';
            }
            buf[n++] = ' ';
        }
    }
    /* trim or extend to land on the 63..66 boundary often */
    if (rnd(3) == 0) {
        size_t target = 60 + rnd(8);
        if (n > target) n = target;
        while (n < target) buf[n++] = 'q';
    }
    if (rnd(4) == 0) buf[n++] = '\r';
    return n;
}

static void test_differential_fuzz(void)
{
    app_line_t acc;
    app_line_init(&acc);
    int accepted = 0, rejected = 0, mismatches = 0, blocked_seen = 0, blocked_mode = 0, count_seen = 0;
    for (int iter = 0; iter < 200000; iter++) {
        char raw[256];
        size_t len = gen_line(raw);
        app_status_t want, got = {9, 9, 9, 9, 9, 9};
        int want_ok = ref_line(raw, len, &want);
        app_line_result_t r = APP_LINE_NONE;
        for (size_t i = 0; i < len; i++) {
            r = app_line_push(&acc, (uint8_t)raw[i]);
            if (r != APP_LINE_NONE) break;
        }
        if (r != APP_LINE_NONE) { mismatches++; printf("FAIL line ended early (iter %d)\n", iter); continue; }
        r = app_line_push(&acc, '\n');
        int got_ok = r == APP_LINE_READY && app_parse_status(acc.buf, &got);
        int same = got_ok == want_ok && (!got_ok || memcmp(&got, &want, sizeof got) == 0);
        if (!same) {
            if (mismatches < 5) printf("FAIL mismatch len=%u want_ok=%d got_ok=%d: \"%.*s\"\n", (unsigned)len,
                                       want_ok, got_ok, (int)len, raw);
            mismatches++;
        }
        if (same && got_ok) {
            app_state_t st;
            app_state_init(&st);
            app_status_feed(&st, 1000, got);
            app_mode_t m = app_status_mode(&st, 1100);
            if (m != ref_mode(want)) {
                if (mismatches < 5) printf("FAIL mode %s, want %s: \"%.*s\"\n", app_mode_name(m),
                                           app_mode_name(ref_mode(want)), (int)len, raw);
                mismatches++;
            }
            blocked_seen += want.blocked;
            blocked_mode += m == APP_MODE_BLOCKED;
            count_seen += want.count != APP_COUNT_NONE;
        }
        want_ok ? accepted++ : rejected++;
    }
    printf("     fuzz: %d accepted, %d rejected, %d mismatches; %d accepted with blocked=1, %d in BLOCKED mode;"
           " %d accepted with a count\n", accepted, rejected, mismatches, blocked_seen, blocked_mode, count_seen);
    CHECK(mismatches == 0);
    CHECK(blocked_seen > 1000 && blocked_mode > 500); /* the generator exercised the new key and row */
    CHECK(count_seen > 1000);                          /* release 3: and the count key */
    CHECK(accepted > 10000 && rejected > 10000); /* the generator hit both sides */
}

/* Rule 6 for the accumulator: a too-long line then a valid one; the state keeps its old timer. */
static void test_rule6_overlong_does_not_feed(void)
{
    app_state_t st;
    app_status_t s;
    app_line_t acc;
    app_state_init(&st);
    app_line_init(&acc);
    const char *ok = "S paused=1\n";
    for (const char *p = ok; *p; p++)
        if (app_line_push(&acc, (uint8_t)*p) == APP_LINE_READY && app_parse_status(acc.buf, &s))
            app_status_feed(&st, 1000, s);
    CHECK(st.ever_received && st.last_valid_ms == 1000);
    for (int i = 0; i < 300; i++) app_line_push(&acc, 'S');
    CHECK(app_line_push(&acc, '\n') == APP_LINE_TOO_LONG);
    CHECK(app_status_mode(&st, 30999) == APP_MODE_PAUSED);
    CHECK(app_status_mode(&st, 31000) == APP_MODE_STALE);
}

/* Criterion 15 plus: STALE holds for the whole stale window, until the counter comes round again. */
static void test_wrap_window(void)
{
    app_state_t st;
    app_status_t s = {0, 0, 0, 1, 0, APP_COUNT_NONE};
    app_state_init(&st);
    app_status_feed(&st, 0xFFFFF000u, s);
    CHECK(app_status_mode(&st, 0xFFFFF000u) == APP_MODE_IDLE);
    CHECK(app_status_mode(&st, 0xFFFFFFFFu) == APP_MODE_IDLE);
    CHECK(app_status_mode(&st, 0x0000652Fu) == APP_MODE_IDLE);
    CHECK(app_status_mode(&st, 0x00006530u) == APP_MODE_STALE);
    CHECK(app_status_mode(&st, 0x7FFFFFFFu) == APP_MODE_STALE);
}

/* Pulse formula over a full period, against the SPEC's integer formula. */
static void test_pulse_formula(void)
{
    for (uint32_t t = 0; t < 4000; t++) {
        uint32_t x = t % 2000, tri = x < 1000 ? x : 2000 - x;
        CHECK(app_pulse(t) == (uint8_t)(20 + 235 * tri / 1000));
    }
    CHECK(app_pulse(0) == 20 && app_pulse(500) == 137 && app_pulse(1000) == 255 && app_pulse(1500) == 137);
    CHECK(app_pulse(0xFFFFFFFFu) == (uint8_t)(20 + 235 * (2000 - 0xFFFFFFFFu % 2000) / 1000));
}

/* Criterion 16, read across a full blink/pulse period: no lower-priority colour ever shows through
 * (release 2: blocked=1 is set too, and daemon=0 still wins over it). */
static void test_priority_over_time(void)
{
    app_state_t st;
    app_status_t s = {1, 1, 1, 0, 1, 18};
    app_state_init(&st);
    app_status_feed(&st, 0, s);
    for (uint32_t t = 0; t < 4000; t++) {
        app_rgb_t c = app_status_colour(&st, t);
        int red = c.r == 150 && c.g == 0 && c.b == 0, off = c.r == 0 && c.g == 0 && c.b == 0;
        CHECK(t % 2000 < 1000 ? red : off);
    }
}

int main(void)
{
    test_differential_fuzz();
    test_rule6_overlong_does_not_feed();
    test_wrap_window();
    test_pulse_formula();
    test_priority_over_time();
    printf("%s\n", failures ? "FAILED" : "ok");
    return failures;
}
