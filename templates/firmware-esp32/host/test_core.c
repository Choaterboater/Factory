/* PC tests for core/. Each CHECK that fails prints its line; the exit code is the failure count. */
#include <stdio.h>

#include "app_core.h"

static int failures;

#define CHECK(cond) \
    do { \
        if (!(cond)) { \
            printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            failures++; \
        } \
    } while (0)

static void test_heartbeat(void)
{
    CHECK(app_heartbeat_level(0) == 0);
    CHECK(app_heartbeat_level(75) == 255);   /* peak of the strong beat */
    CHECK(app_heartbeat_level(200) == 0);    /* gap between the beats */
    CHECK(app_heartbeat_level(325) == 160);  /* peak of the soft beat */
    CHECK(app_heartbeat_level(700) == 0);    /* rest */
    CHECK(app_heartbeat_level(1075) == 255); /* repeats every period */
    for (uint32_t t = 1; t <= 75; t++) CHECK(app_heartbeat_level(t) >= app_heartbeat_level(t - 1));
}

static void test_scale(void)
{
    app_rgb_t c = {255, 100, 0}, off = app_scale(c, 0), full = app_scale(c, 255), half = app_scale(c, 128);
    CHECK(off.r == 0 && off.g == 0 && off.b == 0);
    CHECK(full.r == 255 && full.g == 100 && full.b == 0);
    CHECK(half.r == 128 && half.g == 50 && half.b == 0);
}

int main(void)
{
    test_heartbeat();
    test_scale();
    printf("%s\n", failures ? "FAILED" : "ok");
    return failures;
}
