#include "console_in.h"

#include "board.h"
#include "driver/uart.h"

#define CONSOLE_RX_BUF 512 /* a status line is at most 66 bytes and arrives every 2 s */

esp_err_t console_in_init(void)
{
    const uart_config_t cfg = {
        .baud_rate = BOARD_CONSOLE_UART_BAUD,
        .data_bits = UART_DATA_8_BITS,
        .parity = UART_PARITY_DISABLE,
        .stop_bits = UART_STOP_BITS_1,
        .flow_ctrl = UART_HW_FLOWCTRL_DISABLE,
        .source_clk = UART_SCLK_DEFAULT,
    };
    /* No TX buffer: log output still goes out through the console's own blocking writes. */
    esp_err_t err = uart_driver_install(BOARD_CONSOLE_UART_NUM, CONSOLE_RX_BUF, 0, 0, NULL, 0);
    if (err == ESP_OK) err = uart_param_config(BOARD_CONSOLE_UART_NUM, &cfg);
    if (err == ESP_OK)
        err = uart_set_pin(BOARD_CONSOLE_UART_NUM, BOARD_CONSOLE_UART_TX_GPIO, BOARD_CONSOLE_UART_RX_GPIO,
                           UART_PIN_NO_CHANGE, UART_PIN_NO_CHANGE);
    return err;
}

size_t console_in_read(uint8_t *buf, size_t max)
{
    int n = uart_read_bytes(BOARD_CONSOLE_UART_NUM, buf, (uint32_t)max, 0);
    return n > 0 ? (size_t)n : 0;
}
