/* main.c - NES Cart Jukebox: insert cart -> read PRG -> identify -> play its soundtrack. */
#include <stdio.h>
#include "audio.h"
#include "board.h"
#include "buttons.h"
#include "cartbus.h"
#include "cartdb.h"
#include "cartdump.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "jukebox";

#define PRG_MAX 0x8000 /* MVP: NROM only */

static void wait_insert(void)
{
    while (!cartbus_inserted()) vTaskDelay(pdMS_TO_TICKS(50));
    vTaskDelay(pdMS_TO_TICKS(300)); /* fully seated */
}

void app_main(void)
{
    uint8_t *prg = heap_caps_malloc(PRG_MAX, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    cartbus_init();
    buttons_init();
    audio_init();
    ESP_LOGI(TAG, "NES Cart Jukebox ready, %u cart(s) in database", g_cartdb_count);

    for (;;) {
        ESP_LOGI(TAG, "waiting for cartridge");
        wait_insert();
        cartbus_power(1);
        cart_bus_t bus = cartbus_get();
        long n = cart_dump_prg(&bus, 0, 0, prg, PRG_MAX);
        uint32_t crc = n > 0 ? crc32_buf(prg, (size_t)n) : 0;
        uint32_t fp = cart_fingerprint(&bus);
        const cartdb_entry_t *cart = n > 0 ? cartdb_find(crc) : NULL;
        ESP_LOGI(TAG, "PRG %ld bytes crc32=%08lX fingerprint=%08lX -> %s", n, (unsigned long)crc,
                 (unsigned long)fp, cart ? cart->title : "UNKNOWN");

        if (!cart || (size_t)n != cart->prg_size) {
            /* unknown cart: two low beeps; it needs a carts.json entry (see docs/DISCOVERY.md) */
            cartbus_power(0);
            audio_beep(220, 150); vTaskDelay(pdMS_TO_TICKS(100)); audio_beep(165, 300);
            while (cartbus_inserted()) vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        /* PRG is in RAM now; the cart can be powered down while we play from the copy */
        cartbus_power(0);
        audio_start(cart, prg, (size_t)n);

        while (cartbus_inserted()) {
            switch (buttons_poll()) {
            case BTN_NEXT: audio_next(); break;
            case BTN_PREV: audio_prev(); break;
            case BTN_PLAY: audio_toggle_pause(); break;
            default: break;
            }
            vTaskDelay(pdMS_TO_TICKS(10));
        }
        ESP_LOGI(TAG, "cartridge removed");
        audio_stop();
    }
}
