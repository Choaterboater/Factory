#include "led.h"

#include "board.h"
#include "driver/rmt_tx.h"

/* WS2812 bit timing at 10 MHz (0.1 us per tick): a 0 is 0.3 us high + 0.9 us low, a 1 is the reverse. */
#define LED_RESOLUTION_HZ 10000000

static rmt_channel_handle_t s_chan;
static rmt_encoder_handle_t s_enc;

esp_err_t led_init(void)
{
    rmt_tx_channel_config_t chan = {
        .gpio_num = BOARD_RGB_LED_GPIO,
        .clk_src = RMT_CLK_SRC_DEFAULT,
        .resolution_hz = LED_RESOLUTION_HZ,
        .mem_block_symbols = 64,
        .trans_queue_depth = 4,
    };
    rmt_bytes_encoder_config_t bytes = {
        .bit0 = {.level0 = 1, .duration0 = 3, .level1 = 0, .duration1 = 9},
        .bit1 = {.level0 = 1, .duration0 = 9, .level1 = 0, .duration1 = 3},
        .flags.msb_first = 1,
    };
    esp_err_t err = rmt_new_tx_channel(&chan, &s_chan);
    if (err == ESP_OK) err = rmt_new_bytes_encoder(&bytes, &s_enc);
    if (err == ESP_OK) err = rmt_enable(s_chan);
    return err;
}

esp_err_t led_set(app_rgb_t colour)
{
    const uint8_t grb[3] = {colour.g, colour.r, colour.b}; /* WS2812 wants green first */
    const rmt_transmit_config_t tx = {.loop_count = 0};
    esp_err_t err = rmt_transmit(s_chan, s_enc, grb, sizeof grb, &tx);
    if (err == ESP_OK) err = rmt_tx_wait_all_done(s_chan, 100);
    return err;
}
