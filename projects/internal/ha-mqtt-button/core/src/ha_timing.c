#include "ha_timing.h"

void btn_init(btn_t *b, uint32_t now_ms, bool raw_pressed)
{
    b->stable = b->candidate = raw_pressed;
    b->since = now_ms;
}

bool btn_update(btn_t *b, uint32_t now_ms, bool raw_pressed)
{
    if (raw_pressed != b->candidate) {
        b->candidate = raw_pressed;
        b->since = now_ms;
        return false;
    }
    if (b->candidate != b->stable && (uint32_t)(now_ms - b->since) >= BTN_DEBOUNCE_MS) {
        b->stable = b->candidate;
        return b->stable;
    }
    return false;
}

void ha_period_init(ha_period_t *p, uint32_t now_ms)
{
    p->last = now_ms;
}

bool ha_period_due(const ha_period_t *p, uint32_t now_ms)
{
    return (uint32_t)(now_ms - p->last) >= HA_TEMP_PERIOD_MS;
}

void ha_period_done(ha_period_t *p, uint32_t now_ms)
{
    p->last = now_ms;
}
