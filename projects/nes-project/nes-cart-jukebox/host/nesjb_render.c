/* nesjb_render - host CLI for the NES Cart Jukebox core.
 *
 *   nesjb_render nsf  FILE.nsf TRACK SECONDS OUT.wav
 *   nesjb_render cart PRG INIT PLAY REG SONG SECONDS OUT.wav
 *       PRG     raw 16/32 KiB PRG image or an iNES .nes file (NROM)
 *       INIT    hex address of the sound driver's init routine (e.g. C01A)
 *       PLAY    hex address of the per-frame play routine
 *       REG     A, X or Y: register that carries the song number into INIT
 *       SONG    song number value passed to INIT
 *   nesjb_render info PRG            print size, CRC32, fingerprint (JSON)
 *   nesjb_render dump-sim ROM.nes OUT.prg
 *       dump a simulated cart through the real dumper code path (JSON result)
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cartdump.h"
#include "cartsim.h"
#include "nsf.h"

#define RATE 44100u

static uint8_t *load_file(const char *path, size_t *len)
{
    FILE *f = fopen(path, "rb");
    uint8_t *buf;
    long n;
    if (!f) { fprintf(stderr, "cannot open %s\n", path); return NULL; }
    fseek(f, 0, SEEK_END); n = ftell(f); fseek(f, 0, SEEK_SET);
    buf = (uint8_t *)malloc((size_t)n + 1);
    if (!buf || fread(buf, 1, (size_t)n, f) != (size_t)n) { fclose(f); free(buf); return NULL; }
    fclose(f);
    *len = (size_t)n;
    return buf;
}

/* Strip an iNES header if present. Returns PRG pointer/len and mapper. */
static const uint8_t *prg_of(const uint8_t *file, size_t len, size_t *prg_len, int *mapper)
{
    if (len >= 16 && memcmp(file, "NES\x1A", 4) == 0) {
        size_t prg = (size_t)file[4] * 0x4000;
        size_t off = 16 + ((file[6] & 4) ? 512 : 0);
        *mapper = (file[6] >> 4) | (file[7] & 0xF0);
        if (off + prg > len) return NULL;
        *prg_len = prg;
        return file + off;
    }
    *mapper = 0;
    *prg_len = len;
    return file;
}

static void put32(FILE *f, uint32_t v) { fputc(v & 255, f); fputc((v >> 8) & 255, f); fputc((v >> 16) & 255, f); fputc(v >> 24, f); }
static void put16(FILE *f, uint16_t v) { fputc(v & 255, f); fputc(v >> 8, f); }

static int write_wav(const char *path, const int16_t *s, size_t n)
{
    FILE *f = fopen(path, "wb");
    size_t i;
    if (!f) return 1;
    fwrite("RIFF", 1, 4, f); put32(f, (uint32_t)(36 + n * 2)); fwrite("WAVEfmt ", 1, 8, f);
    put32(f, 16); put16(f, 1); put16(f, 1); put32(f, RATE); put32(f, RATE * 2); put16(f, 2); put16(f, 16);
    fwrite("data", 1, 4, f); put32(f, (uint32_t)(n * 2));
    for (i = 0; i < n; i++) put16(f, (uint16_t)s[i]);
    fclose(f);
    return 0;
}

static int render(nsf_player_t *p, int song, double seconds, const char *out)
{
    size_t n = (size_t)(seconds * RATE);
    int16_t *buf = (int16_t *)malloc(n * sizeof(int16_t));
    int rc = nsf_start_song(p, song);
    if (rc) { fprintf(stderr, "init failed (%d)\n", rc); free(buf); return 2; }
    nsf_render(p, buf, n);
    rc = write_wav(out, buf, n);
    {
        double acc = 0; size_t i;
        for (i = 0; i < n; i++) acc += (double)buf[i] * buf[i];
        printf("{\"samples\": %u, \"rms\": %.1f, \"frames\": %u}\n", (unsigned)n, n ? sqrt(acc / n) : 0.0,
               (unsigned)p->frames);
    }
    free(buf);
    return rc;
}

int main(int argc, char **argv)
{
    static nsf_player_t player;
    size_t len = 0, prg_len = 0;
    uint8_t *file;
    const uint8_t *prg;
    int mapper = 0;

    if (argc < 3) {
        fprintf(stderr, "usage: nesjb_render nsf|cart|info|dump-sim ... (see source header)\n");
        return 1;
    }
    file = load_file(argv[2], &len);
    if (!file) return 1;

    if (!strcmp(argv[1], "nsf") && argc == 6) {
        int rc = nsf_open(&player, file, len, RATE);
        if (rc) { fprintf(stderr, "bad NSF (%d)\n", rc); return 2; }
        return render(&player, atoi(argv[3]) - 1, atof(argv[4]), argv[5]);
    }
    prg = prg_of(file, len, &prg_len, &mapper);
    if (!prg) { fprintf(stderr, "truncated iNES file\n"); return 2; }

    if (!strcmp(argv[1], "cart") && argc == 9) {
        char r = argv[5][0];
        uint8_t reg = (r == 'X' || r == 'x') ? NSF_SONG_REG_X : (r == 'Y' || r == 'y') ? NSF_SONG_REG_Y : NSF_SONG_REG_A;
        int rc = nsf_open_cart(&player, prg, prg_len, (uint16_t)strtoul(argv[3], NULL, 16),
                               (uint16_t)strtoul(argv[4], NULL, 16), reg, RATE);
        if (rc) { fprintf(stderr, "cart open failed (%d)\n", rc); return 2; }
        return render(&player, (int)strtol(argv[6], NULL, 0), atof(argv[7]), argv[8]);
    }
    if (!strcmp(argv[1], "info")) {
        printf("{\"mapper\": %d, \"prg_size\": %u, \"crc32\": \"%08X\", \"fingerprint\": \"%08X\"}\n", mapper,
               (unsigned)prg_len, crc32_buf(prg, prg_len), cart_fingerprint_rom(prg, prg_len, mapper));
        return 0;
    }
    if (!strcmp(argv[1], "dump-sim") && argc == 4) {
        cartsim_t sim;
        cart_bus_t bus;
        uint8_t *out = (uint8_t *)malloc(0x80000);
        long got;
        uint32_t fp;
        FILE *f;
        cartsim_init(&sim, prg, prg_len, mapper);
        bus = cartsim_bus(&sim);
        fp = cart_fingerprint(&bus);
        got = cart_dump_prg(&bus, mapper, 0, out, 0x80000);
        if (got < 0) { fprintf(stderr, "dump failed (%ld)\n", got); return 3; }
        f = fopen(argv[3], "wb");
        if (!f) return 1;
        fwrite(out, 1, (size_t)got, f);
        fclose(f);
        printf("{\"mapper\": %d, \"size\": %ld, \"crc32\": \"%08X\", \"fingerprint\": \"%08X\", \"match\": %s}\n",
               mapper, got, crc32_buf(out, (size_t)got), fp,
               ((size_t)got == prg_len && !memcmp(out, prg, prg_len)) ? "true" : "false");
        free(out);
        return 0;
    }
    fprintf(stderr, "bad arguments\n");
    return 1;
}
