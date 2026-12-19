#include "app_core.h"

app_rgb_t app_scale(app_rgb_t colour, uint8_t level)
{
    app_rgb_t out = {(uint8_t)(colour.r * level / 255), (uint8_t)(colour.g * level / 255),
                     (uint8_t)(colour.b * level / 255)};
    return out;
}
