/* Onboard BOOT button on BOARD_BOOT_BUTTON_GPIO: raw level only; debounce lives in core/ha_timing.c. */
#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t button_init(void);
bool button_raw_pressed(void);
