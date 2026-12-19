/* NES controller decoding, debouncing and USB HID report logic. Plain C99, no ESP-IDF headers: this builds
 * and is tested on the PC (host/test_nes_pad.c). src/ only moves GPIO levels and USB packets. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

/* ---- Raw word and button mask --------------------------------------------------------------------------
 * raw bit i = DATA level at read i (bit 0 = first read, right after LATCH falls), 1 = line high.
 * Bits 0..7 are A, B, Select, Start, Up, Down, Left, Right. Low = pressed. */
#define NES_BTN_A 0x01u
#define NES_BTN_B 0x02u
#define NES_BTN_SELECT 0x04u
#define NES_BTN_START 0x08u
#define NES_BTN_UP 0x10u
#define NES_BTN_DOWN 0x20u
#define NES_BTN_LEFT 0x40u
#define NES_BTN_RIGHT 0x80u

/* Shift-in timing in microseconds. */
#define NES_LATCH_US 12u
#define NES_HALF_CLOCK_US 6u
#define NES_SHIFT_BITS 16u

/* Debounce lockout per button, in milliseconds. */
#define NES_DEBOUNCE_MS 5u

/* HID: report length in bytes and the interrupt IN endpoint's bInterval (1 ms = 1000 Hz). */
#define NES_HID_REPORT_LEN 3u
#define NES_HID_POLL_MS 1u

typedef enum {
    NES_PAD_NONE = 0, /* every bit read 1: nothing drives DATA, the pull-up wins */
    NES_PAD_OFFICIAL, /* bits 8..15 all 0: the 4021's serial input is grounded, as on a Nintendo pad */
    NES_PAD_OTHER,    /* anything else: a clone, trust bits 0..7 */
} nes_presence_t;

/* ---- Shift-in with injected I/O ---------------------------------------------------------------------- */
typedef struct {
    void (*set_latch)(void *ctx, int level);
    void (*set_clock)(void *ctx, int level);
    int (*read_data)(void *ctx); /* returns 0 or non-zero */
    void (*delay_us)(void *ctx, uint32_t us);
    void *ctx;
} nes_io_t;

/* Pulses LATCH, then reads 16 bits from DATA with 15 CLOCK pulses. Expects LATCH and CLOCK low on entry and
 * leaves them low. */
uint16_t nes_shift_in(const nes_io_t *io);

/* ---- Decode and presence ----------------------------------------------------------------------------- */
uint8_t nes_decode(uint16_t raw);              /* (uint8_t)~raw: 1 = pressed */
nes_presence_t nes_presence(uint16_t raw);
const char *nes_presence_name(nes_presence_t p); /* "none", "official", "other" */

/* ---- Eager per-button debounce ------------------------------------------------------------------------
 * A change on a button passes on the first sample that shows it; then further changes to that button are
 * ignored while (now - change time) < NES_DEBOUNCE_MS (wrap-safe). Buttons lock independently. */
typedef struct {
    uint8_t out;           /* current debounced mask */
    uint8_t locked;        /* bit i set: button i changed recently, changed_at[i] is valid */
    uint32_t changed_at[8];
} nes_debounce_t;

void nes_debounce_init(nes_debounce_t *d);
uint8_t nes_debounce_update(nes_debounce_t *d, uint8_t sample, uint32_t now_ms);

/* ---- HID report -------------------------------------------------------------------------------------- */
/* out[0] = X (Left -127, Right +127, neither/both 0), out[1] = Y (Up -127, Down +127),
 * out[2] = bit0 B, bit1 A, bit2 Select, bit3 Start. */
void nes_to_report(uint8_t buttons, uint8_t out[NES_HID_REPORT_LEN]);

/* Report descriptor length, a compile-time constant so TUD_HID_DESCRIPTOR can use it. A host test checks that
 * the descriptor's last byte (End Collection) sits exactly at this length. */
#define NES_HID_REPORT_DESC_LEN 43u

extern const uint8_t nes_hid_report_descriptor[NES_HID_REPORT_DESC_LEN];
extern const uint16_t nes_hid_report_descriptor_len;

/* ---- Pipeline: presence -> decode -> debounce -> pack, and the send decision --------------------------- */
typedef struct {
    nes_debounce_t debounce;
    nes_presence_t presence;
    uint8_t sent[NES_HID_REPORT_LEN]; /* last report the USB stack accepted */
    bool any_sent;
} nes_pad_t;

void nes_pad_init(nes_pad_t *p);
/* Writes the report for this raw sample into out. Returns true when out differs from the last report marked
 * sent, or when nothing has been marked sent since init. */
bool nes_pad_step(nes_pad_t *p, uint16_t raw, uint32_t now_ms, uint8_t out[NES_HID_REPORT_LEN]);
/* Records a report that the USB stack accepted. */
void nes_pad_sent(nes_pad_t *p, const uint8_t report[NES_HID_REPORT_LEN]);
nes_presence_t nes_pad_presence(const nes_pad_t *p);

/* ---- Once-a-second rate counter for the log ---------------------------------------------------------- */
typedef struct {
    uint32_t window_start;
    uint32_t reads;
    uint32_t reports;
} nes_rate_t;

#define NES_RATE_WINDOW_MS 1000u

void nes_rate_init(nes_rate_t *r, uint32_t now_ms);
void nes_rate_add_read(nes_rate_t *r);
void nes_rate_add_report(nes_rate_t *r);
/* Once NES_RATE_WINDOW_MS have passed since the window opened (wrap-safe): returns true, gives the counts,
 * and opens a new window at now_ms with zero counts. Otherwise returns false and leaves the outputs alone. */
bool nes_rate_tick(nes_rate_t *r, uint32_t now_ms, uint32_t *reads, uint32_t *reports);
