/* Non-blocking byte input from the console UART (BOARD_CONSOLE_UART_NUM). ESP_LOG output keeps working. */
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

esp_err_t console_in_init(void);
/* Copies up to max waiting bytes into buf and returns how many; returns 0 at once if none are waiting. */
size_t console_in_read(uint8_t *buf, size_t max);
