/* cartbus.c - drive the NES cartridge CPU bus from the ESP32-S3.
 *
 * Read cycle ($8000-$FFFF): latch A0-A14 into the 595s, R/W=1, raise M2, pull /ROMSEL low,
 * wait for the mask ROM (<=250 ns, we give 1 us), sample D0-D7, release.
 * Write cycle (mapper registers): same, with the 8T245 turned toward the cart and R/W=0.
 * $6000-$7FFF (PRG RAM) accesses keep /ROMSEL high, as on a real console.
 */
#include "cartbus.h"
#include "board.h"
#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "esp_rom_sys.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/gpio_reg.h"
#include "hal/gpio_ll.h"

static spi_device_handle_t s_spi;
static int s_dir_out = -1;

static void out_pin(int pin, int level)
{
    gpio_reset_pin(pin);
    gpio_set_direction(pin, GPIO_MODE_OUTPUT);
    gpio_set_level(pin, level);
}

void cartbus_init(void)
{
    spi_bus_config_t bus = {
        .mosi_io_num = PIN_ADDR_MOSI, .miso_io_num = -1, .sclk_io_num = PIN_ADDR_SCK,
        .quadwp_io_num = -1, .quadhd_io_num = -1, .max_transfer_sz = 4,
    };
    spi_device_interface_config_t dev = {
        .clock_speed_hz = 10 * 1000 * 1000, .mode = 0, .spics_io_num = -1, .queue_size = 1,
    };
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_DISABLED));
    ESP_ERROR_CHECK(spi_bus_add_device(SPI2_HOST, &dev, &s_spi));

    out_pin(PIN_ADDR_LATCH, 0);
    out_pin(PIN_ROMSEL_N, 1);
    out_pin(PIN_M2, 0);
    out_pin(PIN_RW, 1);
    out_pin(PIN_BUS_DIR, 0);
    out_pin(PIN_CART_PWR, 0);
    for (int i = 0; i < 8; i++) {
        gpio_reset_pin(PIN_D0 + i);
        gpio_set_direction(PIN_D0 + i, GPIO_MODE_INPUT);
    }
    gpio_reset_pin(PIN_CART_DETECT);
    gpio_set_direction(PIN_CART_DETECT, GPIO_MODE_INPUT);
    gpio_set_pull_mode(PIN_CART_DETECT, GPIO_PULLUP_ONLY);
    s_dir_out = 0;
}

void cartbus_power(int on)
{
    if (!on) {
        gpio_set_level(PIN_ROMSEL_N, 1);
        gpio_set_level(PIN_M2, 0);
    }
    gpio_set_level(PIN_CART_PWR, on ? 1 : 0);
    if (on) vTaskDelay(pdMS_TO_TICKS(50)); /* let the cart's supply and mapper settle */
}

int cartbus_inserted(void) { return gpio_get_level(PIN_CART_DETECT) == 0; }

static void set_addr(uint16_t a)
{
    spi_transaction_t t = {.length = 16, .flags = SPI_TRANS_USE_TXDATA};
    t.tx_data[0] = (uint8_t)(a >> 8); /* first byte ends up in the far 595 (A8-A14) */
    t.tx_data[1] = (uint8_t)a;
    spi_device_polling_transmit(s_spi, &t);
    gpio_set_level(PIN_ADDR_LATCH, 1);
    gpio_set_level(PIN_ADDR_LATCH, 0);
}

static void data_dir(int out)
{
    if (out == s_dir_out) return;
    if (out) {
        gpio_set_level(PIN_BUS_DIR, 1);
        for (int i = 0; i < 8; i++) gpio_set_direction(PIN_D0 + i, GPIO_MODE_OUTPUT);
    } else {
        for (int i = 0; i < 8; i++) gpio_set_direction(PIN_D0 + i, GPIO_MODE_INPUT);
        gpio_set_level(PIN_BUS_DIR, 0);
    }
    s_dir_out = out;
}

static uint8_t bus_read(void *ctx, uint16_t addr)
{
    (void)ctx;
    data_dir(0);
    set_addr(addr & 0x7FFF);
    gpio_set_level(PIN_RW, 1);
    gpio_set_level(PIN_M2, 1);
    if (addr & 0x8000) gpio_set_level(PIN_ROMSEL_N, 0);
    esp_rom_delay_us(1);
    uint8_t v = (uint8_t)((REG_READ(GPIO_IN_REG) >> PIN_DATA_SHIFT) & 0xFF);
    gpio_set_level(PIN_ROMSEL_N, 1);
    gpio_set_level(PIN_M2, 0);
    return v;
}

static void bus_write(void *ctx, uint16_t addr, uint8_t v)
{
    (void)ctx;
    set_addr(addr & 0x7FFF);
    data_dir(1);
    for (int i = 0; i < 8; i++) gpio_set_level(PIN_D0 + i, (v >> i) & 1);
    gpio_set_level(PIN_RW, 0);
    gpio_set_level(PIN_M2, 1);
    if (addr & 0x8000) gpio_set_level(PIN_ROMSEL_N, 0);
    esp_rom_delay_us(1);
    gpio_set_level(PIN_ROMSEL_N, 1);
    gpio_set_level(PIN_M2, 0);
    gpio_set_level(PIN_RW, 1);
    data_dir(0);
}

cart_bus_t cartbus_get(void)
{
    cart_bus_t b = {.ctx = NULL, .prg_read = bus_read, .prg_write = bus_write};
    return b;
}
