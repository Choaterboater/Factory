/* Board-independent logic. No ESP-IDF headers here: this code also builds and runs on the PC (host/). */
#pragma once

#include <stdint.h>

typedef struct {
    uint8_t r, g, b;
} app_rgb_t;

/* colour dimmed to level/255. */
app_rgb_t app_scale(app_rgb_t colour, uint8_t level);
