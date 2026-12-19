/* nes-pad-usb: an NES controller on three GPIOs becomes a USB HID gamepad on the S3's native USB port.
 * main.c only wires hardware to the logic in core/; anything worth testing belongs in core/. */
#include <stdatomic.h>

#include "app_core.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "led.h"
#include "nes_pad.h"
#include "nes_pad_gpio.h"
#include "usb_hid.h"

static const char *TAG = "nes-pad-usb";

#define PAD_TASK_PRIORITY 6 /* above the TinyUSB task (5): the read must not slip */
#define PAD_TASK_CORE 0     /* esp_tinyusb runs its task on core 1; keep the 200 us bit-bang off that core */
#define LED_TASK_PRIORITY 1
#define LED_TASK_CORE 1
#define LED_PERIOD_MS 10

static atomic_int s_presence = NES_PAD_NONE; /* written by the pad task, read by the LED task */

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* Every FreeRTOS tick (1 ms): read the pad, step the pipeline, send the report if it changed. */
static void pad_task(void *arg)
{
    (void)arg;
    const nes_io_t *io = nes_pad_gpio_io();
    nes_pad_t pad;
    nes_rate_t rate;
    nes_pad_init(&pad);
    nes_rate_init(&rate, now_ms());

    TickType_t last_wake = xTaskGetTickCount();
    for (;;) {
        xTaskDelayUntil(&last_wake, 1);
        if (usb_hid_take_mounted()) nes_pad_init(&pad); /* fresh state on every mount */

        const uint16_t raw = nes_shift_in(io);
        const uint32_t now = now_ms();
        uint8_t report[NES_HID_REPORT_LEN];
        nes_rate_add_read(&rate);
        const bool changed = nes_pad_step(&pad, raw, now, report);
        usb_hid_set_current(report);
        /* A report the stack did not take is not marked sent, so the next tick tries again. */
        if (changed && usb_hid_send(report)) {
            nes_pad_sent(&pad, report);
            nes_rate_add_report(&rate);
        }
        atomic_store(&s_presence, (int)nes_pad_presence(&pad));

        uint32_t reads, reports;
        if (nes_rate_tick(&rate, now, &reads, &reports)) {
            ESP_LOGI(TAG, "reads=%lu reports=%lu pad=%s", (unsigned long)reads, (unsigned long)reports,
                     nes_presence_name(nes_pad_presence(&pad)));
        }
    }
}

/* Status LED, kept out of the 1 kHz path: steady red with no pad, green heartbeat with one. */
static void led_task(void *arg)
{
    (void)arg;
    for (;;) {
        const nes_presence_t presence = (nes_presence_t)atomic_load(&s_presence);
        led_set(app_status_colour(presence, now_ms()));
        vTaskDelay(pdMS_TO_TICKS(LED_PERIOD_MS));
    }
}

void app_main(void)
{
    ESP_LOGI(TAG, "starting: gamepad on the USB port, log on UART");
    ESP_ERROR_CHECK(led_init());
    ESP_ERROR_CHECK(nes_pad_gpio_init());
    ESP_ERROR_CHECK(usb_hid_init());
    xTaskCreatePinnedToCore(pad_task, "nes_pad", 4096, NULL, PAD_TASK_PRIORITY, NULL, PAD_TASK_CORE);
    xTaskCreatePinnedToCore(led_task, "led", 3072, NULL, LED_TASK_PRIORITY, NULL, LED_TASK_CORE);
}
