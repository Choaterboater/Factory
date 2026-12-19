#include "nes_pad_gpio.h"

#include "board.h"
#include "driver/gpio.h"
#include "esp_rom_sys.h"

static void set_latch(void *ctx, int level)
{
    (void)ctx;
    gpio_set_level(BOARD_NES_LATCH_GPIO, level ? 1 : 0);
}

static void set_clock(void *ctx, int level)
{
    (void)ctx;
    gpio_set_level(BOARD_NES_CLOCK_GPIO, level ? 1 : 0);
}

static int read_data(void *ctx)
{
    (void)ctx;
    return gpio_get_level(BOARD_NES_DATA_GPIO);
}

static void delay_us(void *ctx, uint32_t us)
{
    (void)ctx;
    esp_rom_delay_us(us);
}

static const nes_io_t s_io = {set_latch, set_clock, read_data, delay_us, NULL};

esp_err_t nes_pad_gpio_init(void)
{
    const gpio_config_t out = {
        .pin_bit_mask = (1ULL << BOARD_NES_LATCH_GPIO) | (1ULL << BOARD_NES_CLOCK_GPIO),
        .mode = GPIO_MODE_OUTPUT,
        .pull_up_en = GPIO_PULLUP_DISABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    const gpio_config_t in = {
        .pin_bit_mask = 1ULL << BOARD_NES_DATA_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    esp_err_t err = gpio_set_level(BOARD_NES_LATCH_GPIO, 0);
    if (err == ESP_OK) err = gpio_set_level(BOARD_NES_CLOCK_GPIO, 0);
    if (err == ESP_OK) err = gpio_config(&out);
    if (err == ESP_OK) err = gpio_config(&in);
    return err;
}

const nes_io_t *nes_pad_gpio_io(void)
{
    return &s_io;
}
