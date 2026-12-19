/* nsf.h - NSF (NES Sound Format) player: 2A03 CPU + APU + NSF bank mapping.
 *
 * The NSF image is referenced, not copied, so it can live in PSRAM/flash.
 * Supports NSF v1 (and the v2 header) with or without bankswitching, NTSC
 * timing, 2A03 audio only (expansion chips are reported, not emulated).
 */
#ifndef NESJB_NSF_H
#define NESJB_NSF_H

#include <stddef.h>
#include <stdint.h>
#include "apu.h"
#include "cpu6502.h"
#include "mapper.h"

#ifdef __cplusplus
extern "C" {
#endif

#define NSF_HEADER_SIZE 128

typedef struct {
    char name[33], artist[33], copyright[33];
    uint8_t version, total_songs, start_song; /* start_song is 1-based */
    uint16_t load_addr, init_addr, play_addr;
    uint16_t speed_ntsc_us;
    uint8_t banks[8];
    int bankswitched;
    uint8_t region, expansion;
} nsf_header_t;

enum {
    NSF_OK = 0,
    NSF_ERR_MAGIC = -1,
    NSF_ERR_SIZE = -2,
    NSF_ERR_ADDR = -3,
    NSF_ERR_SONG = -4,
    NSF_ERR_INIT_TIMEOUT = -5,
    NSF_ERR_MAPPER = -6        /* mapper not 0/1/2/4, or too many bank writes */
};

/* One mapper register write the game's NMI performs before JSR play. */
typedef struct { uint16_t addr; uint8_t value; } nsf_bank_write_t;
#define NSF_MAX_BANK_WRITES 8

typedef struct nsf_player {
    nsf_header_t hdr;
    const uint8_t *data;     /* bytes after the 128-byte header */
    size_t data_len;
    uint32_t pad;            /* load_addr & 0x0FFF */
    int16_t bank[8];         /* 4 KiB bank mapped at $8000 + i*$1000, -1 = open bus */

    uint8_t ram[0x800];
    uint8_t wram[0x2000];

    cpu6502_t cpu;
    apu_t apu;

    uint32_t frame_cycles_q8;  /* CPU cycles per play call, Q24.8 */
    uint32_t frame_acc_q8;
    int in_play;               /* play routine still running from last frame */
    int song;                  /* 0-based current song */
    uint64_t frames;
    uint32_t silent_samples;
    uint8_t song_reg;          /* 0 = A, 1 = X, 2 = Y (cart-direct mode) */
    uint8_t cart_mode;         /* running a raw PRG image instead of an NSF */
    uint8_t ppustatus_toggle;

    mapper_t map;              /* cart mode: PRG mapper registers (mapper 0 = NROM) */
    nsf_bank_write_t bank_writes[NSF_MAX_BANK_WRITES]; /* copied from nsf_cart_cfg_t */
    uint8_t n_bank_writes;
} nsf_player_t;

enum { NSF_SONG_REG_A = 0, NSF_SONG_REG_X = 1, NSF_SONG_REG_Y = 2 };

typedef struct {
    int mapper;                 /* 0, 1, 2 or 4 */
    uint16_t init_addr, play_addr;
    uint8_t song_reg;           /* NSF_SONG_REG_A/X/Y */
    const nsf_bank_write_t *bank_writes; /* may be NULL; copied by nsf_open_cart_ex */
    uint8_t n_bank_writes;      /* 0..NSF_MAX_BANK_WRITES */
} nsf_cart_cfg_t;

int nsf_parse_header(const uint8_t *file, size_t len, nsf_header_t *out);

/* Bind an NSF file image (header + data). Does not start a song. */
int nsf_open(nsf_player_t *p, const uint8_t *file, size_t len, uint32_t sample_rate);
/* Cart-direct mode: run a game's own sound driver straight from its PRG
 * image (16 or 32 KiB NROM layout, mirrored into $8000-$FFFF). The song
 * number passed to nsf_start_song is loaded into song_reg before INIT. */
int nsf_open_cart(nsf_player_t *p, const uint8_t *prg, size_t prg_len,
                  uint16_t init_addr, uint16_t play_addr, uint8_t song_reg, uint32_t sample_rate);
/* Cart-direct mode with a PRG mapper. Mapper 0: 16 or 32 KiB. Mappers 1 (MMC1),
 * 2 (UxROM), 4 (MMC3): a power of two from 32 KiB to 512 KiB. CPU writes to
 * $8000-$FFFF go to the mapper. The bank writes are applied straight to the
 * mapper after its power-on reset (before INIT) and before every new PLAY call.
 * Returns NSF_ERR_MAPPER, NSF_ERR_SIZE or NSF_ERR_ADDR on bad input. */
int nsf_open_cart_ex(nsf_player_t *p, const uint8_t *prg, size_t prg_len,
                     const nsf_cart_cfg_t *cfg, uint32_t sample_rate);
/* Reset machine state and run INIT for a 0-based song number. */
int nsf_start_song(nsf_player_t *p, int song);
/* Produce exactly n mono samples at the configured rate. */
void nsf_render(nsf_player_t *p, int16_t *out, size_t n);
/* Seconds of continuous near-silence at the end of the output so far. */
float nsf_silence_seconds(const nsf_player_t *p);

/* Memory callbacks (exposed for tests). */
uint8_t nsf_mem_read(void *ctx, uint16_t addr);
void nsf_mem_write(void *ctx, uint16_t addr, uint8_t v);

#ifdef __cplusplus
}
#endif
#endif
