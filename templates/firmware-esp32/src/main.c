/* {{project_title}}
 * main.c only wires hardware to the logic in core/; anything worth testing belongs in core/. */
#include "app_core.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "led.h"

static const char *TAG = "{{project_name}}";

void app_main(void)
{
    const app_rgb_t colour = {0, 40, 12};
    ESP_LOGI(TAG, "starting");
    ESP_ERROR_CHECK(led_init());
    for (;;) {
        uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000);
        led_set(app_scale(colour, app_heartbeat_level(now_ms)));
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
