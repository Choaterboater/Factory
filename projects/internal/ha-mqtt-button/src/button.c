#include "button.h"

#include "board.h"
#include "driver/gpio.h"

esp_err_t button_init(void)
{
    const gpio_config_t cfg = {
        .pin_bit_mask = 1ULL << BOARD_BOOT_BUTTON_GPIO,
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    return gpio_config(&cfg);
}

bool button_raw_pressed(void)
{
    return gpio_get_level(BOARD_BOOT_BUTTON_GPIO) == 0; /* active low */
}
