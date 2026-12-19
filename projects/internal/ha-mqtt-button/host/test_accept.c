/* Sentinel's independent acceptance tests for core/ha_mqtt.c, core/ha_timing.c and app_link_colour.
 * Written from SPEC.md, not from the builder's tests. The two discovery configs are read straight out of
 * SPEC.md (argv[1]) so no hand-escaped copy of the JSON can hide a mistake. Each check names the SPEC
 * acceptance criterion it covers; the exit code is the number of failed checks. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "app_core.h"
#include "ha_mqtt.h"
#include "ha_timing.h"

static int failures, checks;

#define CHECK(crit, cond)                                                                \
    do {                                                                                 \
        checks++;                                                                        \
        if (!(cond)) {                                                                   \
            printf("  FAIL [c%d] %s:%d: %s\n", crit, __FILE__, __LINE__, #cond);         \
            failures++;                                                                  \
        }                                                                                \
    } while (0)

static const uint8_t MAC[6] = {0x24, 0x6F, 0x28, 0xAB, 0xCD, 0xEF};

static char spec_event[1024], spec_temp[1024];

/* Finds the first line of SPEC.md that starts with `start` and copies it (no CR/LF) into out. */
static int spec_line(const char *path, const char *start, char *out, size_t cap)
{
    FILE *f = fopen(path, "rb");
    char line[2048];
    if (!f) return -1;
    while (fgets(line, sizeof line, f)) {
        if (strncmp(line, start, strlen(start)) == 0) {
            line[strcspn(line, "\r\n")] = 0;
            if (strlen(line) >= cap) break;
            strcpy(out, line);
            fclose(f);
            return 0;
        }
    }
    fclose(f);
    return -1;
}

static ha_ids_t ids_ha(void)
{
    ha_ids_t ids;
    if (ha_ids_init(&ids, MAC, "homeassistant") != 0) {
        printf("  ha_ids_init failed\n");
        exit(99);
    }
    return ids;
}

/* --- builders under test, all through one signature so every len can be swept --- */
typedef int (*builder)(const ha_ids_t *ids, int arg, char *buf, size_t len);
static int b_topic(const ha_ids_t *i, int k, char *b, size_t l) { return ha_topic(i, (ha_topic_t)k, b, l); }
static int b_event(const ha_ids_t *i, int a, char *b, size_t l) { (void)a; return ha_config_event(i, "0.1.0", b, l); }
static int b_tcfg(const ha_ids_t *i, int a, char *b, size_t l) { (void)a; return ha_config_temperature(i, "0.1.0", b, l); }
static int b_fmt(const ha_ids_t *i, int d, char *b, size_t l) { (void)i; return ha_format_temp(d, b, l); }

/* Criterion 13, stronger: every len from 0 to strlen+2. Short lens return -1; long enough lens return
 * strlen and match; nothing at or after buf[len] is ever touched. */
static void sweep(builder f, const ha_ids_t *ids, int arg, const char *expected)
{
    static unsigned char buf[2048];
    size_t n = strlen(expected);
    for (size_t len = 0; len <= n + 2; len++) {
        memset(buf, 0xA5, sizeof buf);
        int r = f(ids, arg, (char *)buf, len);
        int bad_tail = 0;
        for (size_t j = len; j < n + 8; j++) bad_tail |= buf[j] != 0xA5;
        CHECK(13, bad_tail == 0);
        if (len <= n) CHECK(13, r == -1);
        else {
            CHECK(13, r == (int)n);
            CHECK(13, memcmp(buf, expected, n + 1) == 0);
        }
    }
}

static const char *const TOPICS[6] = {
    "habutton_246f28abcdef/availability",
    "habutton_246f28abcdef/button/event",
    "habutton_246f28abcdef/temperature/state",
    "homeassistant/event/habutton_246f28abcdef/button/config",
    "homeassistant/sensor/habutton_246f28abcdef/temperature/config",
    "homeassistant/status",
};

static void ids_and_topics(void)
{
    ha_ids_t ids = ids_ha();
    char buf[256];
    /* 9 */
    for (int k = 0; k < 6; k++) {
        int r = ha_topic(&ids, (ha_topic_t)k, buf, sizeof buf);
        CHECK(9, r == (int)strlen(TOPICS[k]) && strcmp(buf, TOPICS[k]) == 0);
        if (strcmp(buf, TOPICS[k]) != 0) printf("    got \"%s\" want \"%s\"\n", buf, TOPICS[k]);
    }
    CHECK(9, strcmp(ids.node_id, "habutton_246f28abcdef") == 0);
    /* 10 */
    const uint8_t mac0[6] = {0x00, 0x01, 0x02, 0x0A, 0xB0, 0xFF};
    ha_ids_t z;
    CHECK(10, ha_ids_init(&z, mac0, "homeassistant") == 0);
    CHECK(10, ha_topic(&z, HA_TOPIC_AVAILABILITY, buf, sizeof buf) > 0 &&
                  strcmp(buf, "habutton_0001020ab0ff/availability") == 0);
    /* 11 */
    ha_ids_t h;
    CHECK(11, ha_ids_init(&h, MAC, "ha") == 0);
    CHECK(11, ha_topic(&h, HA_TOPIC_EVENT_CONFIG, buf, sizeof buf) == 44 &&
                  strcmp(buf, "ha/event/habutton_246f28abcdef/button/config") == 0);
    CHECK(11, ha_topic(&h, HA_TOPIC_TEMP_CONFIG, buf, sizeof buf) > 0 &&
                  strcmp(buf, "ha/sensor/habutton_246f28abcdef/temperature/config") == 0);
    CHECK(11, ha_topic(&h, HA_TOPIC_HA_STATUS, buf, sizeof buf) == 9 && strcmp(buf, "ha/status") == 0);
    /* state topics do not carry the prefix */
    CHECK(11, ha_topic(&h, HA_TOPIC_TEMP_STATE, buf, sizeof buf) > 0 &&
                  strcmp(buf, "habutton_246f28abcdef/temperature/state") == 0);
    /* 12 */
    char p32[33], p33[34];
    memset(p32, 'Q', 32), p32[32] = 0;
    memset(p33, 'Q', 33), p33[33] = 0;
    ha_ids_t v;
    CHECK(12, ha_ids_init(&v, MAC, "") != 0);
    CHECK(12, ha_ids_init(&v, MAC, p33) != 0);
    CHECK(12, ha_ids_init(&v, MAC, "home assistant") != 0);
    CHECK(12, ha_ids_init(&v, MAC, "home+assistant") != 0); /* MQTT wildcard */
    CHECK(12, ha_ids_init(&v, MAC, "home#") != 0);
    CHECK(12, ha_ids_init(&v, MAC, "a/b") != 0);
    CHECK(12, ha_ids_init(&v, MAC, "caf\xC3\xA9") != 0); /* non-ASCII */
    CHECK(12, ha_ids_init(&v, MAC, p32) == 0);
    CHECK(12, ha_topic(&v, HA_TOPIC_HA_STATUS, buf, sizeof buf) == 39);
    CHECK(12, ha_ids_init(&v, MAC, "a") == 0);
    CHECK(12, ha_ids_init(&v, MAC, "Az09_-") == 0);
    /* 13 */
    for (int k = 0; k < 6; k++) sweep(b_topic, &ids, k, TOPICS[k]);
    sweep(b_event, &ids, 0, spec_event);
    sweep(b_tcfg, &ids, 0, spec_temp);
    sweep(b_fmt, &ids, 213, "21.3");
    sweep(b_fmt, &ids, -5, "-0.5");
    sweep(b_fmt, &ids, 0, "0.0");
    sweep(b_fmt, &ids, -100, "-10.0");
}

static void payloads(void)
{
    ha_ids_t ids = ids_ha();
    char buf[1024];
    /* 14 */
    int r = ha_config_event(&ids, "0.1.0", buf, sizeof buf);
    CHECK(14, r == (int)strlen(spec_event) && strcmp(buf, spec_event) == 0);
    if (strcmp(buf, spec_event) != 0) printf("    got  %s\n    want %s\n", buf, spec_event);
    /* sw_version really is the argument, not a constant */
    CHECK(14, ha_config_event(&ids, "9.9.9", buf, sizeof buf) > 0 && strstr(buf, "\"sw_version\":\"9.9.9\"") != NULL);
    /* 15 */
    r = ha_config_temperature(&ids, "0.1.0", buf, sizeof buf);
    CHECK(15, r == (int)strlen(spec_temp) && strcmp(buf, spec_temp) == 0);
    if (strcmp(buf, spec_temp) != 0) printf("    got  %s\n    want %s\n", buf, spec_temp);
    CHECK(15, strstr(buf, "\xC2\xB0\x43") != NULL);
    CHECK(15, strstr(spec_temp, "\xC2\xB0\x43") != NULL); /* SPEC.md itself was read as UTF-8 */
    /* 16 */
    CHECK(16, strcmp(HA_EVENT_PRESS_PAYLOAD, "{\"event_type\":\"press\"}") == 0);
    /* 17: 32-char prefix, every topic fits HA_TOPIC_MAX, both configs fit HA_PAYLOAD_MAX */
    const int payload_max = HA_PAYLOAD_MAX, topic_max = HA_TOPIC_MAX;
    CHECK(17, payload_max <= 768 && topic_max <= 128);
    char p32[33];
    memset(p32, '-', 32), p32[32] = 0;
    ha_ids_t big;
    CHECK(17, ha_ids_init(&big, MAC, p32) == 0);
    for (int k = 0; k < 6; k++) CHECK(17, ha_topic(&big, (ha_topic_t)k, buf, HA_TOPIC_MAX) > 0);
    CHECK(17, ha_config_event(&big, HA_SW_VERSION, buf, HA_PAYLOAD_MAX) > 0);
    CHECK(17, ha_config_temperature(&big, HA_SW_VERSION, buf, HA_PAYLOAD_MAX) > 0);
    CHECK(17, strcmp(HA_SW_VERSION, "0.1.0") == 0);
}

static void ha_online(void)
{
    ha_ids_t ids = ids_ha();
    /* 18: heap copies of exactly the stated length, so a read past the end is a real overrun, plus
     * buffers with trailing garbage */
    char *t = malloc(20), *d = malloc(6);
    memcpy(t, "homeassistant/status", 20);
    memcpy(d, "online", 6);
    CHECK(18, ha_is_ha_online(&ids, t, 20, d, 6));
    CHECK(18, ha_is_ha_online(&ids, "homeassistant/status/extra", 20, "online-ish", 6));
    free(t), free(d);
    /* 19 */
    const char *st = "homeassistant/status";
    CHECK(19, !ha_is_ha_online(&ids, st, 20, "offline", 7));
    CHECK(19, !ha_is_ha_online(&ids, st, 20, "online", 5));
    CHECK(19, !ha_is_ha_online(&ids, st, 20, "online!", 7));
    CHECK(19, !ha_is_ha_online(&ids, "homeassistant/statusx", 21, "online", 6));
    CHECK(19, !ha_is_ha_online(&ids, "homeassistant/statu", 19, "online", 6));
    CHECK(19, !ha_is_ha_online(&ids, "ha/status", 9, "online", 6));
    CHECK(19, !ha_is_ha_online(&ids, st, 20, "ONLINE", 6));
    CHECK(19, !ha_is_ha_online(&ids, st, 20, "", 0));
    CHECK(19, !ha_is_ha_online(&ids, "", 0, "online", 6));
    CHECK(19, !ha_is_ha_online(&ids, "homeassistant_status", 20, "online", 6));
    /* other prefix: matches its own status topic only */
    ha_ids_t h;
    ha_ids_init(&h, MAC, "ha");
    CHECK(19, ha_is_ha_online(&h, "ha/status", 9, "online", 6));
    CHECK(19, !ha_is_ha_online(&h, st, 20, "online", 6));
}

/* --- debounce --- */

/* Reference model: the SPEC feature 4 rule, written independently. */
typedef struct {
    bool stable, cand;
    uint32_t since;
} ref_t;
static bool ref_update(ref_t *r, uint32_t now, bool raw)
{
    if (raw != r->cand) {
        r->cand = raw;
        r->since = now;
        return false;
    }
    if (r->cand != r->stable && (uint32_t)(now - r->since) >= 30u) {
        r->stable = r->cand;
        return r->stable;
    }
    return false;
}

/* Feeds raw(t) every 10 ms over [from, to]; returns the count of trues and stores their times. */
static int feed(btn_t *b, uint32_t from, uint32_t to, bool (*raw)(uint32_t), uint32_t *at, int cap)
{
    int n = 0;
    for (uint32_t t = from; t <= to; t += 10)
        if (btn_update(b, t, raw(t))) {
            if (n < cap) at[n] = t;
            n++;
        }
    return n;
}
static bool r20(uint32_t t) { return t >= 100; }
static bool r21(uint32_t t) { return t == 100 || t >= 120; }
static bool r22(uint32_t t) { return t == 100 || t == 110; }
static bool r23(uint32_t t) { return (t >= 100 && t <= 490) || t >= 800; }
static bool r24(uint32_t t) { (void)t; return true; }

static uint32_t rs = 0xC0FFEEu; /* xorshift32, fixed seed: repeatable */
static uint32_t rnd(void)
{
    rs ^= rs << 13, rs ^= rs >> 17, rs ^= rs << 5;
    return rs;
}

static void debounce(void)
{
    btn_t b;
    uint32_t at[8];
    /* 20: samples from t=0, which is what "btn_init(0, released)" then sampling every 10 ms means */
    btn_init(&b, 0, false);
    int n = feed(&b, 0, 90, r20, at, 8);
    CHECK(20, n == 0);
    CHECK(20, !btn_update(&b, 100, true));
    CHECK(20, !btn_update(&b, 110, true));
    CHECK(20, !btn_update(&b, 120, true));
    CHECK(20, btn_update(&b, 130, true));
    CHECK(20, feed(&b, 140, 5000, r20, at, 8) == 0);
    /* 21 */
    btn_init(&b, 0, false);
    n = feed(&b, 0, 2000, r21, at, 8);
    CHECK(21, n == 1 && at[0] == 150);
    /* 22 */
    btn_init(&b, 0, false);
    CHECK(22, feed(&b, 0, 1000, r22, at, 8) == 0);
    /* 23 */
    btn_init(&b, 0, false);
    n = feed(&b, 0, 3000, r23, at, 8);
    CHECK(23, n == 2 && at[0] == 130 && at[1] == 830);
    /* 24 */
    btn_init(&b, 0, true);
    CHECK(24, feed(&b, 0, 1000, r24, at, 8) == 0);
    /* 24b: held at boot, released, pressed again -> exactly one press */
    btn_init(&b, 0, true);
    for (uint32_t t = 10; t <= 200; t += 10) CHECK(24, !btn_update(&b, t, true));
    for (uint32_t t = 210; t <= 400; t += 10) CHECK(24, !btn_update(&b, t, false));
    n = 0;
    for (uint32_t t = 410; t <= 800; t += 10) n += btn_update(&b, t, true);
    CHECK(24, n == 1);
    /* 25 */
    btn_init(&b, 4294967270u, false);
    CHECK(25, !btn_update(&b, 4294967280u, true));
    CHECK(25, !btn_update(&b, 4294967290u, true));
    CHECK(25, !btn_update(&b, 4u, true));
    CHECK(25, btn_update(&b, 14u, true));
    CHECK(25, !btn_update(&b, 24u, true));

    /* 26: 10 000 seeded random sequences, 10 ms steps, start time anywhere (wrap included).
     * Invariants from SPEC after every step, plus lock-step equality with the reference model. */
    long trues = 0, bad_last4 = 0, bad_gap = 0, bad_stable = 0, bad_ref = 0;
    for (int s = 0; s < 10000; s++) {
        uint32_t t = rnd();
        bool raw = rnd() & 1;
        uint32_t p = 1 + rnd() % 10;
        bool hist[4] = {raw, raw, raw, raw}; /* hist[0] = newest */
        int run_rel = raw ? 0 : 4, run_press = raw ? 4 : 0; /* init sample counts as held */
        bool gap_seen = true;
        btn_init(&b, t, raw);
        ref_t r = {raw, raw, t};
        for (int i = 0; i < 400; i++) {
            t += 10;
            if (rnd() % p == 0) raw = !raw;
            memmove(hist + 1, hist, 3 * sizeof hist[0]);
            hist[0] = raw;
            run_press = raw ? run_press + 1 : 0;
            run_rel = raw ? 0 : run_rel + 1;
            if (run_rel >= 4) gap_seen = true;
            bool got = btn_update(&b, t, raw), want = ref_update(&r, t, raw);
            if (got != want) bad_ref++;
            if (got) {
                trues++;
                if (!(hist[0] && hist[1] && hist[2] && hist[3])) bad_last4++;
                if (!gap_seen) bad_gap++;
                gap_seen = false;
            }
            if (run_press >= 4 && !b.stable) bad_stable++;
        }
    }
    printf("  c26: 10000 sequences, %ld presses, ref mismatches %ld\n", trues, bad_ref);
    CHECK(26, trues > 10000);
    CHECK(26, bad_last4 == 0);
    CHECK(26, bad_gap == 0);
    CHECK(26, bad_stable == 0);
    CHECK(26, bad_ref == 0);

    /* Rule check with irregular sample gaps (0..60 ms, including repeated timestamps) against the
     * reference: the core must implement the stated rule, not just the 10 ms case. */
    long bad_irregular = 0;
    for (int s = 0; s < 2000; s++) {
        uint32_t t = rnd();
        bool raw = rnd() & 1;
        btn_init(&b, t, raw);
        ref_t r = {raw, raw, t};
        for (int i = 0; i < 300; i++) {
            t += rnd() % 61;
            if (rnd() % 4 == 0) raw = !raw;
            if (btn_update(&b, t, raw) != ref_update(&r, t, raw)) bad_irregular++;
        }
    }
    CHECK(26, bad_irregular == 0);
}

/* --- temperature --- */
static void temperature(void)
{
    /* 27 */
    CHECK(27, ha_round_deci(21.26f) == 213);
    CHECK(27, ha_round_deci(-3.04f) == -30);
    CHECK(27, ha_round_deci(-0.04f) == 0);
    CHECK(27, ha_round_deci(-0.06f) == -1);
    CHECK(27, ha_round_deci(80.0f) == 800);
    CHECK(27, ha_round_deci(-10.0f) == -100);
    /* exact binary halves: half away from zero */
    CHECK(27, ha_round_deci(0.25f) == 3);
    CHECK(27, ha_round_deci(-0.25f) == -3);
    CHECK(27, ha_round_deci(1.75f) == 18);
    CHECK(27, ha_round_deci(-1.75f) == -18);
    CHECK(27, ha_round_deci(0.0f) == 0);
    CHECK(27, ha_round_deci(-0.0f) == 0);
    /* 28 */
    static const struct {
        int32_t d;
        const char *s;
    } c[] = {{213, "21.3"}, {-30, "-3.0"}, {-5, "-0.5"}, {0, "0.0"}, {1234, "123.4"}, {-100, "-10.0"},
             {5, "0.5"},    {-1, "-0.1"},  {10, "1.0"},  {-9, "-0.9"}, {800, "80.0"}};
    char buf[32];
    for (size_t i = 0; i < sizeof c / sizeof c[0]; i++) {
        int r = ha_format_temp(c[i].d, buf, sizeof buf);
        CHECK(28, r == (int)strlen(c[i].s) && strcmp(buf, c[i].s) == 0);
    }
    /* never "-0.0" for anything that rounds to zero */
    for (float x = -0.049f; x < 0.05f; x += 0.001f) {
        ha_format_temp(ha_round_deci(x), buf, sizeof buf);
        CHECK(28, strcmp(buf, "0.0") == 0);
    }
    /* sweep against a reference formatter over the whole sensor range and beyond */
    long bad = 0;
    for (int32_t d = -2000; d <= 2000; d++) {
        char want[32];
        int32_t m = d < 0 ? -d : d;
        snprintf(want, sizeof want, "%s%d.%d", d < 0 ? "-" : "", (int)(m / 10), (int)(m % 10));
        if (ha_format_temp(d, buf, sizeof buf) != (int)strlen(want) || strcmp(buf, want) != 0) bad++;
    }
    CHECK(28, bad == 0);
    CHECK(28, ha_format_temp(INT32_MIN, buf, sizeof buf) == 12 && strcmp(buf, "-214748364.8") == 0);
    /* 29 */
    ha_period_t p;
    ha_period_init(&p, 0);
    CHECK(29, !ha_period_due(&p, 0));
    CHECK(29, !ha_period_due(&p, 29999));
    CHECK(29, ha_period_due(&p, 30000));
    ha_period_done(&p, 30000);
    CHECK(29, !ha_period_due(&p, 59999));
    CHECK(29, ha_period_due(&p, 60000));
    /* 30 */
    ha_period_init(&p, 0);
    CHECK(30, ha_period_due(&p, 30000));
    CHECK(30, ha_period_due(&p, 30010));
    CHECK(30, ha_period_due(&p, 31000));
    ha_period_done(&p, 31000);
    CHECK(30, !ha_period_due(&p, 60999));
    CHECK(30, ha_period_due(&p, 61000));
    /* 31 */
    ha_period_init(&p, 4294967000u);
    CHECK(31, !ha_period_due(&p, 29703u));
    CHECK(31, ha_period_due(&p, 29704u));
    CHECK(31, !ha_period_due(&p, 4294967295u));
}

static void link_colour(void)
{
    app_rgb_t c;
    c = app_link_colour(false, false);
    CHECK(32, c.r == 40 && c.g == 0 && c.b == 0);
    c = app_link_colour(false, true);
    CHECK(32, c.r == 40 && c.g == 0 && c.b == 0);
    c = app_link_colour(true, false);
    CHECK(32, c.r == 40 && c.g == 20 && c.b == 0);
    c = app_link_colour(true, true);
    CHECK(32, c.r == 0 && c.g == 40 && c.b == 12);
}

int main(int argc, char **argv)
{
    const char *spec = argc > 1 ? argv[1] : "../SPEC.md";
    if (spec_line(spec, "{\"name\":\"Button\"", spec_event, sizeof spec_event) != 0 ||
        spec_line(spec, "{\"name\":\"Chip temperature\"", spec_temp, sizeof spec_temp) != 0) {
        printf("could not read the discovery configs from %s\n", spec);
        return 99;
    }
    ids_and_topics();
    payloads();
    ha_online();
    debounce();
    temperature();
    link_colour();
    printf("%d checks, %d failed: %s\n", checks, failures, failures ? "FAILED" : "ok");
    return failures;
}
