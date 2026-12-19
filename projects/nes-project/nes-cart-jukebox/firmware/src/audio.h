#pragma once
#include <stddef.h>
#include <stdint.h>
#include "cartdb.h"

void audio_init(void);
/* Start playing a cart's track list from track index 0. prg must stay valid until audio_stop. */
int audio_start(const cartdb_entry_t *cart, const uint8_t *prg, size_t prg_len);
void audio_next(void);
void audio_prev(void);
void audio_toggle_pause(void);
void audio_stop(void);
/* Square-wave beeps for status (e.g. unknown cart) when no cart is playing. */
void audio_beep(int hz, int ms);
