/* jukebox.h - the box and player state machine (insert cart -> dump -> identify -> play),
 * as pure C with every hardware effect behind injected function pointers. See jukebox.c.
 */
#ifndef NESJB_JUKEBOX_H
#define NESJB_JUKEBOX_H

#include <stddef.h>
#include <stdint.h>
#include "nsf.h"   /* nsf_bank_write_t, NSF_OK */

#ifdef __cplusplus
extern "C" {
#endif

enum { JB_INSERT = 0, JB_PLAYING, JB_PAUSED, JB_UNKNOWN, JB_ERROR };   /* states */
enum { JB_BTN_PREV = 1, JB_BTN_PLAY = 2, JB_BTN_NEXT = 3 };           /* = firmware buttons.h values */
enum { JB_BEEP_UNKNOWN = 1, JB_BEEP_ERROR = 2 };

/* One cart database entry (the firmware's cartdb_entry_t plus the mapper fields). */
typedef struct {
    uint32_t crc32, prg_size;
    int mapper;
    uint16_t init, play;
    uint8_t song_reg;
    const uint8_t *tracks;
    uint8_t track_count;
    uint16_t max_seconds;
    const nsf_bank_write_t *bank_writes;
    uint8_t n_bank_writes;
} jb_cart_t;

typedef struct {
    void *ctx;
    long (*dump)(void *ctx, uint32_t *crc_out);                    /* bytes dumped (>0) or <0 error */
    int  (*open)(void *ctx, const jb_cart_t *cart, size_t prg_len); /* NSF_OK or an NSF_ERR_* */
    int  (*start)(void *ctx, int song);                            /* NSF_OK or an NSF_ERR_* */
    void (*stop)(void *ctx);
    void (*beep)(void *ctx, int kind);
} jb_ops_t;

typedef struct {
    jb_ops_t ops;
    const jb_cart_t *db;
    unsigned db_count;
    uint32_t rate;
    int state;               /* JB_* */
    const jb_cart_t *cart;   /* DB entry of the cart in the slot, NULL if none/unknown */
    int track;               /* index into cart->tracks, -1 unless PLAYING/PAUSED */
    uint32_t track_samples;  /* samples rendered since the current track started */
    int loaded;              /* 1 between a successful open and the next stop */
} jb_t;

void jb_init(jb_t *jb, const jb_ops_t *ops, const jb_cart_t *db, unsigned db_count, uint32_t rate);
void jb_cart_in(jb_t *jb);
void jb_cart_out(jb_t *jb);
void jb_button(jb_t *jb, int btn);
int  jb_audio_running(const jb_t *jb);                        /* 1 only in JB_PLAYING */
void jb_rendered(jb_t *jb, uint32_t n_samples, float silence_seconds);

#ifdef __cplusplus
}
#endif
#endif
