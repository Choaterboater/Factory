/* selftest_main.c - board bring-up self-test for the NES Cart Jukebox (pio run -e selftest).
 *
 * Turns the hardware/WIRING.md "Bring-up checklist" into code. Each bus line, the level shifters,
 * cart power, cart detect, buttons and audio get their own row, and a PASS/FAIL table is printed
 * over serial, so a wiring fault shows up as one failed row instead of "no sound".
 * Automatic rows need no operator. Manual rows ask a yes/no question: answer with PLAY = yes,
 * NEXT = no, or type y / n / s(kip) on the serial monitor (115200 baud).
 * Reuses src/board.h, cartbus.c, audio.c, buttons.c and the core dumper unchanged. */
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "audio.h"
#include "board.h"
#include "buttons.h"
#include "cartbus.h"
#include "cartdb.h"
#include "cartdump.h"
#include "driver/gpio.h"
#include "esp_heap_caps.h"
#include "esp_rom_sys.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "soc/gpio_reg.h"

enum { PASS, FAIL, SKIP, INFO };
static const char *k_st[] = {"PASS", "FAIL", "SKIP", "INFO"};
typedef struct { const char *name; int st; char note[72]; } row_t;
static row_t s_rows[32];
static int s_nrows;

static void row(const char *name, int st, const char *fmt, ...)
{
    if (s_nrows >= 32) return;
    row_t *r = &s_rows[s_nrows++];
    r->name = name;
    r->st = st;
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(r->note, sizeof r->note, fmt, ap);
    va_end(ap);
    printf("  -> [%s] %-22s %s\n", k_st[st], name, r->note);
}

static void ms(int n) { vTaskDelay(pdMS_TO_TICKS(n)); }

/* Serial key, non-blocking (the default IDF UART VFS read returns EOF when the FIFO is empty). */
static int key(void)
{
    int c = getchar();
    return c == EOF ? 0 : c;
}

/* Ask a yes/no question. Returns PASS (yes), FAIL (no) or SKIP (s / 60 s timeout). */
static int ask(const char *q)
{
    printf("\n?? %s  [PLAY/y = yes, NEXT/n = no, s = skip]\n", q);
    while (buttons_poll() != BTN_NONE) ms(10); /* drain */
    for (int t = 0; t < 6000; t++) {
        int b = buttons_poll(), k = key();
        if (b == BTN_PLAY || k == 'y' || k == 'Y') return PASS;
        if (b == BTN_NEXT || k == 'n' || k == 'N') return FAIL;
        if (k == 's' || k == 'S') return SKIP;
        ms(10);
    }
    return SKIP;
}

/* ---- 1. ESP-side data pins D0-D7: walking ones with readback, before cartbus_init owns them ---- */
static void test_data_pins_esp_side(void)
{
    gpio_reset_pin(PIN_BUS_DIR);
    gpio_set_direction(PIN_BUS_DIR, GPIO_MODE_OUTPUT);
    gpio_set_level(PIN_BUS_DIR, 1); /* 8T245 A side = inputs, so only the ESP drives GPIO4-11 */
    for (int i = 0; i < 8; i++) {
        gpio_reset_pin(PIN_D0 + i);
        gpio_set_direction(PIN_D0 + i, GPIO_MODE_INPUT_OUTPUT);
    }
    int bad = 0;
    char note[72] = "";
    for (int p = 0; p < 18 && !bad; p++) {
        /* patterns: walking 1 (0..7), walking 0 (8..15), all 0, all 1 */
        uint8_t v = p < 8 ? (uint8_t)(1u << p) : p < 16 ? (uint8_t)~(1u << (p - 8)) : p == 16 ? 0x00 : 0xFF;
        for (int i = 0; i < 8; i++) gpio_set_level(PIN_D0 + i, (v >> i) & 1);
        esp_rom_delay_us(5);
        uint8_t got = (uint8_t)((REG_READ(GPIO_IN_REG) >> PIN_DATA_SHIFT) & 0xFF);
        if (got != v) {
            bad = 1;
            snprintf(note, sizeof note, "wrote %02X read %02X: GPIO%d-%d short/bridge", v, got, PIN_D0,
                     PIN_D0 + 7);
        }
    }
    row("D0-D7 ESP-side pins", bad ? FAIL : PASS, "%s", bad ? note : "no shorts between GPIO4-11");
    /* cartbus_init() resets these pins to inputs and DIR to 0 */
}

/* ---- 2. buttons: press each when asked; catches stuck, swapped or open buttons ---- */
static void test_buttons(void)
{
    static const char *names[] = {"", "PREV", "PLAY", "NEXT"};
    static const char *rows_[] = {"", "Button PREV (GPIO1)", "Button PLAY (GPIO2)", "Button NEXT (GPIO42)"};
    static const int pins[] = {0, PIN_BTN_PREV, PIN_BTN_PLAY, PIN_BTN_NEXT};
    for (int b = BTN_PREV; b <= BTN_NEXT; b++) {
        if (gpio_get_level(pins[b]) == 0) {
            row(rows_[b], FAIL, "reads pressed at rest: shorted to GND?");
            continue;
        }
        printf("\n>> press %s (15 s, or type s to skip)\n", names[b]);
        int st = SKIP, got = BTN_NONE;
        for (int t = 0; t < 1500 && st == SKIP; t++) {
            got = buttons_poll();
            if (got == b) st = PASS;
            else if (got != BTN_NONE) st = FAIL;
            else if (key() == 's') break;
            ms(10);
        }
        if (st == FAIL) row(rows_[b], FAIL, "got %s instead: buttons swapped?", names[got]);
        else row(rows_[b], st, st == PASS ? "ok" : "no press seen: open wire or not pressed");
    }
}

/* ---- 3. audio: I2S -> MAX98357A -> speaker ---- */
static void test_audio(void)
{
    audio_beep(440, 200);
    ms(100);
    audio_beep(660, 200);
    ms(100);
    audio_beep(880, 300);
    int st = ask("Did you hear three rising beeps from the speaker?");
    row("Audio I2S/amp/speaker", st, st == FAIL ? "check BCLK38/LRC39/DIN40, amp VIN+GND, SD pin" : "");
}

/* ---- 4. cart detect (no cart) + cart power switch (checklist step 1) ---- */
static void test_detect_and_power(void)
{
    if (cartbus_inserted() && ask("Cart detect reads INSERTED. Remove the cart now, then answer yes.") != SKIP) ms(300);
    row("Cart detect, empty", cartbus_inserted() ? FAIL : PASS,
        cartbus_inserted() ? "GPIO47 low with no cart: switch shorted?" : "GPIO47 high");

    cartbus_power(0);
    int st = ask("Cart power OFF: does slot pin 36 (+5V_CART) measure ~0 V?");
    row("Cart power off (GPIO21=0)", st, st == FAIL ? "MOSFET leaks or gate not pulled up to 5 V" : "");
    cartbus_power(1);
    st = ask("Cart power ON: does slot pin 36 (+5V_CART) measure 4.75-5.25 V?");
    row("Cart power on (GPIO21=1)", st, st == FAIL ? "check NPN/AO3401 wiring and 1k base resistor" : "");
}

/* ---- 5. address + control lines on a logic analyser, no cart (checklist step 2) ---- */
static void test_address_lines(const cart_bus_t *bus)
{
    printf("\n>> Probe the empty slot: A0..A14 = pins 13..2, 39, 40, 41; M2 = 38; /ROMSEL = 50.\n"
           "   Phase 1 (8 s): address counter $8000-$FFFF, one read each. A0 toggles fastest and each\n"
           "   next line at half the rate; M2 pulses high and /ROMSEL low on every read; 0/5 V swing.\n");
    int64_t end = (int64_t)xTaskGetTickCount() + pdMS_TO_TICKS(8000);
    for (uint32_t a = 0; (int64_t)xTaskGetTickCount() < end; a++) {
        bus->prg_read(bus->ctx, (uint16_t)(0x8000 | (a & 0x7FFF)));
        if ((a & 0x3FF) == 0) vTaskDelay(1); /* keep the idle task / watchdog happy */
    }
    printf("   Phase 2: walking one, each line held high ~1.5 s (multimeter friendly).\n");
    for (int k = 0; k < 15; k++) {
        bus->prg_read(bus->ctx, (uint16_t)(0x8000 | (1u << k))); /* address stays latched in the 595s */
        printf("   A%-2d high (slot pin %d), others low\n", k, k < 12 ? 13 - k : 39 + (k - 12));
        ms(1500);
    }
    int st = ask("Did A0-A14 each swing 0/5 V in order, with M2 and /ROMSEL pulsing in phase 1?");
    row("Address A0-A14, M2, /ROMSEL", st, st == FAIL ? "check 595 chain (SER12/SCK13/RCLK14) and 74AHCT125" : "");
}

/* ---- 6. cart read: stability, data bits, address bits, vectors, CRC (checklist step 3-4) ---- */
static void test_cart(const cart_bus_t *bus, uint8_t *a, uint8_t *b)
{
    printf("\n>> Insert an NROM cart (Excitebike, Balloon Fight, Ice Climber, Donkey Kong...). 60 s.\n");
    cartbus_power(0);
    int t;
    for (t = 0; t < 600 && !cartbus_inserted(); t++) {
        if (key() == 's') break;
        ms(100);
    }
    if (!cartbus_inserted()) {
        row("Cart detect, inserted", SKIP, "no cart seen: cart tests skipped");
        return;
    }
    row("Cart detect, inserted", PASS, "GPIO47 low");
    ms(300);
    cartbus_power(1);

    for (int i = 0; i < 0x8000; i++) a[i] = bus->prg_read(bus->ctx, (uint16_t)(0x8000 + i));
    for (int i = 0; i < 0x8000; i++) b[i] = bus->prg_read(bus->ctx, (uint16_t)(0x8000 + i));
    int diff = 0, first = -1;
    for (int i = 0; i < 0x8000; i++) {
        if (a[i] != b[i]) {
            diff++;
            if (first < 0) first = i;
        }
    }
    if (diff) row("Read stability", FAIL, "%d bytes differ (first $%04X): timing or loose contact", diff, 0x8000 + first);
    else row("Read stability", PASS, "2 passes of 32 KiB identical");

    uint8_t or_ = 0, and_ = 0xFF;
    for (int i = 0; i < 0x8000; i++) {
        or_ |= a[i];
        and_ &= a[i];
    }
    int stuck = 0;
    char note[72] = "";
    for (int k = 0; k < 8; k++) {
        if (!((or_ >> k) & 1) || ((and_ >> k) & 1)) {
            if (!stuck) snprintf(note, sizeof note, "D%d stuck at %d", k, (and_ >> k) & 1);
            stuck++;
        }
    }
    if (stuck == 8) snprintf(note, sizeof note, "all bytes $%02X: no response (power, /ROMSEL, DIR?)", a[0]);
    row("Data D0-D7 toggle", stuck ? FAIL : PASS, "%s", stuck ? note : "every bit seen 0 and 1");

    int bridged = 0;
    for (int i = 0; i < 8 && !stuck; i++) {
        for (int j = i + 1; j < 8 && !bridged; j++) {
            int same = 1;
            for (int n = 0; n < 0x8000 && same; n++) same = ((a[n] >> i) & 1) == ((a[n] >> j) & 1);
            if (same) {
                bridged = 1;
                row("Data D0-D7 bridges", FAIL, "D%d and D%d always equal: bridged?", i, j);
            }
        }
    }
    if (!stuck && !bridged) row("Data D0-D7 bridges", PASS, "no two bits always equal");

    int open_bits = 0;
    char an[72] = "";
    for (int k = 0; k < 14; k++) {
        int changes = 0;
        for (int i = 0; i < 0x4000; i++) changes += a[i] != a[i ^ (1 << k)];
        if (!changes) {
            size_t l = strlen(an);
            snprintf(an + l, sizeof an - l, "A%d ", k);
            open_bits++;
        }
    }
    if (open_bits) row("Address A0-A13 decode", FAIL, "no effect: %sstuck/open", an);
    else row("Address A0-A13 decode", PASS, "every line changes data");
    int mirrored = memcmp(a, a + 0x4000, 0x4000) == 0;
    row("Address A14", INFO, mirrored ? "halves equal: NROM-128 (16K), or A14 open" : "halves differ: 32K PRG, A14 ok");

    uint16_t rst = (uint16_t)(a[0x7FFC] | a[0x7FFD] << 8), nmi = (uint16_t)(a[0x7FFA] | a[0x7FFB] << 8);
    row("Reset/NMI vectors", (rst >= 0x8000 && nmi >= 0x8000) ? PASS : FAIL, "RESET=$%04X NMI=$%04X", rst, nmi);

    long n = cart_dump_prg(bus, 0, 0, b, 0x8000);
    uint32_t crc = n > 0 ? crc32_buf(b, (size_t)n) : 0;
    const cartdb_entry_t *c = n > 0 ? cartdb_find(crc) : NULL;
    printf("   PRG %ld bytes crc32=%08lX fingerprint=%08lX\n", n, (unsigned long)crc,
           (unsigned long)cart_fingerprint(bus));
    if (n <= 0) row("PRG dump + CRC", FAIL, "cart_dump_prg error %ld", n);
    else if (c) row("PRG dump + CRC", PASS, "%ld B %08lX = %s", n, (unsigned long)crc, c->title);
    else row("PRG dump + CRC", INFO, "%ld B %08lX not in carts.json: check No-Intro", n, (unsigned long)crc);
    cartbus_power(0);

    printf("\n>> Pull the cart out (20 s).\n");
    for (t = 0; t < 200 && cartbus_inserted(); t++) ms(100);
    row("Cart detect, removed", cartbus_inserted() ? FAIL : PASS, cartbus_inserted() ? "still low after 20 s" : "GPIO47 high again");
}

void app_main(void)
{
    ms(1500); /* let the serial monitor attach */
    printf("\n==== NES Cart Jukebox bring-up self-test ====\n"
           "D0-D7=GPIO%d-%d DIR=%d  595 SER/SCK/RCLK=%d/%d/%d  /ROMSEL=%d M2=%d RW=%d\n"
           "CART_PWR=%d DETECT=%d  I2S BCLK/LRC/DIN=%d/%d/%d  BTN PREV/PLAY/NEXT=%d/%d/%d\n",
           PIN_D0, PIN_D0 + 7, PIN_BUS_DIR, PIN_ADDR_MOSI, PIN_ADDR_SCK, PIN_ADDR_LATCH, PIN_ROMSEL_N, PIN_M2,
           PIN_RW, PIN_CART_PWR, PIN_CART_DETECT, PIN_I2S_BCLK, PIN_I2S_LRCK, PIN_I2S_DOUT, PIN_BTN_PREV,
           PIN_BTN_PLAY, PIN_BTN_NEXT);

    uint8_t *a = heap_caps_malloc(0x8000, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    uint8_t *b = heap_caps_malloc(0x8000, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!a || !b) {
        printf("out of memory\n");
        abort();
    }

    test_data_pins_esp_side();
    cartbus_init();
    buttons_init();
    audio_init();
    test_buttons();
    test_audio();
    test_detect_and_power();
    cart_bus_t bus = cartbus_get();
    test_address_lines(&bus);
    test_cart(&bus, a, b);
    cartbus_power(0);

    int fails = 0;
    printf("\n==== RESULTS ====\n%-4s  %-28s %s\n", "", "TEST", "NOTE");
    for (int i = 0; i < s_nrows; i++) {
        printf("%-4s  %-28s %s\n", k_st[s_rows[i].st], s_rows[i].name, s_rows[i].note);
        fails += s_rows[i].st == FAIL;
    }
    printf("==== %d row(s), %d FAIL -> %s ====\n", s_nrows, fails, fails ? "fix the FAIL rows first" : "board OK");
    printf("Press PLAY (or type r) to run again.\n");
    for (;;) {
        if (buttons_poll() == BTN_PLAY || key() == 'r') esp_restart();
        ms(10);
    }
}
