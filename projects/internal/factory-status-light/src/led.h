/* Onboard WS2812 RGB LED on BOARD_RGB_LED_GPIO. */
#pragma once

#include "app_core.h"
#include "esp_err.h"

esp_err_t led_init(void);
esp_err_t led_set(app_rgb_t colour);
