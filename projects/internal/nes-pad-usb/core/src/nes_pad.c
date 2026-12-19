#include "nes_pad.h"

#include <string.h>

uint16_t nes_shift_in(const nes_io_t *io)
{
    uint16_t raw = 0;

    /* While LATCH is high the 4021 keeps loading its parallel inputs; the A level appears on DATA. */
    io->set_latch(io->ctx, 1);
    io->delay_us(io->ctx, NES_LATCH_US);
    io->set_latch(io->ctx, 0);
    io->delay_us(io->ctx, NES_HALF_CLOCK_US);

    for (unsigned i = 0; i < NES_SHIFT_BITS; i++) {
        if (io->read_data(io->ctx)) raw |= (uint16_t)(1u << i);
        if (i + 1 < NES_SHIFT_BITS) {
            io->set_clock(io->ctx, 1); /* rising edge shifts the next bit onto DATA */
            io->delay_us(io->ctx, NES_HALF_CLOCK_US);
            io->set_clock(io->ctx, 0);
            io->delay_us(io->ctx, NES_HALF_CLOCK_US);
        }
    }
    return raw;
}

uint8_t nes_decode(uint16_t raw)
{
    return (uint8_t)~raw;
}

nes_presence_t nes_presence(uint16_t raw)
{
    if (raw == 0xFFFFu) return NES_PAD_NONE;
    if ((raw >> 8) == 0x00u) return NES_PAD_OFFICIAL;
    return NES_PAD_OTHER;
}

const char *nes_presence_name(nes_presence_t p)
{
    switch (p) {
    case NES_PAD_OFFICIAL: return "official";
    case NES_PAD_OTHER: return "other";
    default: return "none";
    }
}

void nes_debounce_init(nes_debounce_t *d)
{
    memset(d, 0, sizeof *d);
}

uint8_t nes_debounce_update(nes_debounce_t *d, uint8_t sample, uint32_t now_ms)
{
    for (unsigned i = 0; i < 8; i++) {
        const uint8_t bit = (uint8_t)(1u << i);
        /* Drop expired locks so a button left alone for ~49 days cannot look locked after the clock wraps. */
        if ((d->locked & bit) && (uint32_t)(now_ms - d->changed_at[i]) >= NES_DEBOUNCE_MS) {
            d->locked &= (uint8_t)~bit;
        }
        if (((sample ^ d->out) & bit) && !(d->locked & bit)) {
            d->out ^= bit;
            d->locked |= bit;
            d->changed_at[i] = now_ms;
        }
    }
    return d->out;
}

void nes_to_report(uint8_t buttons, uint8_t out[NES_HID_REPORT_LEN])
{
    const bool left = (buttons & NES_BTN_LEFT) != 0, right = (buttons & NES_BTN_RIGHT) != 0;
    const bool up = (buttons & NES_BTN_UP) != 0, down = (buttons & NES_BTN_DOWN) != 0;

    out[0] = left == right ? 0x00 : (left ? 0x81 : 0x7F);
    out[1] = up == down ? 0x00 : (up ? 0x81 : 0x7F);
    out[2] = (uint8_t)(((buttons & NES_BTN_B) ? 0x01 : 0) | ((buttons & NES_BTN_A) ? 0x02 : 0) |
                       ((buttons & NES_BTN_SELECT) ? 0x04 : 0) | ((buttons & NES_BTN_START) ? 0x08 : 0));
}

const uint8_t nes_hid_report_descriptor[NES_HID_REPORT_DESC_LEN] = {
    0x05, 0x01,       /* Usage Page (Generic Desktop) */
    0x09, 0x05,       /* Usage (Gamepad) */
    0xA1, 0x01,       /* Collection (Application) */
    0x09, 0x30,       /*   Usage (X) */
    0x09, 0x31,       /*   Usage (Y) */
    0x15, 0x81,       /*   Logical Minimum (-127) */
    0x25, 0x7F,       /*   Logical Maximum (127) */
    0x75, 0x08,       /*   Report Size (8) */
    0x95, 0x02,       /*   Report Count (2) */
    0x81, 0x02,       /*   Input (Data,Var,Abs) */
    0x05, 0x09,       /*   Usage Page (Button) */
    0x19, 0x01,       /*   Usage Minimum (1) */
    0x29, 0x04,       /*   Usage Maximum (4) */
    0x15, 0x00,       /*   Logical Minimum (0) */
    0x25, 0x01,       /*   Logical Maximum (1) */
    0x75, 0x01,       /*   Report Size (1) */
    0x95, 0x04,       /*   Report Count (4) */
    0x81, 0x02,       /*   Input (Data,Var,Abs) */
    0x75, 0x04,       /*   Report Size (4) */
    0x95, 0x01,       /*   Report Count (1) */
    0x81, 0x03,       /*   Input (Const,Var,Abs): padding */
    0xC0,             /* End Collection */
};

const uint16_t nes_hid_report_descriptor_len = (uint16_t)sizeof nes_hid_report_descriptor;

void nes_pad_init(nes_pad_t *p)
{
    memset(p, 0, sizeof *p);
    nes_debounce_init(&p->debounce);
    p->presence = NES_PAD_NONE;
}

bool nes_pad_step(nes_pad_t *p, uint16_t raw, uint32_t now_ms, uint8_t out[NES_HID_REPORT_LEN])
{
    p->presence = nes_presence(raw);
    const uint8_t sample = p->presence == NES_PAD_NONE ? 0 : nes_decode(raw);
    nes_to_report(nes_debounce_update(&p->debounce, sample, now_ms), out);
    return !p->any_sent || memcmp(out, p->sent, NES_HID_REPORT_LEN) != 0;
}

void nes_pad_sent(nes_pad_t *p, const uint8_t report[NES_HID_REPORT_LEN])
{
    memcpy(p->sent, report, NES_HID_REPORT_LEN);
    p->any_sent = true;
}

nes_presence_t nes_pad_presence(const nes_pad_t *p)
{
    return p->presence;
}

void nes_rate_init(nes_rate_t *r, uint32_t now_ms)
{
    r->window_start = now_ms;
    r->reads = 0;
    r->reports = 0;
}

void nes_rate_add_read(nes_rate_t *r)
{
    r->reads++;
}

void nes_rate_add_report(nes_rate_t *r)
{
    r->reports++;
}

bool nes_rate_tick(nes_rate_t *r, uint32_t now_ms, uint32_t *reads, uint32_t *reports)
{
    if ((uint32_t)(now_ms - r->window_start) < NES_RATE_WINDOW_MS) return false;
    *reads = r->reads;
    *reports = r->reports;
    nes_rate_init(r, now_ms);
    return true;
}
