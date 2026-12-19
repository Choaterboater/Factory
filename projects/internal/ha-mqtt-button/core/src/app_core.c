#include "app_core.h"

/* A triangle pulse of the given width that peaks at `peak` half way through; 0 outside it. */
static uint8_t pulse(uint32_t t, uint32_t start, uint32_t width, uint32_t peak)
{
    if (t < start || t >= start + width) return 0;
    uint32_t x = t - start, half = width / 2;
    uint32_t rise = x <= half ? x : width - x;
    return (uint8_t)(peak * rise / half);
}

uint8_t app_heartbeat_level(uint32_t t_ms)
{
    uint32_t t = t_ms % APP_HEARTBEAT_PERIOD_MS;
    uint8_t first = pulse(t, 0, 150, 255), second = pulse(t, 250, 150, 160);
    return first > second ? first : second;
}

app_rgb_t app_scale(app_rgb_t colour, uint8_t level)
{
    app_rgb_t out = {(uint8_t)(colour.r * level / 255), (uint8_t)(colour.g * level / 255),
                     (uint8_t)(colour.b * level / 255)};
    return out;
}

app_rgb_t app_link_colour(bool wifi_up, bool mqtt_up)
{
    static const app_rgb_t red = {40, 0, 0}, amber = {40, 20, 0}, green = {0, 40, 12};
    if (!wifi_up) return red;
    return mqtt_up ? green : amber;
}
