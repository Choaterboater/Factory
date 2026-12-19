/* GPIO side of the NES controller read: the nes_io_t callbacks for core/nes_shift_in on the pins in board.h. */
#pragma once

#include "esp_err.h"
#include "nes_pad.h"

/* Sets up LATCH and CLOCK as outputs (low) and DATA as an input with the pull-up on. */
esp_err_t nes_pad_gpio_init(void);

/* The callbacks that drive the real pins; pass to nes_shift_in(). */
const nes_io_t *nes_pad_gpio_io(void);
