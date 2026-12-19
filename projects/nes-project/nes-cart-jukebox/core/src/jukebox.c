/* jukebox.c - the NES Cart Jukebox box and player state machine, host-testable.
 *
 * This mirrors the behaviour of firmware/src/main.c:app_main (wait for a cart, dump it, look the CRC
 * and size up, beep on an unknown cart, wait for removal) and firmware/src/audio.c:player_task
 * (CMD_START/NEXT/PREV/PAUSE/STOP, auto-advance on 3 s of silence after 5 s, or on max_seconds),
 * with the same modulo arithmetic and the same auto-advance condition. It differs from the firmware
 * only in these deliberate fixes (SPEC Part C, E4):
 *   - a track whose start fails is skipped in the direction of travel instead of leaving the box
 *     silent; if every track fails, or the cart's open fails, the box goes to JB_ERROR and sounds a
 *     distinct error beep (the firmware has none) instead of a silent dead box;
 *   - NEXT and PREV unpause (the firmware kept `paused` across them);
 *   - PLAY is ignored unless a track is playing or paused (the firmware flipped `paused` anyway);
 *   - stop is always called before the next dump, so the player never reads a buffer being refilled.
 * Nothing here touches FreeRTOS, I2S, GPIO or the nsf_* player; every effect goes through jb_ops_t.
 * The firmware adopts this module after bring-up idea #12 passes (README roadmap, step 2).
 */
#include "jukebox.h"
#include <string.h>

void jb_init(jb_t *jb, const jb_ops_t *ops, const jb_cart_t *db, unsigned db_count, uint32_t rate)
{
    memset(jb, 0, sizeof(*jb));
    jb->ops = *ops;
    jb->db = db;
    jb->db_count = db_count;
    jb->rate = rate;
    jb->state = JB_INSERT;
    jb->cart = NULL;
    jb->track = -1;
}

int jb_audio_running(const jb_t *jb) { return jb->state == JB_PLAYING; }

static void fail(jb_t *jb)
{
    jb->state = JB_ERROR;
    jb->track = -1;
    jb->track_samples = 0;
    jb->ops.beep(jb->ops.ctx, JB_BEEP_ERROR);
}

/* The start rule: try tracks[t], then t+d, t+2d, ... (wrapping), at most track_count attempts. */
static void start_from(jb_t *jb, int t, int d)
{
    int n = jb->cart->track_count, i;
    for (i = 0; i < n; i++) {
        if (jb->ops.start(jb->ops.ctx, jb->cart->tracks[t]) == NSF_OK) {
            jb->state = JB_PLAYING;
            jb->track = t;
            jb->track_samples = 0;
            return;
        }
        t = (t + d + n) % n;
    }
    jb->ops.stop(jb->ops.ctx);
    jb->loaded = 0;
    fail(jb);
}

void jb_cart_in(jb_t *jb)
{
    uint32_t crc = 0;
    long n;
    unsigned i;
    const jb_cart_t *hit = NULL;
    if (jb->state != JB_INSERT) return;
    n = jb->ops.dump(jb->ops.ctx, &crc);
    if (n > 0) {
        for (i = 0; i < jb->db_count; i++) {
            if (jb->db[i].crc32 == crc && jb->db[i].prg_size == (uint32_t)n) { hit = &jb->db[i]; break; }
        }
    }
    if (!hit) {
        jb->state = JB_UNKNOWN;
        jb->ops.beep(jb->ops.ctx, JB_BEEP_UNKNOWN);
        return;
    }
    jb->cart = hit;
    if (hit->track_count == 0 || jb->ops.open(jb->ops.ctx, hit, (size_t)n) != NSF_OK) {
        fail(jb);
        return;
    }
    jb->loaded = 1;
    start_from(jb, 0, +1);
}

void jb_cart_out(jb_t *jb)
{
    if (jb->state == JB_INSERT) return;
    if (jb->loaded) {
        jb->ops.stop(jb->ops.ctx);
        jb->loaded = 0;
    }
    jb->state = JB_INSERT;
    jb->cart = NULL;
    jb->track = -1;
    jb->track_samples = 0;
}

void jb_button(jb_t *jb, int btn)
{
    int n;
    if (jb->state != JB_PLAYING && jb->state != JB_PAUSED) return;
    n = jb->cart->track_count;
    switch (btn) {
    case JB_BTN_PLAY:
        jb->state = jb->state == JB_PLAYING ? JB_PAUSED : JB_PLAYING;
        break;
    case JB_BTN_NEXT:
        start_from(jb, (jb->track + 1) % n, +1);
        break;
    case JB_BTN_PREV:
        start_from(jb, (jb->track + n - 1) % n, -1);
        break;
    default:
        break;
    }
}

void jb_rendered(jb_t *jb, uint32_t n_samples, float silence_seconds)
{
    if (jb->state != JB_PLAYING) return;
    jb->track_samples += n_samples;
    if ((silence_seconds > 3.0f && jb->track_samples > 5u * jb->rate) ||
        jb->track_samples > (uint32_t)jb->cart->max_seconds * jb->rate)
        start_from(jb, (jb->track + 1) % jb->cart->track_count, +1);
}
