/* Status line protocol and status-to-colour logic (see SPEC.md). No ESP-IDF headers: builds on the PC.
 *
 * Protocol: "S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1>\n", at most 64
 * characters before the "\r\n". Unknown keys are ignored; missing keys default to running=0 paused=0
 * failed=0 daemon=1 blocked=0. */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "app_core.h"

#define APP_LINE_MAX 64u        /* longest accepted line, not counting "\r\n" */
#define APP_STALE_MS 30000u     /* no valid line for this long -> STALE */
#define APP_BLINK_PERIOD_MS 2000u
#define APP_PULSE_PERIOD_MS 2000u
#define APP_BLOCKED_PERIOD_MS 4000u /* blocked blink: on for the first half, off for the second */

#define APP_COLOUR_STALE   ((app_rgb_t){12, 12, 12})
#define APP_COLOUR_RED     ((app_rgb_t){150, 0, 0})
#define APP_COLOUR_OFF     ((app_rgb_t){0, 0, 0})
#define APP_COLOUR_AMBER   ((app_rgb_t){120, 50, 0})
#define APP_COLOUR_BLUE    ((app_rgb_t){0, 0, 255})
#define APP_COLOUR_GREEN   ((app_rgb_t){0, 60, 0})
#define APP_COLOUR_MAGENTA ((app_rgb_t){120, 0, 120})

/* ---- Line accumulator: feed bytes one at a time, get whole lines back. ---- */

typedef enum {
    APP_LINE_NONE,     /* byte stored, no line yet */
    APP_LINE_READY,    /* a complete line is in line->buf (NUL-terminated, no "\r\n") */
    APP_LINE_TOO_LONG, /* a line ended but was longer than APP_LINE_MAX; it was thrown away */
} app_line_result_t;

typedef struct {
    char buf[APP_LINE_MAX + 2]; /* the line, room for one trailing '\r', and the NUL */
    uint8_t len;
    bool overflow;
} app_line_t;

void app_line_init(app_line_t *line);
app_line_result_t app_line_push(app_line_t *line, uint8_t byte);

/* ---- Parser ---- */

typedef struct {
    uint8_t running, paused, failed, daemon, blocked;
} app_status_t;

/* Parses one line (without "\r\n"). Returns false and leaves *out untouched if the line is rejected. */
bool app_parse_status(const char *line, app_status_t *out);

/* ---- State and colour ---- */

typedef enum {
    APP_MODE_STALE,
    APP_MODE_DAEMON_DOWN,
    APP_MODE_BLOCKED,
    APP_MODE_FAILED,
    APP_MODE_PAUSED,
    APP_MODE_RUNNING,
    APP_MODE_IDLE,
} app_mode_t;

typedef struct {
    app_status_t status;
    uint32_t last_valid_ms;
    bool ever_received;
} app_state_t;

void app_state_init(app_state_t *state);
/* Records a valid status received at now_ms. Only call it for lines app_parse_status accepted. */
void app_status_feed(app_state_t *state, uint32_t now_ms, app_status_t status);
/* Which row of the priority table applies at now_ms (wrap-safe). */
app_mode_t app_status_mode(const app_state_t *state, uint32_t now_ms);
/* LED colour at now_ms, including the pulse and blink timing. */
app_rgb_t app_status_colour(const app_state_t *state, uint32_t now_ms);
/* Running pulse brightness: triangle, 2000 ms period, 20 at the ends, 255 at the peak. */
uint8_t app_pulse(uint32_t now_ms);
/* "STALE", "DAEMON_DOWN", "BLOCKED", "FAILED", "PAUSED", "RUNNING" or "IDLE". */
const char *app_mode_name(app_mode_t mode);
