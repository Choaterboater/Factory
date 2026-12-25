/* The devkit's BOOT button on BOARD_BOOT_BUTTON_GPIO: active low, internal pull-up. Debounce is in core/
 * (app_button_update); this file only reads the raw level. */
#pragma once

#include <stdbool.h>

#include "esp_err.h"

esp_err_t button_init(void);
/* Raw level: true while the button is held down. */
bool button_pressed(void);
