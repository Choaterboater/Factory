#include "buttons.h"
#include "board.h"
#include "driver/gpio.h"

static const int k_pins[3] = {PIN_BTN_PREV, PIN_BTN_PLAY, PIN_BTN_NEXT};
static uint8_t s_hist[3], s_down[3];

void buttons_init(void)
{
    for (int i = 0; i < 3; i++) {
        gpio_reset_pin(k_pins[i]);
        gpio_set_direction(k_pins[i], GPIO_MODE_INPUT);
        gpio_set_pull_mode(k_pins[i], GPIO_PULLUP_ONLY);
    }
}

int buttons_poll(void)
{
    int ev = BTN_NONE;
    for (int i = 0; i < 3; i++) {
        s_hist[i] = (uint8_t)((s_hist[i] << 1) | (gpio_get_level(k_pins[i]) == 0));
        if (s_hist[i] == 0xFF && !s_down[i]) { s_down[i] = 1; if (!ev) ev = BTN_PREV + i; }
        else if (s_hist[i] == 0x00) s_down[i] = 0;
    }
    return ev;
}
