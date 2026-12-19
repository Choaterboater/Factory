/* Button debounce and the temperature publish period. Time is passed in as milliseconds that may wrap
 * at 2^32; all comparisons use unsigned differences. Plain C, no ESP-IDF headers. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#define BTN_DEBOUNCE_MS 30u
#define HA_TEMP_PERIOD_MS 30000u

typedef struct {
    bool stable;    /* debounced state, true = pressed */
    bool candidate; /* last raw state seen */
    uint32_t since; /* when candidate last changed */
} btn_t;

/* Starts with stable = candidate = raw, so a button held at boot reports no press. */
void btn_init(btn_t *b, uint32_t now_ms, bool raw_pressed);

/* Feed one raw sample. True exactly once per debounced released -> pressed change. */
bool btn_update(btn_t *b, uint32_t now_ms, bool raw_pressed);

typedef struct {
    uint32_t last;
} ha_period_t;

void ha_period_init(ha_period_t *p, uint32_t now_ms);
/* True once HA_TEMP_PERIOD_MS have passed since init or the last ha_period_done. */
bool ha_period_due(const ha_period_t *p, uint32_t now_ms);
/* Call only when the publish was accepted; otherwise it stays due and is retried. */
void ha_period_done(ha_period_t *p, uint32_t now_ms);
