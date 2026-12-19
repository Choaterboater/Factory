/* PC tests for core/. Each test is named after the SPEC.md acceptance criterion it covers.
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
        app_status_t s = {9, 9, 9, 9};
        CHECK(!parse(bad[i], &s));
        CHECK(is_status(s, 9, 9, 9, 9)); /* untouched */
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
    app_status_t s = {0, 0, 0, 1};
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
    printf("%s\n", failures ? "FAILED" : "ok");
    return failures;
}
