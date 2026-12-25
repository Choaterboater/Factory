/* PC tests for core/. Each test is named after the SPEC.md acceptance criterion it covers: test_NN_ for
 * the first release (git show 4856383:.../SPEC.md), test_r2_NN_ for release 2 (blocked=1, git show
 * de0182f:.../SPEC.md), test_r3_NN_ for release 3 (count= and the BOOT acknowledge, SPEC.md).
 * Each CHECK that fails prints its line; the exit code is the failure count. */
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

#define RUN(test) \
    do { \
        int before = failures; \
        test(); \
        printf("%-4s %s\n", failures == before ? "pass" : "FAIL", #test); \
    } while (0)

static int same(app_rgb_t c, uint8_t r, uint8_t g, uint8_t b)
{
    return c.r == r && c.g == g && c.b == b;
}

static int parse(const char *line, app_status_t *out)
{
    return app_parse_status(line, out);
}

static int is_status(app_status_t s, int running, int paused, int failed, int daemon)
{
    return s.running == running && s.paused == paused && s.failed == failed && s.daemon == daemon;
}

/* Feeds a string; returns the result of the last byte and copies a READY line into out. */
static app_line_result_t feed_str(app_line_t *acc, const char *bytes, char *out)
{
    app_line_result_t r = APP_LINE_NONE;
    for (const char *p = bytes; *p; p++) {
        r = app_line_push(acc, (uint8_t)*p);
        if (r == APP_LINE_READY && out) strcpy(out, acc->buf);
    }
    return r;
}

static app_state_t fed(uint32_t at, const char *line)
{
    app_state_t st;
    app_status_t s;
    app_state_init(&st);
    if (app_parse_status(line, &s)) app_status_feed(&st, at, s);
    return st;
}

/* ---- template ---- */

static void test_19_scale(void)
{
    app_rgb_t c = {255, 100, 0}, off = app_scale(c, 0), full = app_scale(c, 255), half = app_scale(c, 128);
    CHECK(same(off, 0, 0, 0));
    CHECK(same(full, 255, 100, 0));
    CHECK(same(half, 128, 50, 0));
}

/* ---- parser ---- */

static void test_06_parse_full_line(void)
{
    app_status_t s;
    CHECK(parse("S running=1 paused=0 failed=0 daemon=1", &s));
    CHECK(is_status(s, 1, 0, 0, 1));
    CHECK(parse("S running=0 paused=1 failed=1 daemon=0", &s));
    CHECK(is_status(s, 0, 1, 1, 0));
}

static void test_07_parse_defaults(void)
{
    app_status_t s;
    CHECK(parse("S running=1", &s));
    CHECK(is_status(s, 1, 0, 0, 1));
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S ", &s));
    CHECK(is_status(s, 0, 0, 0, 1));
}

static void test_08_parse_unknown_keys_ignored(void)
{
    app_status_t s;
    CHECK(parse("S running=1 limited=1 foo=bar", &s));
    CHECK(is_status(s, 1, 0, 0, 1));
    CHECK(parse("S limited=", &s)); /* unknown key, any value, even empty */
    CHECK(is_status(s, 0, 0, 0, 1));
}

static void test_09_parse_rejects(void)
{
    static const char *bad[] = {"", "X running=1", "S running=2", "S running=", "S running",
                                "s running=1", "Srunning=1", "S", "S running=11", "S paused=0 =1"};
    for (size_t i = 0; i < sizeof bad / sizeof bad[0]; i++) {
        app_status_t s = {9, 9, 9, 9, 9};
        CHECK(!parse(bad[i], &s));
        CHECK(is_status(s, 9, 9, 9, 9) && s.blocked == 9); /* untouched */
        if (parse(bad[i], &s)) printf("     accepted: \"%s\"\n", bad[i]);
    }
}

/* ---- accumulator ---- */

static void test_10_accumulator_line_endings_and_chunks(void)
{
    app_line_t acc;
    char got[APP_LINE_MAX + 2] = "";

    app_line_init(&acc);
    CHECK(feed_str(&acc, "S running=1\n", got) == APP_LINE_READY);
    CHECK(strcmp(got, "S running=1") == 0);

    got[0] = '\0';
    CHECK(feed_str(&acc, "S running=1\r\n", got) == APP_LINE_READY);
    CHECK(strcmp(got, "S running=1") == 0);

    got[0] = '\0';
    CHECK(feed_str(&acc, "S ru", got) == APP_LINE_NONE);
    CHECK(feed_str(&acc, "nning=", got) == APP_LINE_NONE);
    CHECK(feed_str(&acc, "1\r\n", got) == APP_LINE_READY);
    CHECK(strcmp(got, "S running=1") == 0);

    got[0] = '\0';
    CHECK(feed_str(&acc, "\n", got) == APP_LINE_READY); /* empty line comes out (and the parser rejects it) */
    CHECK(strcmp(got, "") == 0);
}

static void test_11_accumulator_length_limit(void)
{
    app_line_t acc;
    char got[APP_LINE_MAX + 2] = "", line[128];
    app_status_t s;

    app_line_init(&acc);
    memset(line, 'x', 65);
    line[65] = '\n';
    line[66] = '\0';
    CHECK(feed_str(&acc, line, got) == APP_LINE_TOO_LONG);
    CHECK(feed_str(&acc, "S paused=1\n", got) == APP_LINE_READY);
    CHECK(parse(got, &s) && is_status(s, 0, 1, 0, 1));

    /* far longer than the buffer: still one rejection, then back in step */
    memset(line, 'y', 120);
    line[120] = '\n';
    line[121] = '\0';
    CHECK(feed_str(&acc, line, got) == APP_LINE_TOO_LONG);

    /* exactly 64 characters, valid, with and without "\r" */
    strcpy(line, "S running=1 paused=0 failed=0 daemon=1 pad=");
    while (strlen(line) < 64) strcat(line, "z");
    CHECK(strlen(line) == 64);
    char with_nl[80], with_crnl[80];
    sprintf(with_nl, "%s\n", line);
    sprintf(with_crnl, "%s\r\n", line);
    got[0] = '\0';
    CHECK(feed_str(&acc, with_nl, got) == APP_LINE_READY);
    CHECK(strcmp(got, line) == 0);
    CHECK(parse(got, &s) && is_status(s, 1, 0, 0, 1));
    got[0] = '\0';
    CHECK(feed_str(&acc, with_crnl, got) == APP_LINE_READY);
    CHECK(strcmp(got, line) == 0);

    /* 65 characters plus "\r\n" is still too long */
    strcat(line, "z");
    sprintf(with_crnl, "%s\r\n", line);
    CHECK(feed_str(&acc, with_crnl, got) == APP_LINE_TOO_LONG);
}

/* ---- state and colour ---- */

static void test_12_stale_before_any_line(void)
{
    app_state_t st;
    app_state_init(&st);
    CHECK(same(app_status_colour(&st, 0), 12, 12, 12));
    CHECK(same(app_status_colour(&st, 100000), 12, 12, 12));
    CHECK(app_status_mode(&st, 0) == APP_MODE_STALE);
}

static void test_13_stale_after_30s(void)
{
    app_state_t st = fed(1000, "S running=0 paused=0 failed=0 daemon=1");
    CHECK(same(app_status_colour(&st, 30999), 0, 60, 0));
    CHECK(same(app_status_colour(&st, 31000), 12, 12, 12));
}

static void test_14_rejected_line_keeps_timer(void)
{
    app_state_t st = fed(1000, "S ");
    app_status_t s = {0, 0, 0, 1, 0};
    if (app_parse_status("S running=2", &s)) app_status_feed(&st, 20000, s); /* the main.c pattern */
    CHECK(same(app_status_colour(&st, 31000), 12, 12, 12));
    CHECK(st.last_valid_ms == 1000);
}

static void test_15_timer_wraps(void)
{
    app_state_t st = fed(0xFFFFF000u, "S ");
    CHECK(same(app_status_colour(&st, 0x00000F00u), 0, 60, 0));
    CHECK(same(app_status_colour(&st, 0x0000652Fu), 0, 60, 0));
    CHECK(same(app_status_colour(&st, 0x00006530u), 12, 12, 12));
}

static void test_16_priority(void)
{
    const uint32_t at = 5000, read = at + 100;
    app_state_t st;

    st = fed(at, "S daemon=0 failed=1 paused=1 running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_DAEMON_DOWN);
    st = fed(at, "S failed=1 paused=1 running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_FAILED);
    CHECK(same(app_status_colour(&st, read), 150, 0, 0));
    st = fed(at, "S paused=1 running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_PAUSED);
    CHECK(same(app_status_colour(&st, read), 120, 50, 0));
    st = fed(at, "S running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_RUNNING);
    app_rgb_t c = app_status_colour(&st, read);
    CHECK(c.r == 0 && c.g == 0 && c.b == app_pulse(read));
    st = fed(at, "S running=0 paused=0 failed=0 daemon=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_IDLE);
    CHECK(same(app_status_colour(&st, read), 0, 60, 0));
}

static void test_17_daemon_down_blink(void)
{
    app_state_t st = fed(10000, "S daemon=0");
    CHECK(same(app_status_colour(&st, 10000), 150, 0, 0)); /* t % 2000 == 0 */
    CHECK(same(app_status_colour(&st, 10999), 150, 0, 0));
    CHECK(same(app_status_colour(&st, 11000), 0, 0, 0));
    CHECK(same(app_status_colour(&st, 11999), 0, 0, 0));
}

static void test_18_running_pulse(void)
{
    app_state_t st = fed(10000, "S running=1");
    CHECK(same(app_status_colour(&st, 10000), 0, 0, 20));
    CHECK(same(app_status_colour(&st, 10500), 0, 0, 137));
    CHECK(same(app_status_colour(&st, 11000), 0, 0, 255));
    CHECK(same(app_status_colour(&st, 11500), 0, 0, 137));
    CHECK(app_pulse(2000) == 20);
    for (uint32_t t = 10001; t <= 11000; t++) {
        app_rgb_t prev = app_status_colour(&st, t - 1), cur = app_status_colour(&st, t);
        CHECK(cur.r == 0 && cur.g == 0);
        CHECK(cur.b >= prev.b);
    }
}

/* ---- release 2: blocked=1 (SPEC.md criteria 6-12) ---- */

static void test_r2_06_parse_blocked(void)
{
    app_status_t s;
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S running=0 paused=0 failed=0 daemon=1 blocked=1", &s));
    CHECK(is_status(s, 0, 0, 0, 1) && s.blocked == 1);
    CHECK(parse("S running=1 paused=1 failed=1 daemon=0 blocked=1", &s));
    CHECK(is_status(s, 1, 1, 1, 0) && s.blocked == 1);
    CHECK(parse("S running=0 paused=0 failed=0 daemon=1 blocked=0", &s));
    CHECK(is_status(s, 0, 0, 0, 1) && s.blocked == 0);
    CHECK(parse("S blocked=1 running=1", &s)); /* order does not matter to the parser */
    CHECK(is_status(s, 1, 0, 0, 1) && s.blocked == 1);
}

static void test_r2_07_blocked_defaults_to_0(void)
{
    app_status_t s;
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S running=1", &s));
    CHECK(is_status(s, 1, 0, 0, 1) && s.blocked == 0);
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S running=0 paused=0 failed=0 daemon=1", &s)); /* an old bridge's 4-field line */
    CHECK(is_status(s, 0, 0, 0, 1) && s.blocked == 0);
}

static void test_r2_08_blocked_bad_values_rejected(void)
{
    static const char *bad[] = {"S blocked=2", "S blocked=", "S blocked", "S blocked=10", "S blocked=x",
                                "S running=1 blocked=2"};
    for (size_t i = 0; i < sizeof bad / sizeof bad[0]; i++) {
        app_status_t s = {7, 7, 7, 7, 7};
        CHECK(!parse(bad[i], &s));
        CHECK(is_status(s, 7, 7, 7, 7) && s.blocked == 7); /* untouched */
        if (parse(bad[i], &s)) printf("     accepted: \"%s\"\n", bad[i]);
    }
}

static void test_r2_09_unknown_keys_still_ignored(void)
{
    app_status_t s;
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S running=1 limited=1 foo=bar", &s));
    CHECK(is_status(s, 1, 0, 0, 1) && s.blocked == 0);
    CHECK(parse("S blockedx=7 xblocked=1", &s)); /* keys that only look like blocked are unknown */
    CHECK(is_status(s, 0, 0, 0, 1) && s.blocked == 0);
}

static void test_r2_10_blocked_priority(void)
{
    const uint32_t at = 1000, read = 1100;
    app_state_t st;

    st = fed(at, "S daemon=0 blocked=1 failed=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_DAEMON_DOWN);
    st = fed(at, "S blocked=1 failed=1 paused=1 running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_BLOCKED);
    st = fed(at, "S blocked=1 running=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_BLOCKED);
    CHECK(same(app_status_colour(&st, read), 120, 0, 120)); /* the running pulse is hidden */
    st = fed(at, "S blocked=0 failed=1");
    CHECK(app_status_mode(&st, read) == APP_MODE_FAILED);
    st = fed(at, "S blocked=1");
    CHECK(app_status_mode(&st, 30999) == APP_MODE_BLOCKED);
    CHECK(app_status_mode(&st, 31000) == APP_MODE_STALE);
    CHECK(same(app_status_colour(&st, 31000), 12, 12, 12));
}

static void test_r2_11_blocked_blink(void)
{
    static const struct { uint32_t t; int on; } at[] = {
        {40000, 1}, {40001, 1}, {41999, 1}, {42000, 0}, {43999, 0}, {44000, 1}};
    for (size_t i = 0; i < sizeof at / sizeof at[0]; i++) {
        app_state_t st = fed(at[i].t - 100, "S blocked=1"); /* refreshed: never stale */
        app_rgb_t c = app_status_colour(&st, at[i].t);
        CHECK(at[i].on ? same(c, 120, 0, 120) : same(c, 0, 0, 0));
        if (!(at[i].on ? same(c, 120, 0, 120) : same(c, 0, 0, 0)))
            printf("     t=%u: got (%u,%u,%u)\n", (unsigned)at[i].t, c.r, c.g, c.b);
    }
    /* a full period, one ms at a time: 2000 ms magenta then 2000 ms off */
    app_state_t st = fed(40000, "S blocked=1");
    int on = 0;
    for (uint32_t t = 40000; t < 44000; t++) on += same(app_status_colour(&st, t), 120, 0, 120);
    CHECK(on == 2000);
    /* wrap: 0xFFFFFFFF % 4000 == 3295, so off */
    st = fed(0xFFFFF000u, "S blocked=1");
    CHECK(app_status_mode(&st, 0xFFFFFFFFu) == APP_MODE_BLOCKED);
    CHECK(same(app_status_colour(&st, 0xFFFFFFFFu), 0, 0, 0));
}

static void test_r2_12_mode_names_distinct(void)
{
    static const app_mode_t modes[] = {APP_MODE_STALE, APP_MODE_DAEMON_DOWN, APP_MODE_BLOCKED, APP_MODE_FAILED,
                                       APP_MODE_PAUSED, APP_MODE_RUNNING, APP_MODE_IDLE};
    const size_t n = sizeof modes / sizeof modes[0];
    CHECK(strcmp(app_mode_name(APP_MODE_BLOCKED), "BLOCKED") == 0);
    for (size_t i = 0; i < n; i++)
        for (size_t j = i + 1; j < n; j++) CHECK(strcmp(app_mode_name(modes[i]), app_mode_name(modes[j])) != 0);
}

/* ---- release 3: count= and the BOOT acknowledge (SPEC.md criteria 7-21) ---- */

/* Feeds one line into an existing state (the main.c pattern: rejected lines change nothing). */
static int feed(app_state_t *st, uint32_t at, const char *line)
{
    app_status_t s;
    if (!app_parse_status(line, &s)) return 0;
    app_status_feed(st, at, s);
    return 1;
}

static void test_r3_07_parse_count(void)
{
    app_status_t s;
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S running=0 paused=0 failed=0 daemon=1 blocked=1 count=18", &s));
    CHECK(is_status(s, 0, 0, 0, 1) && s.blocked == 1 && s.count == 18);
    CHECK(parse("S blocked=1 count=0", &s) && s.count == 0);
    CHECK(parse("S blocked=1 count=99", &s) && s.count == 99);
    CHECK(parse("S blocked=1 count=9", &s) && s.count == 9);
    CHECK(parse("S count=10", &s) && s.count == 10);
}

static void test_r3_08_count_defaults_to_none(void)
{
    app_status_t s;
    memset(&s, 0x55, sizeof s);
    CHECK(parse("S blocked=1", &s));
    CHECK(s.count == APP_COUNT_NONE && is_status(s, 0, 0, 0, 1) && s.blocked == 1);
    CHECK(parse("S running=1 paused=0 failed=0 daemon=1 blocked=0", &s)); /* a release 2 line */
    CHECK(s.count == APP_COUNT_NONE && is_status(s, 1, 0, 0, 1) && s.blocked == 0);
    CHECK(parse("S ", &s) && s.count == APP_COUNT_NONE && is_status(s, 0, 0, 0, 1) && s.blocked == 0);
}

static void test_r3_09_count_bad_values_rejected(void)
{
    static const char *bad[] = {"S count=100", "S count=07", "S count=-1", "S count=", "S count",
                                "S count=x", "S count=1.0", "S count=+1", "S count=00", "S blocked=1 count=1x"};
    for (size_t i = 0; i < sizeof bad / sizeof bad[0]; i++) {
        app_status_t s, before;
        memset(&s, 0x77, sizeof s);
        before = s;
        CHECK(!parse(bad[i], &s));
        CHECK(memcmp(&s, &before, sizeof s) == 0); /* untouched */
        if (parse(bad[i], &s)) printf("     accepted: \"%s\"\n", bad[i]);
    }
}

static void test_r3_10_longest_line_accepted(void)
{
    const char *line = "S running=1 paused=1 failed=1 daemon=1 blocked=1 count=99";
    char got[APP_LINE_MAX + 2] = "", with_crnl[80];
    app_line_t acc;
    app_status_t s;
    CHECK(strlen(line) == 57);
    app_line_init(&acc);
    sprintf(with_crnl, "%s\r\n", line);
    CHECK(feed_str(&acc, with_crnl, got) == APP_LINE_READY);
    CHECK(strcmp(got, line) == 0);
    CHECK(parse(got, &s) && is_status(s, 1, 1, 1, 1) && s.blocked == 1 && s.count == 99);
}

static void test_r3_11_blink_cycle(void)
{
    CHECK(app_blink_cycle_ms(0) == 0);
    CHECK(app_blink_cycle_ms(APP_COUNT_NONE) == 0);
    CHECK(app_blink_cycle_ms(1) == 2600);
    CHECK(app_blink_cycle_ms(2) == 3200);
    CHECK(app_blink_cycle_ms(8) == 6800);
    CHECK(app_blink_cycle_ms(9) == 8000);
    CHECK(app_blink_cycle_ms(18) == 8000);
    CHECK(app_blink_cycle_ms(99) == 8000);
}

/* Scans one cycle a ms at a time; checks the rising and falling edges and the total on-time. */
static void check_edges(uint8_t count, const uint32_t *rise, size_t n_rise, const uint32_t *fall, size_t n_fall,
                        uint32_t on_total)
{
    uint32_t cycle = app_blink_cycle_ms(count), got_rise[16], got_fall[16], on = 0;
    size_t nr = 0, nf = 0;
    bool prev = false;
    for (uint32_t p = 0; p < cycle; p++) {
        bool cur = app_blink_on(count, p);
        if (cur && !prev && nr < 16) got_rise[nr++] = p;
        if (!cur && prev && nf < 16) got_fall[nf++] = p;
        on += cur;
        prev = cur;
    }
    CHECK(!prev); /* the cycle ends dark, so it repeats cleanly */
    CHECK(nr == n_rise && nf == n_fall && on == on_total);
    for (size_t i = 0; i < nr && i < n_rise; i++) CHECK(got_rise[i] == rise[i]);
    for (size_t i = 0; i < nf && i < n_fall; i++) CHECK(got_fall[i] == fall[i]);
    if (nr != n_rise || nf != n_fall || on != on_total)
        printf("     count %u: %u rises, %u falls, %u ms on\n", count, (unsigned)nr, (unsigned)nf, (unsigned)on);
}

static void test_r3_12_blink_edges(void)
{
    static const uint32_t r1[] = {0}, f1[] = {300};
    static const uint32_t r2[] = {0, 600}, f2[] = {300, 900};
    static const uint32_t r8[] = {0, 600, 1200, 1800, 2400, 3000, 3600, 4200};
    static const uint32_t f8[] = {300, 900, 1500, 2100, 2700, 3300, 3900, 4500};
    static const uint32_t r9[] = {0, 600, 1200, 1800, 2400, 3000, 3600, 4200, 4800};
    static const uint32_t f9[] = {300, 900, 1500, 2100, 2700, 3300, 3900, 4500, 5700};
    check_edges(1, r1, 1, f1, 1, 300);
    check_edges(2, r2, 2, f2, 2, 600);
    check_edges(8, r8, 8, f8, 8, 2400);
    check_edges(9, r9, 9, f9, 9, 3300);
    check_edges(18, r9, 9, f9, 9, 3300);
    check_edges(99, r9, 9, f9, 9, 3300);
    CHECK(!app_blink_on(0, 0) && !app_blink_on(APP_COUNT_NONE, 0));
}

static void test_r3_13_counted_blink_colour(void)
{
    app_state_t st = fed(10000, "S blocked=1 count=3");
    int bad = 0;
    for (uint32_t k = 0; k < 7600; k++) {
        uint32_t t = 10000 + k;
        app_rgb_t c = app_status_colour(&st, t);
        int ok = app_blink_on(3, t % 3800) ? same(c, 120, 0, 120) : same(c, 0, 0, 0);
        bad += !ok;
    }
    CHECK(bad == 0);
    static const struct { uint32_t t; int on; } slow[] = {{12000, 1}, {13999, 1}, {14000, 0}, {15999, 0}};
    static const char *lines[] = {"S blocked=1 count=0", "S blocked=1"};
    for (size_t l = 0; l < 2; l++) {
        st = fed(10000, lines[l]);
        for (size_t i = 0; i < 4; i++) {
            app_rgb_t c = app_status_colour(&st, slow[i].t);
            CHECK(slow[i].on ? same(c, 120, 0, 120) : same(c, 0, 0, 0));
        }
    }
}

static void test_r3_14_priority_and_mode_names(void)
{
    app_state_t st = fed(1000, "S daemon=0 blocked=1 count=5");
    CHECK(app_status_mode(&st, 1100) == APP_MODE_DAEMON_DOWN);
    st = fed(1000, "S blocked=1 count=5 running=1 failed=1");
    CHECK(app_status_mode(&st, 1100) == APP_MODE_BLOCKED);
    st = fed(1000, "S blocked=0 count=0 running=1");
    CHECK(app_status_mode(&st, 1100) == APP_MODE_RUNNING);
    CHECK(strcmp(app_mode_name(APP_MODE_QUIET), "QUIET") == 0);
    static const app_mode_t modes[] = {APP_MODE_STALE, APP_MODE_DAEMON_DOWN, APP_MODE_QUIET, APP_MODE_BLOCKED,
                                       APP_MODE_FAILED, APP_MODE_PAUSED, APP_MODE_RUNNING, APP_MODE_IDLE};
    const size_t n = sizeof modes / sizeof modes[0];
    CHECK(n == 8);
    for (size_t i = 0; i < n; i++) {
        CHECK(strcmp(app_mode_name(modes[i]), "?") != 0);
        for (size_t j = i + 1; j < n; j++) CHECK(strcmp(app_mode_name(modes[i]), app_mode_name(modes[j])) != 0);
    }
}

static void test_r3_15_press_acks(void)
{
    app_state_t st = fed(1000, "S blocked=1 count=5");
    CHECK(app_status_press(&st, 1100) == APP_PRESS_ACKED);
    CHECK(st.acked && st.ack_count == 5);
    CHECK(app_status_mode(&st, 1100) == APP_MODE_QUIET);
    for (uint32_t t = 1100; t <= 9100; t += 100) CHECK(same(app_status_colour(&st, t), 30, 0, 30));
    CHECK(app_status_press(&st, 9100) == APP_PRESS_IGNORED);
    CHECK(app_status_mode(&st, 9100) == APP_MODE_QUIET);
}

static void test_r3_16_press_ignored_elsewhere(void)
{
    app_state_t st, before;

    st = fed(1000, "S blocked=0 count=0"); /* IDLE */
    before = st;
    CHECK(app_status_press(&st, 1100) == APP_PRESS_IGNORED);
    CHECK(memcmp(&st, &before, sizeof st) == 0);
    CHECK(feed(&st, 1200, "S blocked=1 count=2") && app_status_mode(&st, 1200) == APP_MODE_BLOCKED);

    st = fed(1000, "S running=1"); /* RUNNING */
    before = st;
    CHECK(app_status_press(&st, 1100) == APP_PRESS_IGNORED);
    CHECK(memcmp(&st, &before, sizeof st) == 0);
    CHECK(feed(&st, 1200, "S blocked=1 count=2") && app_status_mode(&st, 1200) == APP_MODE_BLOCKED);

    app_state_init(&st); /* STALE: no line yet */
    before = st;
    CHECK(app_status_press(&st, 1100) == APP_PRESS_IGNORED);
    CHECK(memcmp(&st, &before, sizeof st) == 0);
    CHECK(feed(&st, 1200, "S blocked=1 count=2") && app_status_mode(&st, 1200) == APP_MODE_BLOCKED);

    st = fed(1000, "S blocked=1 count=5"); /* STALE: 30 s after a blocked line */
    CHECK(app_status_mode(&st, 31000) == APP_MODE_STALE);
    before = st;
    CHECK(app_status_press(&st, 31000) == APP_PRESS_IGNORED);
    CHECK(memcmp(&st, &before, sizeof st) == 0);
    CHECK(feed(&st, 32000, "S blocked=1 count=5") && app_status_mode(&st, 32000) == APP_MODE_BLOCKED);

    st = fed(1000, "S daemon=0 blocked=1 count=5"); /* DAEMON_DOWN */
    before = st;
    CHECK(app_status_press(&st, 1100) == APP_PRESS_IGNORED);
    CHECK(memcmp(&st, &before, sizeof st) == 0);
    CHECK(feed(&st, 1200, "S daemon=1 blocked=1 count=5") && app_status_mode(&st, 1200) == APP_MODE_BLOCKED);
}

static app_state_t acked_at(uint8_t count)
{
    char line[40];
    sprintf(line, "S blocked=1 count=%u", count);
    app_state_t st = fed(1000, line);
    CHECK(app_status_press(&st, 1100) == APP_PRESS_ACKED);
    return st;
}

static void test_r3_17_rearm_on_rise(void)
{
    app_state_t st = acked_at(5);
    CHECK(feed(&st, 2000, "S blocked=1 count=5") && app_status_mode(&st, 2000) == APP_MODE_QUIET);
    CHECK(feed(&st, 3000, "S blocked=1 count=6") && app_status_mode(&st, 3000) == APP_MODE_BLOCKED);
    st = acked_at(19);
    CHECK(feed(&st, 2000, "S blocked=1 count=99") && app_status_mode(&st, 2000) == APP_MODE_BLOCKED);
}

static void test_r3_18_falling_count_stays_quiet(void)
{
    app_state_t st = acked_at(5);
    CHECK(feed(&st, 2000, "S blocked=1 count=3") && app_status_mode(&st, 2000) == APP_MODE_QUIET);
    CHECK(feed(&st, 3000, "S blocked=1 count=4") && app_status_mode(&st, 3000) == APP_MODE_BLOCKED);
    st = acked_at(2);
    CHECK(feed(&st, 2000, "S count=0 blocked=1") && app_status_mode(&st, 2000) == APP_MODE_QUIET);
    CHECK(feed(&st, 3000, "S blocked=1 count=1") && app_status_mode(&st, 3000) == APP_MODE_BLOCKED);
}

static void test_r3_19_clear_stale_daemon(void)
{
    app_state_t st = acked_at(5);
    CHECK(feed(&st, 2000, "S blocked=0 count=0") && app_status_mode(&st, 2000) == APP_MODE_IDLE);
    CHECK(feed(&st, 3000, "S blocked=1 count=5") && app_status_mode(&st, 3000) == APP_MODE_BLOCKED);

    st = acked_at(5);
    CHECK(app_status_mode(&st, 31000) == APP_MODE_STALE);
    CHECK(same(app_status_colour(&st, 31000), 12, 12, 12));
    CHECK(feed(&st, 40000, "S blocked=1 count=5") && app_status_mode(&st, 40000) == APP_MODE_QUIET);

    st = acked_at(5);
    CHECK(feed(&st, 2000, "S daemon=0 blocked=1 count=5") && app_status_mode(&st, 2000) == APP_MODE_DAEMON_DOWN);
    CHECK(same(app_status_colour(&st, 2000), 150, 0, 0));
    CHECK(feed(&st, 3000, "S daemon=1 blocked=1 count=5") && app_status_mode(&st, 3000) == APP_MODE_QUIET);
}

static void test_r3_20_ack_format(void)
{
    char buf[32];
    memset(buf, 'z', sizeof buf);
    CHECK(app_ack_format(buf, sizeof buf, 18) == 12 && strcmp(buf, "ACK count=18") == 0);
    CHECK(app_ack_format(buf, sizeof buf, 0) == 11 && strcmp(buf, "ACK count=0") == 0);
    CHECK(app_ack_format(buf, sizeof buf, APP_COUNT_NONE) == 11 && strcmp(buf, "ACK count=0") == 0);
    CHECK(app_ack_format(buf, sizeof buf, 99) == 12 && strcmp(buf, "ACK count=99") == 0);
    memset(buf, 'z', sizeof buf);
    app_ack_format(buf, 5, 18);
    CHECK(memcmp(buf, "ACK ", 4) == 0 && buf[4] == '\0' && buf[5] == 'z'); /* 5 bytes, NUL included */
}

/* Samples every 10 ms over [from, to); `pressed_at(t)` gives the input. Returns the event times. */
static size_t sample(app_button_t *b, uint32_t from, uint32_t to, int (*pressed_at)(uint32_t), uint32_t *events,
                     size_t max)
{
    size_t n = 0;
    for (uint32_t t = from; t < to; t += 10)
        if (app_button_update(b, t, pressed_at(t) != 0) && n < max) events[n++] = t;
    return n;
}

static int released(uint32_t t) { (void)t; return 0; }
static int pressed(uint32_t t) { (void)t; return 1; }
static int bouncy(uint32_t t) { return t != 3010; }
static int one_sample(uint32_t t) { return t == 5000; }

static void test_r3_21_debounce(void)
{
    app_button_t b;
    uint32_t ev[8];
    app_button_init(&b, 0);
    CHECK(sample(&b, 0, 1000, released, ev, 8) == 0);
    CHECK(!b.stable); /* settled released */
    size_t n = sample(&b, 1000, 2000, pressed, ev, 8);
    CHECK(n == 1 && ev[0] == 1030);
    CHECK(sample(&b, 2000, 3000, released, ev, 8) == 0);
    n = sample(&b, 3000, 4000, bouncy, ev, 8);
    CHECK(n == 1 && ev[0] == 3050);
    CHECK(sample(&b, 4000, 5000, released, ev, 8) == 0); /* back to released (no event) */
    CHECK(sample(&b, 5000, 6000, one_sample, ev, 8) == 0);

    app_button_init(&b, 0); /* held through boot */
    CHECK(sample(&b, 0, 5000, pressed, ev, 8) == 0);

    app_button_init(&b, 0xFFFFFF00u); /* wrap */
    CHECK(!app_button_update(&b, 0xFFFFFF00u, false));
    CHECK(!app_button_update(&b, 0xFFFFFF80u, false) && !b.stable);
    CHECK(!app_button_update(&b, 0xFFFFFFF0u, true));
    CHECK(!app_button_update(&b, 0x0000000Du, true));
    CHECK(app_button_update(&b, 0x0000000Eu, true));
    CHECK(!app_button_update(&b, 0x00000100u, true)); /* once per press */
}

static void test_mode_names(void)
{
    CHECK(strcmp(app_mode_name(APP_MODE_STALE), "STALE") == 0);
    CHECK(strcmp(app_mode_name(APP_MODE_DAEMON_DOWN), "DAEMON_DOWN") == 0);
    CHECK(strcmp(app_mode_name(APP_MODE_FAILED), "FAILED") == 0);
    CHECK(strcmp(app_mode_name(APP_MODE_PAUSED), "PAUSED") == 0);
    CHECK(strcmp(app_mode_name(APP_MODE_RUNNING), "RUNNING") == 0);
    CHECK(strcmp(app_mode_name(APP_MODE_IDLE), "IDLE") == 0);
}

int main(void)
{
    RUN(test_19_scale);
    RUN(test_06_parse_full_line);
    RUN(test_07_parse_defaults);
    RUN(test_08_parse_unknown_keys_ignored);
    RUN(test_09_parse_rejects);
    RUN(test_10_accumulator_line_endings_and_chunks);
    RUN(test_11_accumulator_length_limit);
    RUN(test_12_stale_before_any_line);
    RUN(test_13_stale_after_30s);
    RUN(test_14_rejected_line_keeps_timer);
    RUN(test_15_timer_wraps);
    RUN(test_16_priority);
    RUN(test_17_daemon_down_blink);
    RUN(test_18_running_pulse);
    RUN(test_mode_names);
    RUN(test_r2_06_parse_blocked);
    RUN(test_r2_07_blocked_defaults_to_0);
    RUN(test_r2_08_blocked_bad_values_rejected);
    RUN(test_r2_09_unknown_keys_still_ignored);
    RUN(test_r2_10_blocked_priority);
    RUN(test_r2_11_blocked_blink);
    RUN(test_r2_12_mode_names_distinct);
    RUN(test_r3_07_parse_count);
    RUN(test_r3_08_count_defaults_to_none);
    RUN(test_r3_09_count_bad_values_rejected);
    RUN(test_r3_10_longest_line_accepted);
    RUN(test_r3_11_blink_cycle);
    RUN(test_r3_12_blink_edges);
    RUN(test_r3_13_counted_blink_colour);
    RUN(test_r3_14_priority_and_mode_names);
    RUN(test_r3_15_press_acks);
    RUN(test_r3_16_press_ignored_elsewhere);
    RUN(test_r3_17_rearm_on_rise);
    RUN(test_r3_18_falling_count_stays_quiet);
    RUN(test_r3_19_clear_stale_daemon);
    RUN(test_r3_20_ack_format);
    RUN(test_r3_21_debounce);
    printf("%s\n", failures ? "FAILED" : "ok");
    return failures;
}
