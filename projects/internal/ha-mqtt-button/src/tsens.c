#include "tsens.h"

#include "driver/temperature_sensor.h"

static temperature_sensor_handle_t s_tsens;

esp_err_t tsens_init(void)
{
    const temperature_sensor_config_t cfg = TEMPERATURE_SENSOR_CONFIG_DEFAULT(-10, 80);
    esp_err_t err = temperature_sensor_install(&cfg, &s_tsens);
    if (err == ESP_OK) err = temperature_sensor_enable(s_tsens);
    return err;
}

esp_err_t tsens_read(float *celsius)
{
    return temperature_sensor_get_celsius(s_tsens, celsius);
}
