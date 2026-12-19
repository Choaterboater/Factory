/* PC tests for core/ha_mqtt.c and core/ha_timing.c. One named test per SPEC acceptance criterion (9-31);
 * each prints PASS or FAIL, and the exit code is the number of failed checks. */
#include <stdio.h>
#include <string.h>

#include "ha_mqtt.h"
#include "ha_timing.h"

static int failures;

#define CHECK(cond) \
    do { \
        if (!(cond)) { \
            printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            failures++; \
        } \
    } while (0)

#define RUN(test) \
    do { \
        int before = failures; \
        test(); \
        printf("%s %s\n", failures == before ? "PASS" : "FAIL", #test); \
    } while (0)

static const uint8_t MAC[6] = {0x24, 0x6F, 0x28, 0xAB, 0xCD, 0xEF};

#define NODE "habutton_246f28abcdef"
#define DEVICE_JSON \
    "\"device\":{\"identifiers\":[\"" NODE "\"],\"name\":\"ESP32-S3 Button\",\"manufacturer\":\"Espressif\"," \
    "\"model\":\"ESP32-S3-DevKitC-1\",\"sw_version\":\"0.1.0\"}"

static const char EVENT_CONFIG[] =
    "{\"name\":\"Button\",\"unique_id\":\"" NODE "_button\",\"device_class\":\"button\",\"event_types\":[\"press\"],"
    "\"state_topic\":\"" NODE "/button/event\",\"availability_topic\":\"" NODE "/availability\"," DEVICE_JSON "}";

static const char TEMP_CONFIG[] =
    "{\"name\":\"Chip temperature\",\"unique_id\":\"" NODE "_temperature\",\"device_class\":\"temperature\","
    "\"state_class\":\"measurement\",\"unit_of_measurement\":\"\xC2\xB0" "C\",\"suggested_display_precision\":1,"
    "\"entity_category\":\"diagnostic\",\"state_topic\":\"" NODE "/temperature/state\","
    "\"availability_topic\":\"" NODE "/availability\"," DEVICE_JSON "}";

static const char *const TOPICS[] = {
    NODE "/availability",
    NODE "/button/event",
    NODE "/temperature/state",
    "homeassistant/event/" NODE "/button/config",
    "homeassistant/sensor/" NODE "/temperature/config",
    "homeassistant/status",
};

static ha_ids_t ids_default(void)
{
    ha_ids_t ids;
    CHECK(ha_ids_init(&ids, MAC, "homeassistant") == 0);
    return ids;
}

static void test_09_topics(void)
{
    ha_ids_t ids = ids_default();
    char buf[HA_TOPIC_MAX];
    for (int k = HA_TOPIC_AVAILABILITY; k <= HA_TOPIC_HA_STATUS; k++) {
        int n = ha_topic(&ids, (ha_topic_t)k, buf, sizeof buf);
        CHECK(strcmp(buf, TOPICS[k]) == 0);
        CHECK(n == (int)strlen(TOPICS[k]));
    }
}

static void test_10_node_id_leading_zeros(void)
{
    const uint8_t mac[6] = {0x00, 0x01, 0x02, 0x0A, 0xB0, 0xFF};
    ha_ids_t ids;
    CHECK(ha_ids_init(&ids, mac, "homeassistant") == 0);
    CHECK(strcmp(ids.node_id, "habutton_0001020ab0ff") == 0);
}

static void test_11_custom_prefix(void)
{
    ha_ids_t ids;
    char buf[HA_TOPIC_MAX];
    CHECK(ha_ids_init(&ids, MAC, "ha") == 0);
    CHECK(ha_topic(&ids, HA_TOPIC_EVENT_CONFIG, buf, sizeof buf) > 0);
    CHECK(strcmp(buf, "ha/event/" NODE "/button/config") == 0);
    CHECK(ha_topic(&ids, HA_TOPIC_HA_STATUS, buf, sizeof buf) == 9);
    CHECK(strcmp(buf, "ha/status") == 0);
}

static void test_12_prefix_validation(void)
{
    ha_ids_t ids;
    char p32[33], p33[34];
    memset(p32, 'a', 32), p32[32] = 0;
    memset(p33, 'a', 33), p33[33] = 0;
    CHECK(ha_ids_init(&ids, MAC, "") == -1);
    CHECK(ha_ids_init(&ids, MAC, p33) == -1);
    CHECK(ha_ids_init(&ids, MAC, "home assistant") == -1);
    CHECK(ha_ids_init(&ids, MAC, "home/assistant") == -1);
    CHECK(ha_ids_init(&ids, MAC, NULL) == -1);
    CHECK(ha_ids_init(&ids, MAC, p32) == 0);
    CHECK(strcmp(ids.prefix, p32) == 0);
    CHECK(ha_ids_init(&ids, MAC, "Home_Assistant-2") == 0);
}

/* Runs one builder twice: len = strlen(expected) must fail, len + 1 must fit; canary at buf[len] kept. */
typedef int (*build_fn)(const ha_ids_t *ids, int arg, char *buf, size_t len);

static void check_limits(build_fn f, const ha_ids_t *ids, int arg, const char *expected)
{
    static char buf[HA_PAYLOAD_MAX + 2];
    size_t n = strlen(expected);
    memset(buf, '#', sizeof buf);
    CHECK(f(ids, arg, buf, n) == -1);
    CHECK(buf[n] == '#');
    memset(buf, '#', sizeof buf);
    CHECK(f(ids, arg, buf, n + 1) == (int)n);
    CHECK(memcmp(buf, expected, n + 1) == 0);
    CHECK(buf[n + 1] == '#');
}

static int b_topic(const ha_ids_t *ids, int k, char *buf, size_t len) { return ha_topic(ids, (ha_topic_t)k, buf, len); }
static int b_event(const ha_ids_t *ids, int a, char *buf, size_t len) { (void)a; return ha_config_event(ids, "0.1.0", buf, len); }
static int b_temp_cfg(const ha_ids_t *ids, int a, char *buf, size_t len) { (void)a; return ha_config_temperature(ids, "0.1.0", buf, len); }
static int b_format(const ha_ids_t *ids, int deci, char *buf, size_t len) { (void)ids; return ha_format_temp(deci, buf, len); }

static void test_13_buffer_limits(void)
{
    ha_ids_t ids = ids_default();
    for (int k = HA_TOPIC_AVAILABILITY; k <= HA_TOPIC_HA_STATUS; k++) check_limits(b_topic, &ids, k, TOPICS[k]);
    check_limits(b_event, &ids, 0, EVENT_CONFIG);
    check_limits(b_temp_cfg, &ids, 0, TEMP_CONFIG);
    check_limits(b_format, &ids, 213, "21.3");
    check_limits(b_format, &ids, -5, "-0.5");
    check_limits(b_format, &ids, -100, "-10.0");
    char one[1] = {'#'};
    CHECK(ha_format_temp(0, one, 0) == -1 && one[0] == '#'); /* len 0 touches nothing */
}

static void test_14_event_config(void)
{
    ha_ids_t ids = ids_default();
    char buf[HA_PAYLOAD_MAX];
    CHECK(ha_config_event(&ids, "0.1.0", buf, sizeof buf) == (int)strlen(EVENT_CONFIG));
    CHECK(strcmp(buf, EVENT_CONFIG) == 0);
}

static void test_15_temperature_config(void)
{
    ha_ids_t ids = ids_default();
    char buf[HA_PAYLOAD_MAX];
    CHECK(ha_config_temperature(&ids, "0.1.0", buf, sizeof buf) == (int)strlen(TEMP_CONFIG));
    CHECK(strcmp(buf, TEMP_CONFIG) == 0);
    CHECK(strstr(buf, "\xC2\xB0\x43") != NULL);
    CHECK(strstr(buf, "\"unit_of_measurement\":\"\xC2\xB0" "C\"") != NULL);
}

static void test_16_press_payload(void)
{
    CHECK(strcmp(HA_EVENT_PRESS_PAYLOAD, "{\"event_type\":\"press\"}") == 0);
}

static void test_17_max_sizes(void)
{
    ha_ids_t ids;
    char p32[33], buf[HA_PAYLOAD_MAX];
    memset(p32, 'z', 32), p32[32] = 0;
    const int payload_max = HA_PAYLOAD_MAX, topic_max = HA_TOPIC_MAX;
    CHECK(payload_max <= 768 && topic_max <= 128);
    CHECK(ha_ids_init(&ids, MAC, p32) == 0);
    for (int k = HA_TOPIC_AVAILABILITY; k <= HA_TOPIC_HA_STATUS; k++)
        CHECK(ha_topic(&ids, (ha_topic_t)k, buf, HA_TOPIC_MAX) > 0);
    CHECK(ha_config_event(&ids, HA_SW_VERSION, buf, HA_PAYLOAD_MAX) > 0);
    CHECK(ha_config_temperature(&ids, HA_SW_VERSION, buf, HA_PAYLOAD_MAX) > 0);
}

static void test_18_ha_online_match(void)
{
    ha_ids_t ids = ids_default();
    const char topic[] = "homeassistant/statusGARBAGE", data[] = "onlineXYZ";
    char t[20], d[6]; /* exact-size copies with no NUL anywhere */
    memcpy(t, topic, 20), memcpy(d, data, 6);
    CHECK(ha_is_ha_online(&ids, t, 20, d, 6));
    CHECK(ha_is_ha_online(&ids, topic, 20, data, 6));
}

static void test_19_ha_online_reject(void)
{
    ha_ids_t ids = ids_default();
    const char *t = "homeassistant/status";
    CHECK(!ha_is_ha_online(&ids, t, 20, "offline", 7));
    CHECK(!ha_is_ha_online(&ids, t, 20, "online", 5));
    CHECK(!ha_is_ha_online(&ids, t, 20, "online!", 7));
    CHECK(!ha_is_ha_online(&ids, "homeassistant/statusx", 21, "online", 6));
    CHECK(!ha_is_ha_online(&ids, "homeassistant/statu", 19, "online", 6));
    CHECK(!ha_is_ha_online(&ids, "ha/status", 9, "online", 6));
    CHECK(!ha_is_ha_online(&ids, t, -1, "online", 6));
}

/* Feeds raw = pressed(t) every 10 ms from `from` to `to`; returns how many trues, and records the first two. */
static int run_button(btn_t *b, uint32_t from, uint32_t to, int (*pressed)(uint32_t), uint32_t *at, int at_n)
{
    int count = 0;
    for (uint32_t t = from; t <= to; t += 10) {
        if (btn_update(b, t, pressed(t) != 0)) {
            if (count < at_n) at[count] = t;
            count++;
        }
    }
    return count;
}

static int raw20(uint32_t t) { return t >= 100; }
static int raw21(uint32_t t) { return t == 100 || t >= 120; }
static int raw22(uint32_t t) { return t == 100 || t == 110; }
static int raw23(uint32_t t) { return (t >= 100 && t <= 490) || t >= 800; }
static int always(uint32_t t) { (void)t; return 1; }

static void test_20_press_and_hold(void)
{
    btn_t b;
    btn_init(&b, 0, false);
    CHECK(!btn_update(&b, 100, true));
    CHECK(!btn_update(&b, 110, true));
    CHECK(!btn_update(&b, 120, true));
    CHECK(btn_update(&b, 130, true));
    uint32_t at[2];
    CHECK(run_button(&b, 140, 5000, raw20, at, 2) == 0);
}

static void test_21_bounce(void)
{
    btn_t b;
    uint32_t at[2] = {0, 0};
    btn_init(&b, 0, false);
    CHECK(run_button(&b, 10, 1000, raw21, at, 2) == 1);
    CHECK(at[0] == 150);
}

static void test_22_glitch(void)
{
    btn_t b;
    uint32_t at[2];
    btn_init(&b, 0, false);
    CHECK(run_button(&b, 10, 1000, raw22, at, 2) == 0);
}

static void test_23_release_and_press_again(void)
{
    btn_t b;
    uint32_t at[2] = {0, 0};
    btn_init(&b, 0, false);
    CHECK(run_button(&b, 10, 2000, raw23, at, 2) == 2);
    CHECK(at[0] == 130 && at[1] == 830);
}

static void test_24_held_at_boot(void)
{
    btn_t b;
    uint32_t at[2];
    btn_init(&b, 0, true);
    CHECK(run_button(&b, 10, 1000, always, at, 2) == 0);
}

static void test_25_wraparound(void)
{
    btn_t b;
    btn_init(&b, 4294967270u, false);
    CHECK(!btn_update(&b, 4294967280u, true));
    CHECK(!btn_update(&b, 4294967290u, true));
    CHECK(!btn_update(&b, 4u, true));
    CHECK(btn_update(&b, 14u, true));
}

/* xorshift32: fixed seed, so every run sees the same sequences. */
static uint32_t rng = 0x12345678u;
static uint32_t next_rand(void)
{
    rng ^= rng << 13, rng ^= rng >> 17, rng ^= rng << 5;
    return rng;
}

static void test_26_randomised(void)
{
    enum { SEQS = 10000, STEPS = 300 };
    int bad_true = 0, bad_gap = 0, bad_stable = 0, presses = 0;
    for (int s = 0; s < SEQS; s++) {
        btn_t b;
        uint32_t t = next_rand(); /* any start time, including near the wrap */
        bool raw = (next_rand() & 1) != 0;
        uint32_t flip = 1 + next_rand() % 8; /* 1/flip chance to change each sample: bouncy to calm */
        int pressed_run = 0, released_run = 0;
        bool released_gap = true; /* a run of >= 4 released samples seen since the last true */
        btn_init(&b, t, raw);
        pressed_run = raw ? 1 : 0, released_run = raw ? 0 : 1;
        for (int i = 0; i < STEPS; i++) {
            t += 10;
            if (next_rand() % flip == 0) raw = !raw;
            if (raw) pressed_run++, released_run = 0;
            else released_run++, pressed_run = 0;
            if (released_run >= 4) released_gap = true;
            bool hit = btn_update(&b, t, raw);
            if (hit) {
                presses++;
                if (pressed_run < 4) bad_true++;
                if (!released_gap) bad_gap++;
                released_gap = false;
            }
            if (pressed_run >= 4 && !b.stable) bad_stable++;
        }
    }
    printf("  randomised: %d sequences, %d presses\n", SEQS, presses);
    CHECK(presses > 1000); /* the generator really exercised presses */
    CHECK(bad_true == 0);
    CHECK(bad_gap == 0);
    CHECK(bad_stable == 0);
}

static void test_27_round_deci(void)
{
    CHECK(ha_round_deci(21.26f) == 213);
    CHECK(ha_round_deci(-3.04f) == -30);
    CHECK(ha_round_deci(-0.04f) == 0);
    CHECK(ha_round_deci(-0.06f) == -1);
    CHECK(ha_round_deci(80.0f) == 800);
    CHECK(ha_round_deci(-10.0f) == -100);
}

static void test_28_format_temp(void)
{
    static const struct {
        int32_t deci;
        const char *text;
    } cases[] = {{213, "21.3"}, {-30, "-3.0"}, {-5, "-0.5"}, {0, "0.0"}, {1234, "123.4"}, {-100, "-10.0"}, {5, "0.5"}};
    char buf[16];
    for (size_t i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        CHECK(ha_format_temp(cases[i].deci, buf, sizeof buf) == (int)strlen(cases[i].text));
        CHECK(strcmp(buf, cases[i].text) == 0);
    }
    CHECK(ha_format_temp(ha_round_deci(-0.04f), buf, sizeof buf) == 3 && strcmp(buf, "0.0") == 0);
}

static void test_29_period(void)
{
    ha_period_t p;
    ha_period_init(&p, 0);
    CHECK(!ha_period_due(&p, 29999));
    CHECK(ha_period_due(&p, 30000));
    ha_period_done(&p, 30000);
    CHECK(!ha_period_due(&p, 59999));
    CHECK(ha_period_due(&p, 60000));
}

static void test_30_refused_publish_retries(void)
{
    ha_period_t p;
    ha_period_init(&p, 0);
    CHECK(ha_period_due(&p, 30000));
    CHECK(ha_period_due(&p, 30010));
    CHECK(ha_period_due(&p, 31000));
    ha_period_done(&p, 31000);
    CHECK(!ha_period_due(&p, 60999));
    CHECK(ha_period_due(&p, 61000));
}

static void test_31_period_wraparound(void)
{
    ha_period_t p;
    ha_period_init(&p, 4294967000u);
    CHECK(!ha_period_due(&p, 29703u));
    CHECK(ha_period_due(&p, 29704u));
}

int main(void)
{
    RUN(test_09_topics);
    RUN(test_10_node_id_leading_zeros);
    RUN(test_11_custom_prefix);
    RUN(test_12_prefix_validation);
    RUN(test_13_buffer_limits);
    RUN(test_14_event_config);
    RUN(test_15_temperature_config);
    RUN(test_16_press_payload);
    RUN(test_17_max_sizes);
    RUN(test_18_ha_online_match);
    RUN(test_19_ha_online_reject);
    RUN(test_20_press_and_hold);
    RUN(test_21_bounce);
    RUN(test_22_glitch);
    RUN(test_23_release_and_press_again);
    RUN(test_24_held_at_boot);
    RUN(test_25_wraparound);
    RUN(test_26_randomised);
    RUN(test_27_round_deci);
    RUN(test_28_format_temp);
    RUN(test_29_period);
    RUN(test_30_refused_publish_retries);
    RUN(test_31_period_wraparound);
    printf("%s\n", failures ? "FAILED" : "ok");
    return failures;
}
