/* Board-independent logic. No ESP-IDF headers here: this code also builds and runs on the PC (host/). */
#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    uint8_t r, g, b;
} app_rgb_t;

#define APP_HEARTBEAT_PERIOD_MS 1000u

/* Brightness (0..255) of a two-pulse heartbeat at time t_ms: a strong beat, a softer one, then rest. */
uint8_t app_heartbeat_level(uint32_t t_ms);

/* colour dimmed to level/255. */
app_rgb_t app_scale(app_rgb_t colour, uint8_t level);

/* Status colour for the heartbeat: red with no Wi-Fi, amber with Wi-Fi but no MQTT, green with both. */
app_rgb_t app_link_colour(bool wifi_up, bool mqtt_up);
