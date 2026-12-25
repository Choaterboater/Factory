#include "status.h"

#include <stdio.h>
#include <string.h>

void app_line_init(app_line_t *line)
{
    line->len = 0;
    line->overflow = false;
    line->buf[0] = '\0';
}

app_line_result_t app_line_push(app_line_t *line, uint8_t byte)
{
    if (byte == '\n') {
        bool too_long = line->overflow;
        if (!too_long && line->len > 0 && line->buf[line->len - 1] == '\r') line->len--;
        if (line->len > APP_LINE_MAX) too_long = true;
        line->buf[too_long ? 0 : line->len] = '\0';
        line->len = 0;
        line->overflow = false;
        return too_long ? APP_LINE_TOO_LONG : APP_LINE_READY;
    }
    if (line->overflow) return APP_LINE_NONE;
    if (line->len >= sizeof line->buf - 1) { /* past 64 chars plus a possible '\r' */
        line->overflow = true;
        return APP_LINE_NONE;
    }
    line->buf[line->len++] = (char)byte;
    return APP_LINE_NONE;
}

static bool key_is(const char *key, size_t key_len, const char *name)
{
    return strlen(name) == key_len && memcmp(key, name, key_len) == 0;
}

bool app_parse_status(const char *line, app_status_t *out)
{
    if (line[0] != 'S' || line[1] != ' ') return false;
    app_status_t s = {.running = 0, .paused = 0, .failed = 0, .daemon = 1, .blocked = 0, .count = APP_COUNT_NONE};
    const char *p = line + 2;
    while (*p) {
        if (*p == ' ') {
            p++;
            continue;
        }
        const char *tok = p;
        while (*p && *p != ' ') p++;
        const char *eq = memchr(tok, '=', (size_t)(p - tok));
        if (eq == NULL || eq == tok) return false; /* no '=' or no key */
        size_t key_len = (size_t)(eq - tok), val_len = (size_t)(p - eq - 1);
        if (key_is(tok, key_len, "count")) {
            /* 0|[1-9][0-9]?: 0 to 99, no leading zero, no sign */
            const char *v = eq + 1;
            bool ok = (val_len == 1 && v[0] >= '0' && v[0] <= '9') ||
                      (val_len == 2 && v[0] >= '1' && v[0] <= '9' && v[1] >= '0' && v[1] <= '9');
            if (!ok) return false;
            s.count = (uint8_t)(val_len == 1 ? v[0] - '0' : (v[0] - '0') * 10 + (v[1] - '0'));
            continue;
        }
        uint8_t *field = NULL;
        if (key_is(tok, key_len, "running")) field = &s.running;
        else if (key_is(tok, key_len, "paused")) field = &s.paused;
        else if (key_is(tok, key_len, "failed")) field = &s.failed;
        else if (key_is(tok, key_len, "daemon")) field = &s.daemon;
        else if (key_is(tok, key_len, "blocked")) field = &s.blocked;
        if (field == NULL) continue; /* unknown key: ignored, any value */
        if (val_len != 1 || (eq[1] != '0' && eq[1] != '1')) return false;
        *field = (uint8_t)(eq[1] - '0');
    }
    *out = s;
    return true;
}

void app_state_init(app_state_t *state)
{
    memset(state, 0, sizeof *state);
}

static uint8_t count_or_zero(uint8_t count)
{
    return count == APP_COUNT_NONE ? 0 : count;
}

void app_status_feed(app_state_t *state, uint32_t now_ms, app_status_t status)
{
    state->status = status;
    state->last_valid_ms = now_ms;
    state->ever_received = true;
    uint8_t c = count_or_zero(status.count);
    if (!status.blocked) state->acked = false;               /* the problem is gone */
    else if (state->acked && c > state->ack_count) state->acked = false; /* a new build needs you */
    else if (state->acked) state->ack_count = c;              /* falling or equal: lower the mark */
}

app_press_result_t app_status_press(app_state_t *state, uint32_t now_ms)
{
    if (app_status_mode(state, now_ms) != APP_MODE_BLOCKED) return APP_PRESS_IGNORED;
    state->acked = true;
    state->ack_count = count_or_zero(state->status.count);
    return APP_PRESS_ACKED;
}

app_mode_t app_status_mode(const app_state_t *state, uint32_t now_ms)
{
    if (!state->ever_received || (uint32_t)(now_ms - state->last_valid_ms) >= APP_STALE_MS) return APP_MODE_STALE;
    if (!state->status.daemon) return APP_MODE_DAEMON_DOWN;
    if (state->status.blocked) return state->acked ? APP_MODE_QUIET : APP_MODE_BLOCKED;
    if (state->status.failed) return APP_MODE_FAILED;
    if (state->status.paused) return APP_MODE_PAUSED;
    if (state->status.running) return APP_MODE_RUNNING;
    return APP_MODE_IDLE;
}

uint8_t app_pulse(uint32_t now_ms)
{
    uint32_t x = now_ms % APP_PULSE_PERIOD_MS;
    uint32_t tri = x < 1000u ? x : APP_PULSE_PERIOD_MS - x;
    return (uint8_t)(20u + 235u * tri / 1000u);
}

app_rgb_t app_status_colour(const app_state_t *state, uint32_t now_ms)
{
    switch (app_status_mode(state, now_ms)) {
    case APP_MODE_DAEMON_DOWN:
        return now_ms % APP_BLINK_PERIOD_MS < 1000u ? APP_COLOUR_RED : APP_COLOUR_OFF;
    case APP_MODE_QUIET: return APP_COLOUR_MAGENTA_DIM;
    case APP_MODE_BLOCKED: {
        uint8_t count = state->status.count;
        uint32_t cycle = app_blink_cycle_ms(count);
        if (cycle == 0) /* no count, or 0: release 2's slow blink */
            return now_ms % APP_BLOCKED_PERIOD_MS < APP_BLOCKED_PERIOD_MS / 2u ? APP_COLOUR_MAGENTA : APP_COLOUR_OFF;
        return app_blink_on(count, now_ms % cycle) ? APP_COLOUR_MAGENTA : APP_COLOUR_OFF;
    }
    case APP_MODE_FAILED: return APP_COLOUR_RED;
    case APP_MODE_PAUSED: return APP_COLOUR_AMBER;
    case APP_MODE_RUNNING: return app_scale(APP_COLOUR_BLUE, app_pulse(now_ms));
    case APP_MODE_IDLE: return APP_COLOUR_GREEN;
    case APP_MODE_STALE:
    default: return APP_COLOUR_STALE;
    }
}

const char *app_mode_name(app_mode_t mode)
{
    switch (mode) {
    case APP_MODE_STALE: return "STALE";
    case APP_MODE_DAEMON_DOWN: return "DAEMON_DOWN";
    case APP_MODE_QUIET: return "QUIET";
    case APP_MODE_BLOCKED: return "BLOCKED";
    case APP_MODE_FAILED: return "FAILED";
    case APP_MODE_PAUSED: return "PAUSED";
    case APP_MODE_RUNNING: return "RUNNING";
    case APP_MODE_IDLE: return "IDLE";
    }
    return "?";
}

uint32_t app_blink_cycle_ms(uint8_t count)
{
    if (count == 0 || count == APP_COUNT_NONE) return 0;
    if (count >= APP_COUNT_BLINK_CAP) return 8000u;
    return (uint32_t)count * APP_BLINK_SLOT_MS + APP_BLINK_PAUSE_MS;
}

bool app_blink_on(uint8_t count, uint32_t phase_ms)
{
    if (app_blink_cycle_ms(count) == 0) return false;
    if (count >= APP_COUNT_BLINK_CAP) {
        const uint32_t long_at = (APP_COUNT_BLINK_CAP - 1u) * APP_BLINK_SLOT_MS; /* 4800 */
        if (phase_ms < long_at) return phase_ms % APP_BLINK_SLOT_MS < APP_BLINK_SHORT_ON_MS;
        return phase_ms < long_at + APP_BLINK_LONG_ON_MS;
    }
    return phase_ms < (uint32_t)count * APP_BLINK_SLOT_MS && phase_ms % APP_BLINK_SLOT_MS < APP_BLINK_SHORT_ON_MS;
}

int app_ack_format(char *buf, size_t size, uint8_t count)
{
    return snprintf(buf, size, "ACK count=%u", (unsigned)count_or_zero(count));
}

void app_button_init(app_button_t *b, uint32_t now_ms)
{
    b->raw = true;
    b->stable = true;
    b->changed_ms = now_ms;
}

bool app_button_update(app_button_t *b, uint32_t now_ms, bool pressed)
{
    if (pressed != b->raw) {
        b->raw = pressed;
        b->changed_ms = now_ms;
    }
    if (b->raw != b->stable && (uint32_t)(now_ms - b->changed_ms) >= APP_DEBOUNCE_MS) {
        b->stable = b->raw;
        return b->stable;
    }
    return false;
}
