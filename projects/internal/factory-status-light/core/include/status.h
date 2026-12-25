/* Status line protocol and status-to-colour logic (see SPEC.md). No ESP-IDF headers: builds on the PC.
 *
 * Protocol: "S running=<0|1> paused=<0|1> failed=<0|1> daemon=<0|1> blocked=<0|1> count=<0..99>\n", at
 * most 64 characters before the "\r\n". Unknown keys are ignored; missing keys default to running=0
 * paused=0 failed=0 daemon=1 blocked=0 and count=APP_COUNT_NONE. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "app_core.h"

#define APP_LINE_MAX 64u        /* longest accepted line, not counting "\r\n" */
#define APP_STALE_MS 30000u     /* no valid line for this long -> STALE */
#define APP_BLINK_PERIOD_MS 2000u
#define APP_PULSE_PERIOD_MS 2000u
#define APP_BLOCKED_PERIOD_MS 4000u /* blocked blink: on for the first half, off for the second */

/* Release 3: counted blinks and the BOOT acknowledge. */
#define APP_COUNT_NONE 0xFFu        /* the line had no count= field (a release 2 bridge) */
#define APP_COUNT_BLINK_CAP 9u      /* this many blinks or more: 8 short + 1 long */
#define APP_BLINK_SLOT_MS 600u      /* one flash plus its gap */
#define APP_BLINK_SHORT_ON_MS 300u
#define APP_BLINK_LONG_ON_MS 900u   /* the 9th flash, meaning "9 or more" */
#define APP_BLINK_PAUSE_MS 2000u    /* dark time after the last slot */
#define APP_DEBOUNCE_MS 30u

#define APP_COLOUR_STALE   ((app_rgb_t){12, 12, 12})
#define APP_COLOUR_RED     ((app_rgb_t){150, 0, 0})
#define APP_COLOUR_OFF     ((app_rgb_t){0, 0, 0})
#define APP_COLOUR_AMBER   ((app_rgb_t){120, 50, 0})
#define APP_COLOUR_BLUE    ((app_rgb_t){0, 0, 255})
#define APP_COLOUR_GREEN   ((app_rgb_t){0, 60, 0})
#define APP_COLOUR_MAGENTA ((app_rgb_t){120, 0, 120})
#define APP_COLOUR_MAGENTA_DIM ((app_rgb_t){30, 0, 30})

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
    uint8_t count; /* 0..99, or APP_COUNT_NONE when the line had no count= */
} app_status_t;

/* Parses one line (without "\r\n"). Returns false and leaves *out untouched if the line is rejected. */
bool app_parse_status(const char *line, app_status_t *out);

/* ---- State and colour ---- */

typedef enum {
    APP_MODE_STALE,
    APP_MODE_DAEMON_DOWN,
    APP_MODE_QUIET, /* blocked=1, acknowledged with the BOOT button */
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
    bool acked;        /* BOOT was pressed while BLOCKED, and the count has not risen since */
    uint8_t ack_count; /* the lowest count seen since the ack (APP_COUNT_NONE read as 0) */
} app_state_t;

typedef enum {
    APP_PRESS_IGNORED,
    APP_PRESS_ACKED,
} app_press_result_t;

void app_state_init(app_state_t *state);
/* Records a valid status received at now_ms and applies the ack rules. Only call it for lines
 * app_parse_status accepted. */
void app_status_feed(app_state_t *state, uint32_t now_ms, app_status_t status);
/* A BOOT press at now_ms: acknowledges the light if it is BLOCKED, otherwise changes nothing. */
app_press_result_t app_status_press(app_state_t *state, uint32_t now_ms);
/* Which row of the priority table applies at now_ms (wrap-safe). */
app_mode_t app_status_mode(const app_state_t *state, uint32_t now_ms);
/* LED colour at now_ms, including the pulse and blink timing. */
app_rgb_t app_status_colour(const app_state_t *state, uint32_t now_ms);
/* Running pulse brightness: triangle, 2000 ms period, 20 at the ends, 255 at the peak. */
uint8_t app_pulse(uint32_t now_ms);
/* "STALE", "DAEMON_DOWN", "QUIET", "BLOCKED", "FAILED", "PAUSED", "RUNNING" or "IDLE". */
const char *app_mode_name(app_mode_t mode);

/* ---- Counted blinks (BLOCKED) ---- */

/* Length of one blink cycle for this count: 0 for 0 and APP_COUNT_NONE (the release 2 slow blink is
 * used instead), count*600+2000 for 1..8, 8000 for 9 and more. */
uint32_t app_blink_cycle_ms(uint8_t count);
/* Whether the LED is lit at phase p (0 <= p < cycle) of the counted blink. False when the cycle is 0. */
bool app_blink_on(uint8_t count, uint32_t phase_ms);

/* ---- Ack line sent back to the PC ---- */

/* Writes "ACK count=<n>" (no newline; APP_COUNT_NONE written as 0) and returns its length, as snprintf
 * does: the text is cut short, but still NUL-terminated, when size is too small. */
int app_ack_format(char *buf, size_t size, uint8_t count);

/* ---- BOOT button debounce ---- */

typedef struct {
    bool raw, stable;
    uint32_t changed_ms;
} app_button_t;

/* Starts out "pressed" so a button held through boot gives no event. */
void app_button_init(app_button_t *b, uint32_t now_ms);
/* Feed one sample. Returns true exactly once per press: at the first sample at least APP_DEBOUNCE_MS
 * after the last bounce that leaves the button pressed. Wrap-safe. */
bool app_button_update(app_button_t *b, uint32_t now_ms, bool pressed);
