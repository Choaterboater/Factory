#pragma once
#include <stdint.h>

typedef struct {
    uint32_t crc32;
    const char *title;
    int mapper;
    uint32_t prg_size;
    uint16_t init, play;
    uint8_t song_reg;
    const uint8_t *tracks;
    uint8_t track_count;
    uint16_t max_seconds;
} cartdb_entry_t;

extern const cartdb_entry_t g_cartdb[];
extern const unsigned g_cartdb_count;

static inline const cartdb_entry_t *cartdb_find(uint32_t crc)
{
    for (unsigned i = 0; i < g_cartdb_count; i++)
        if (g_cartdb[i].crc32 == crc) return &g_cartdb[i];
    return 0;
}
