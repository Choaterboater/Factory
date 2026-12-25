/* factory-status-light
 * Reads status lines from the console UART and shows the factory's state on the onboard RGB LED.
 * main.c only wires hardware to the logic in core/; anything worth testing belongs in core/. */
#include <stdio.h>

#include "button.h"
#include "console_in.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "led.h"
#include "status.h"

static const char *TAG = "status-light";

static void handle_line(app_state_t *state, const char *line, uint32_t now_ms)
{
    app_status_t status;
    if (!app_parse_status(line, &status)) {
        ESP_LOGI(TAG, "bad line");
        return;
    }
    app_status_feed(state, now_ms, status);
    ESP_LOGI(TAG, "ok %s", app_mode_name(app_status_mode(state, now_ms)));
}

/* A debounced BOOT press: acknowledge if BLOCKED, and tell the PC with a bare "ACK count=<n>" line. */
static void handle_press(app_state_t *state, uint32_t now_ms)
{
    if (app_status_press(state, now_ms) != APP_PRESS_ACKED) {
        ESP_LOGI(TAG, "press ignored");
        return;
    }
    char buf[24];
    app_ack_format(buf, sizeof buf, state->status.count);
    printf("%s\n", buf); /* not ESP_LOG: the bridge looks for the line without an "I (...) tag:" prefix */
    fflush(stdout);
    ESP_LOGI(TAG, "ack taken");
}

void app_main(void)
{
    static app_line_t line;
    static app_state_t state;
    static app_button_t button;
    uint8_t bytes[64];

    ESP_LOGI(TAG, "starting; send lines like \"S running=1 paused=0 failed=0 daemon=1 blocked=0 count=0\"");
    ESP_ERROR_CHECK(led_init());
    ESP_ERROR_CHECK(console_in_init());
    ESP_ERROR_CHECK(button_init());
    app_line_init(&line);
    app_state_init(&state);
    app_button_init(&button, (uint32_t)(esp_timer_get_time() / 1000));

    for (;;) {
        uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000);
        size_t n;
        while ((n = console_in_read(bytes, sizeof bytes)) > 0) {
            for (size_t i = 0; i < n; i++) {
                app_line_result_t r = app_line_push(&line, bytes[i]);
                if (r == APP_LINE_READY) handle_line(&state, line.buf, now_ms);
                else if (r == APP_LINE_TOO_LONG) ESP_LOGI(TAG, "bad line");
            }
        }
        if (app_button_update(&button, now_ms, button_pressed())) handle_press(&state, now_ms);
        led_set(app_status_colour(&state, now_ms));
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
