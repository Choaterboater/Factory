/* The ESP32-S3's internal (die) temperature sensor, measuring range -10..80 degC. */
#pragma once

#include "esp_err.h"

esp_err_t tsens_init(void);
esp_err_t tsens_read(float *celsius);
