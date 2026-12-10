/* audio.c - player task: runs the cart's sound driver and streams 44.1 kHz mono to I2S. */
#include "audio.h"
#include <string.h>
#include "board.h"
#include "driver/i2s_std.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "nsf.h"

static const char *TAG = "audio";

enum { CMD_START, CMD_NEXT, CMD_PREV, CMD_PAUSE, CMD_STOP };
typedef struct { int cmd; } audio_cmd_t;

static i2s_chan_handle_t s_tx;
static QueueHandle_t s_q;
static nsf_player_t s_player;            /* ~12 KB, internal RAM */
static const cartdb_entry_t *s_cart;
static const uint8_t *s_prg;
static size_t s_prg_len;

void audio_init(void)
{
    i2s_chan_config_t cc = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    i2s_std_config_t sc = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
        .gpio_cfg = {.mclk = I2S_GPIO_UNUSED, .bclk = PIN_I2S_BCLK, .ws = PIN_I2S_LRCK,
                     .dout = PIN_I2S_DOUT, .din = I2S_GPIO_UNUSED},
    };
    ESP_ERROR_CHECK(i2s_new_channel(&cc, &s_tx, NULL));
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_tx, &sc));
    ESP_ERROR_CHECK(i2s_channel_enable(s_tx));
    s_q = xQueueCreate(8, sizeof(audio_cmd_t));
}

static void post(int cmd)
{
    audio_cmd_t c = {cmd};
    xQueueSend(s_q, &c, portMAX_DELAY);
}

static int start_track(int idx)
{
    int rc = nsf_start_song(&s_player, s_cart->tracks[idx]);
    ESP_LOGI(TAG, "track %d/%d (song $%02X): %s", idx + 1, s_cart->track_count, s_cart->tracks[idx],
             rc == NSF_OK ? "playing" : "init failed");
    return rc;
}

static void player_task(void *arg)
{
    (void)arg;
    static int16_t buf[256];
    int playing = 0, paused = 0, track = 0;
    uint32_t samples_in_track = 0;

    for (;;) {
        audio_cmd_t c;
        while (xQueueReceive(s_q, &c, playing && !paused ? 0 : portMAX_DELAY) == pdTRUE) {
            switch (c.cmd) {
            case CMD_START:
                if (nsf_open_cart(&s_player, s_prg, s_prg_len, s_cart->init, s_cart->play, s_cart->song_reg,
                                  AUDIO_RATE) == NSF_OK) {
                    track = 0; playing = start_track(track) == NSF_OK; paused = 0; samples_in_track = 0;
                }
                break;
            case CMD_NEXT:
            case CMD_PREV:
                if (!s_cart) break;
                track = (track + (c.cmd == CMD_NEXT ? 1 : s_cart->track_count - 1)) % s_cart->track_count;
                playing = start_track(track) == NSF_OK; samples_in_track = 0;
                break;
            case CMD_PAUSE: paused = !paused; break;
            case CMD_STOP: playing = 0; paused = 0; break;
            }
            if (playing && !paused) break;
        }
        if (!playing || paused) continue;

        nsf_render(&s_player, buf, 256);
        size_t written;
        i2s_channel_write(s_tx, buf, sizeof buf, &written, portMAX_DELAY);
        samples_in_track += 256;

        /* auto-advance on 3 s of silence or the per-cart time limit */
        if ((nsf_silence_seconds(&s_player) > 3.0f && samples_in_track > 5 * AUDIO_RATE) ||
            samples_in_track > (uint32_t)s_cart->max_seconds * AUDIO_RATE) {
            track = (track + 1) % s_cart->track_count;
            playing = start_track(track) == NSF_OK; samples_in_track = 0;
        }
    }
}

int audio_start(const cartdb_entry_t *cart, const uint8_t *prg, size_t prg_len)
{
    static TaskHandle_t task;
    if (!task) xTaskCreatePinnedToCore(player_task, "player", 6144, NULL, 10, &task, 1);
    s_cart = cart; s_prg = prg; s_prg_len = prg_len;
    post(CMD_START);
    return 0;
}

void audio_next(void) { post(CMD_NEXT); }
void audio_prev(void) { post(CMD_PREV); }
void audio_toggle_pause(void) { post(CMD_PAUSE); }
void audio_stop(void) { post(CMD_STOP); }

void audio_beep(int hz, int ms)
{
    static int16_t buf[256];
    int total = AUDIO_RATE * ms / 1000, half = AUDIO_RATE / (2 * hz), n = 0;
    while (n < total) {
        for (int i = 0; i < 256; i++, n++) buf[i] = ((n / half) & 1) ? 6000 : -6000;
        size_t w;
        i2s_channel_write(s_tx, buf, sizeof buf, &w, portMAX_DELAY);
    }
    memset(buf, 0, sizeof buf);
    size_t w;
    i2s_channel_write(s_tx, buf, sizeof buf, &w, portMAX_DELAY);
}
