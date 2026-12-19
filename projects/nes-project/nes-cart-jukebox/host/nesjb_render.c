/* nesjb_render - host CLI for the NES Cart Jukebox core.
 *
 *   nesjb_render nsf  FILE.nsf TRACK SECONDS OUT.wav
 *   nesjb_render cart PRG INIT PLAY REG SONG SECONDS OUT.wav [MAPPER [WRITES]]
 *       PRG     raw PRG image or an iNES .nes file
 *               (mapper 0: 16/32 KiB; mappers 1/2/4: power of two, 32-512 KiB)
 *       INIT    hex address of the sound driver's init routine (e.g. C01A)
 *       PLAY    hex address of the per-frame play routine
 *       REG     A, X or Y: register that carries the song number into INIT
 *       SONG    song number value passed to INIT
 *       MAPPER  decimal 0, 1 (MMC1), 2 (UxROM) or 4 (MMC3). Default: the iNES header's
 *               mapper if it is 1, 2 or 4, otherwise 0 (a raw .prg runs as mapper 0)
 *       WRITES  bank writes applied before INIT and before every PLAY: a comma list
 *               ADDR=VAL in hex (e.g. 8000=06,8001=05), at most 8, ADDR >= 8000; "-" = none
 *   nesjb_render info PRG            print size, CRC32, fingerprint (JSON)
 *   nesjb_render dump-sim ROM.nes OUT.prg
 *       dump a simulated cart through the real dumper code path (JSON result)
 *   nesjb_render jukebox-sim DBFILE ROM0.nes [ROM1.nes ... ROM7.nes] < events
 *       run core/src/jukebox.c against pullable simulated carts and the real player;
 *       one JSON line per event (SPEC.md Part C, E7)
 */
#include <ctype.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cartdump.h"
#include "cartsim.h"
#include "jukebox.h"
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

/* Strict decimal mapper number; -1 if malformed or not supported by the player. */
static int parse_mapper(const char *s)
{
    long v = 0;
    if (!*s) return -1;
    for (; *s; s++) {
        if (*s < '0' || *s > '9' || v > 1000) return -1;
        v = v * 10 + (*s - '0');
    }
    return mapper_supported((int)v) ? (int)v : -1;
}

/* Strict hex number of 1..maxdigits digits, stopping at a character in `stop` or the end. */
static int parse_hex(const char **s, int maxdigits, const char *stop, unsigned *out)
{
    unsigned v = 0;
    int n = 0;
    while (**s && !strchr(stop, **s)) {
        char ch = **s;
        int d = (ch >= '0' && ch <= '9') ? ch - '0' : (ch >= 'a' && ch <= 'f') ? ch - 'a' + 10
              : (ch >= 'A' && ch <= 'F') ? ch - 'A' + 10 : -1;
        if (d < 0 || ++n > maxdigits) return -1;
        v = v * 16 + (unsigned)d;
        (*s)++;
    }
    if (n == 0) return -1;
    *out = v;
    return 0;
}

/* "-" or "ADDR=VAL,ADDR=VAL,..." -> w[]; returns the count, or -1 with a reason in err. */
static int parse_writes(const char *s, nsf_bank_write_t *w, char *err, size_t errlen)
{
    int n = 0;
    if (!strcmp(s, "-")) return 0;
    for (;;) {
        unsigned addr, val;
        if (n == NSF_MAX_BANK_WRITES) {
            snprintf(err, errlen, "more than %d writes", NSF_MAX_BANK_WRITES);
            return -1;
        }
        if (parse_hex(&s, 4, "=,", &addr) || *s != '=') {
            snprintf(err, errlen, "bad ADDR in write %d", n + 1);
            return -1;
        }
        s++;
        if (parse_hex(&s, 2, ",", &val)) {
            snprintf(err, errlen, "bad VAL in write %d", n + 1);
            return -1;
        }
        if (addr < 0x8000) {
            snprintf(err, errlen, "write %d: address %04X is below 8000", n + 1, addr);
            return -1;
        }
        w[n].addr = (uint16_t)addr;
        w[n].value = (uint8_t)val;
        n++;
        if (!*s) return n;
        s++; /* ',' */
        if (!*s) {
            snprintf(err, errlen, "trailing comma");
            return -1;
        }
    }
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

/* ---------- `nesjb_render jukebox-sim`: drives core/src/jukebox.c with the real dumper (against a
 * pullable simulated cart) and the real player, one JSON line per event.
 * Reuses parse_hex, parse_writes, load_file and prg_of above. SPEC Part C, E7.
 *
 *   nesjb_render jukebox-sim DBFILE ROM0.nes [ROM1.nes ... ROM7.nes] < events
 * DBFILE lines: CRC32HEX PRG_SIZE MAPPER INITHEX PLAYHEX REG MAX_SECONDS TRACKS WRITES
 * Events:       IN ROM|junk PULL|- FF|RAND|LAST SEED,  OUT,  PREV,  PLAY,  NEXT,  RENDER CHUNKS
 */
#define SIM_BUF 0x80000u
#define SIM_CANARY 64
#define SIM_MAX_ROMS 8
#define SIM_MAX_DB 16
#define SIM_CHUNK 256
#define SIM_CANARY_BYTE(i) ((uint8_t)(0xA5 ^ (i)))

typedef struct {
    jb_cart_t c;
    uint8_t tracks[64];
    nsf_bank_write_t w[NSF_MAX_BANK_WRITES];
} sim_entry_t;

enum { EV_IN, EV_OUT, EV_PREV, EV_PLAY, EV_NEXT, EV_RENDER };
static const char *const k_ev_name[] = {"IN", "OUT", "PREV", "PLAY", "NEXT", "RENDER"};
static const char *const k_state_name[] = {"INSERT", "PLAYING", "PAUSED", "UNKNOWN", "ERROR"};

typedef struct {
    int kind;
    int rom;            /* -1 = junk */
    uint32_t pull;      /* CARTSIM_NEVER = '-' */
    int open_bus;
    uint32_t seed;
    uint32_t chunks;
} sim_event_t;

typedef struct {
    const uint8_t *prg[SIM_MAX_ROMS];
    size_t len[SIM_MAX_ROMS];
    int mapper[SIM_MAX_ROMS];
    int nroms;
    uint8_t junk[0x8000];
    uint8_t *buf;                 /* SIM_BUF bytes + SIM_CANARY canary bytes */
    nsf_player_t *player;
    int bound;
    unsigned violations;
    char actions[2048];
    size_t alen;
    const sim_event_t *ev;        /* the IN event whose dump is running */
    int dumped, pulled;
    long dump_n;
    uint32_t dump_crc, dump_reads;
} sim_t;

static void sim_act(sim_t *s, const char *fmt, ...)
{
    char item[64];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(item, sizeof item, fmt, ap);
    va_end(ap);
    if (s->alen + strlen(item) + 4 < sizeof s->actions)
        s->alen += (size_t)snprintf(s->actions + s->alen, sizeof s->actions - s->alen, "%s\"%s\"",
                                    s->alen ? ", " : "", item);
}

static void sim_violation(sim_t *s, const char *what)
{
    s->violations++;
    fprintf(stderr, "violation %u: %s\n", s->violations, what);
}

static void sim_check_canary(sim_t *s)
{
    int i, bad = 0;
    for (i = 0; i < SIM_CANARY; i++) {
        if (s->buf[SIM_BUF + i] != SIM_CANARY_BYTE(i)) bad = 1;
        s->buf[SIM_BUF + i] = SIM_CANARY_BYTE(i);
    }
    if (bad) sim_violation(s, "canary byte after the dump buffer changed");
}

static long op_dump(void *ctx, uint32_t *crc_out)
{
    sim_t *s = (sim_t *)ctx;
    const sim_event_t *e = s->ev;
    cartsim_t cs;
    cart_bus_t bus;
    const uint8_t *prg = e->rom < 0 ? s->junk : s->prg[e->rom];
    size_t len = e->rom < 0 ? sizeof s->junk : s->len[e->rom];
    int mapper = e->rom < 0 ? 0 : s->mapper[e->rom];
    long n;
    sim_act(s, "DUMP");
    if (s->bound) sim_violation(s, "dump while the player is bound to the dump buffer");
    cartsim_init(&cs, prg, len, mapper);
    cartsim_pull(&cs, e->pull, e->open_bus, e->seed);
    bus = cartsim_bus(&cs);
    n = cart_dump_prg(&bus, mapper, 0, s->buf, SIM_BUF);
    sim_check_canary(s);
    *crc_out = n > 0 ? crc32_buf(s->buf, (size_t)n) : 0;
    s->dumped = 1;
    s->dump_n = n;
    s->dump_crc = *crc_out;
    s->pulled = cartsim_pulled(&cs);
    s->dump_reads = cs.reads;
    return n;
}

static int op_open(void *ctx, const jb_cart_t *cart, size_t prg_len)
{
    sim_t *s = (sim_t *)ctx;
    nsf_cart_cfg_t cfg;
    int rc;
    memset(&cfg, 0, sizeof cfg);
    cfg.mapper = cart->mapper;
    cfg.init_addr = cart->init;
    cfg.play_addr = cart->play;
    cfg.song_reg = cart->song_reg;
    cfg.bank_writes = cart->bank_writes;
    cfg.n_bank_writes = cart->n_bank_writes;
    rc = nsf_open_cart_ex(s->player, s->buf, prg_len, &cfg, RATE);
    if (rc == NSF_OK) { s->bound = 1; sim_act(s, "OPEN ok"); }
    else sim_act(s, "OPEN err %d", rc);
    return rc;
}

static int op_start(void *ctx, int song)
{
    sim_t *s = (sim_t *)ctx;
    int rc;
    if (!s->bound) {
        sim_violation(s, "start while the player is not bound");
        rc = NSF_ERR_SONG;
    } else {
        rc = nsf_start_song(s->player, song);
    }
    if (rc == NSF_OK) sim_act(s, "START %d ok", song);
    else sim_act(s, "START %d err %d", song, rc);
    return rc;
}

static void op_stop(void *ctx)
{
    sim_t *s = (sim_t *)ctx;
    sim_act(s, "STOP");
    s->bound = 0;
}

static void op_beep(void *ctx, int kind)
{
    sim_act((sim_t *)ctx, kind == JB_BEEP_UNKNOWN ? "BEEP UNKNOWN" : kind == JB_BEEP_ERROR ? "BEEP ERROR" : "BEEP %d",
            kind);
}

/* Strict decimal in [lo, hi]. */
static int parse_dec(const char *s, unsigned long lo, unsigned long hi, unsigned long *out)
{
    unsigned long v = 0;
    if (!*s) return -1;
    for (; *s; s++) {
        unsigned long d;
        if (*s < '0' || *s > '9') return -1;
        d = (unsigned long)(*s - '0');
        /* d > hi first: hi - d would wrap when hi < 9 (e.g. a ROM index with few ROMs). */
        if (d > hi || v > (hi - d) / 10) return -1;
        v = v * 10 + d;
    }
    if (v < lo) return -1;
    *out = v;
    return 0;
}

static int parse_hex_tok(const char *s, int maxdigits, unsigned *out)
{
    return parse_hex(&s, maxdigits, "", out) || *s ? -1 : 0;
}

/* Split on spaces/tabs into at most max tokens; returns the count (max+1 if there are more). */
static int split(char *line, char **tok, int max)
{
    int n = 0;
    char *p = line;
    for (;;) {
        while (*p == ' ' || *p == '\t') p++;
        if (!*p) return n;
        if (n == max) return max + 1;
        tok[n++] = p;
        while (*p && *p != ' ' && *p != '\t') p++;
        if (*p) *p++ = 0;
    }
}

static void chomp(char *line)
{
    size_t n = strlen(line);
    while (n && (line[n - 1] == '\n' || line[n - 1] == '\r')) line[--n] = 0;
}

static int parse_db_line(char *line, sim_entry_t *e, char *err, size_t errlen)
{
    char *tok[9], *p;
    unsigned crc, init, play;
    unsigned long size, mapper, maxs, t;
    int n = split(line, tok, 9), nw;
    if (n != 9) { snprintf(err, errlen, "want 9 fields, got %s%d", n > 9 ? "more than " : "", n > 9 ? 9 : n); return -1; }
    if (parse_hex_tok(tok[0], 8, &crc)) { snprintf(err, errlen, "bad CRC32 '%s'", tok[0]); return -1; }
    if (parse_dec(tok[1], 1, 0xFFFFFFFFul, &size)) { snprintf(err, errlen, "bad PRG_SIZE '%s'", tok[1]); return -1; }
    if (parse_dec(tok[2], 0, 255, &mapper)) { snprintf(err, errlen, "bad MAPPER '%s'", tok[2]); return -1; }
    if (parse_hex_tok(tok[3], 4, &init)) { snprintf(err, errlen, "bad INIT '%s'", tok[3]); return -1; }
    if (parse_hex_tok(tok[4], 4, &play)) { snprintf(err, errlen, "bad PLAY '%s'", tok[4]); return -1; }
    if (strlen(tok[5]) != 1 || !strchr("AXYaxy", tok[5][0])) { snprintf(err, errlen, "bad REG '%s'", tok[5]); return -1; }
    if (parse_dec(tok[6], 1, 65535, &maxs)) { snprintf(err, errlen, "bad MAX_SECONDS '%s'", tok[6]); return -1; }
    memset(e, 0, sizeof *e);
    p = tok[7];
    for (;;) {
        char *comma = strchr(p, ',');
        if (comma) *comma = 0;
        if (e->c.track_count == 64 || parse_dec(p, 0, 255, &t)) {
            snprintf(err, errlen, "bad TRACKS item '%s' (want 1-64 decimals 0-255)", p);
            return -1;
        }
        e->tracks[e->c.track_count++] = (uint8_t)t;
        if (!comma) break;
        p = comma + 1;
    }
    nw = parse_writes(tok[8], e->w, err, errlen);
    if (nw < 0) return -1;
    e->c.crc32 = crc;
    e->c.prg_size = (uint32_t)size;
    e->c.mapper = (int)mapper;
    e->c.init = (uint16_t)init;
    e->c.play = (uint16_t)play;
    e->c.song_reg = (uint8_t)(toupper((unsigned char)tok[5][0]) == 'X' ? NSF_SONG_REG_X
                              : toupper((unsigned char)tok[5][0]) == 'Y' ? NSF_SONG_REG_Y : NSF_SONG_REG_A);
    e->c.max_seconds = (uint16_t)maxs;
    e->c.tracks = e->tracks;
    e->c.bank_writes = e->w;
    e->c.n_bank_writes = (uint8_t)nw;
    return 0;
}

static int parse_event(char *line, int nroms, sim_event_t *e, char *err, size_t errlen)
{
    char *tok[5];
    unsigned long v;
    int n = split(line, tok, 5), i;
    memset(e, 0, sizeof *e);
    if (n == 0) { snprintf(err, errlen, "empty event"); return -1; }
    for (i = 0; i < 6 && strcmp(tok[0], k_ev_name[i]); i++) {}
    if (i == 6) { snprintf(err, errlen, "unknown event '%s'", tok[0]); return -1; }
    e->kind = i;
    if (i == EV_IN) {
        if (n != 5) { snprintf(err, errlen, "IN wants ROM PULL OPENBUS SEED"); return -1; }
        if (!strcmp(tok[1], "junk")) e->rom = -1;
        else if (parse_dec(tok[1], 0, (unsigned long)nroms - 1, &v)) {
            snprintf(err, errlen, "bad ROM '%s' (want 0-%d or junk)", tok[1], nroms - 1);
            return -1;
        } else e->rom = (int)v;
        if (!strcmp(tok[2], "-")) e->pull = CARTSIM_NEVER;
        else if (parse_dec(tok[2], 0, CARTSIM_NEVER - 1, &v)) { snprintf(err, errlen, "bad PULL '%s'", tok[2]); return -1; }
        else e->pull = (uint32_t)v;
        if (!strcmp(tok[3], "FF")) e->open_bus = CARTSIM_OB_FF;
        else if (!strcmp(tok[3], "RAND")) e->open_bus = CARTSIM_OB_RAND;
        else if (!strcmp(tok[3], "LAST")) e->open_bus = CARTSIM_OB_LAST;
        else { snprintf(err, errlen, "bad OPENBUS '%s' (FF, RAND or LAST)", tok[3]); return -1; }
        if (parse_dec(tok[4], 0, 0xFFFFFFFFul, &v)) { snprintf(err, errlen, "bad SEED '%s'", tok[4]); return -1; }
        e->seed = (uint32_t)v;
        return 0;
    }
    if (i == EV_RENDER) {
        if (n != 2 || parse_dec(tok[1], 1, 100000, &v)) { snprintf(err, errlen, "RENDER wants CHUNKS 1-100000"); return -1; }
        e->chunks = (uint32_t)v;
        return 0;
    }
    if (n != 1) { snprintf(err, errlen, "%s takes no arguments", tok[0]); return -1; }
    return 0;
}

static void sim_emit(sim_t *s, const jb_t *jb, unsigned step, int kind, int is_auto, uint32_t rendered)
{
    int playing = jb->state == JB_PLAYING || jb->state == JB_PAUSED;
    printf("{\"step\": %u, \"ev\": \"%s\", \"auto\": %s, \"state\": \"%s\", \"track\": %d, \"song\": %d, "
           "\"tracks\": %d, \"track_samples\": %u, \"silence\": %.3f, \"bound\": %s, \"audio\": %s, "
           "\"rendered\": %u, \"actions\": [%s], \"violations\": %u",
           step, k_ev_name[kind], is_auto ? "true" : "false", k_state_name[jb->state], jb->track,
           playing ? jb->cart->tracks[jb->track] : -1, jb->cart ? jb->cart->track_count : 0,
           (unsigned)jb->track_samples, s->bound ? (double)nsf_silence_seconds(s->player) : 0.0,
           s->bound ? "true" : "false", jb_audio_running(jb) ? "true" : "false", (unsigned)rendered, s->actions,
           s->violations);
    if (kind == EV_IN) {
        if (s->dumped)
            printf(", \"dump\": {\"n\": %ld, \"crc32\": \"%08X\", \"pulled\": %s, \"reads\": %u}", s->dump_n,
                   s->dump_crc, s->pulled ? "true" : "false", (unsigned)s->dump_reads);
        else
            printf(", \"dump\": null");
    }
    printf("}\n");
    s->alen = 0;
    s->actions[0] = 0;
}

static int jukebox_sim(int argc, char **argv)
{
    static sim_entry_t db[SIM_MAX_DB];
    static jb_cart_t carts[SIM_MAX_DB];
    static nsf_player_t player;
    static sim_t s;
    static int16_t chunk[SIM_CHUNK];
    sim_event_t *ev = NULL;
    size_t nev = 0, cap = 0;
    unsigned ndb = 0, i, step = 0, lineno = 0;
    char line[512], err[128];
    jb_ops_t ops;
    jb_t jb;
    FILE *f;
    int r;

    if (argc < 4 || argc > 3 + SIM_MAX_ROMS) {
        fprintf(stderr, "usage: nesjb_render jukebox-sim DBFILE ROM0.nes [ROM1.nes ... ROM7.nes] < events\n");
        return 2;
    }
    f = fopen(argv[2], "r");
    if (!f) { fprintf(stderr, "cannot open %s\n", argv[2]); return 2; }
    while (fgets(line, sizeof line, f)) {
        char *p = line;
        lineno++;
        chomp(line);
        while (*p == ' ' || *p == '\t') p++;
        if (!*p || *p == '#') continue;
        if (ndb == SIM_MAX_DB) { fprintf(stderr, "%s:%u: more than %d entries\n", argv[2], lineno, SIM_MAX_DB); fclose(f); return 2; }
        if (parse_db_line(p, &db[ndb], err, sizeof err)) { fprintf(stderr, "%s:%u: %s\n", argv[2], lineno, err); fclose(f); return 2; }
        carts[ndb] = db[ndb].c;
        ndb++;
    }
    fclose(f);

    memset(&s, 0, sizeof s);
    s.nroms = argc - 3;
    for (r = 0; r < s.nroms; r++) {
        size_t len = 0;
        uint8_t *file = load_file(argv[3 + r], &len);
        if (!file) return 2;
        s.prg[r] = prg_of(file, len, &s.len[r], &s.mapper[r]);
        if (!s.prg[r]) { fprintf(stderr, "%s: truncated iNES file\n", argv[3 + r]); return 2; }
        if (!cart_mapper_supported(s.mapper[r])) {
            fprintf(stderr, "%s: the dumper has no mapper %d\n", argv[3 + r], s.mapper[r]);
            return 2;
        }
    }

    lineno = 0;
    while (fgets(line, sizeof line, stdin)) {
        char *p = line;
        lineno++;
        chomp(line);
        while (*p == ' ' || *p == '\t') p++;
        if (!*p) continue;
        if (nev == cap) {
            sim_event_t *grown;
            cap = cap ? cap * 2 : 64;
            grown = (sim_event_t *)realloc(ev, cap * sizeof *ev);
            if (!grown) { free(ev); fprintf(stderr, "out of memory\n"); return 2; }
            ev = grown;
        }
        if (parse_event(p, s.nroms, &ev[nev], err, sizeof err)) {
            fprintf(stderr, "stdin:%u: %s\n", lineno, err);
            free(ev);
            return 2;
        }
        nev++;
    }

    s.buf = (uint8_t *)malloc(SIM_BUF + SIM_CANARY);
    if (!s.buf) { free(ev); fprintf(stderr, "out of memory\n"); return 2; }
    memset(s.buf, 0, SIM_BUF);
    for (r = 0; r < SIM_CANARY; r++) s.buf[SIM_BUF + r] = SIM_CANARY_BYTE(r);
    s.player = &player;
    ops.ctx = &s; ops.dump = op_dump; ops.open = op_open; ops.start = op_start; ops.stop = op_stop; ops.beep = op_beep;
    jb_init(&jb, &ops, carts, ndb, RATE);

    for (i = 0; i < nev; i++) {
        const sim_event_t *e = &ev[i];
        uint32_t rendered = 0, c;
        s.dumped = 0;
        switch (e->kind) {
        case EV_IN:
            if (e->rom < 0) {
                uint32_t x = e->seed ? e->seed : 1;
                size_t k;
                for (k = 0; k < sizeof s.junk; k++) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; s.junk[k] = (uint8_t)x; }
            }
            s.ev = e;
            jb_cart_in(&jb);
            break;
        case EV_OUT: jb_cart_out(&jb); break;
        case EV_PREV: jb_button(&jb, JB_BTN_PREV); break;
        case EV_PLAY: jb_button(&jb, JB_BTN_PLAY); break;
        case EV_NEXT: jb_button(&jb, JB_BTN_NEXT); break;
        default: /* EV_RENDER */
            for (c = 0; c < e->chunks && jb_audio_running(&jb); c++) {
                if (!s.bound) { sim_violation(&s, "render while the player is not bound"); break; }
                nsf_render(s.player, chunk, SIM_CHUNK);
                rendered += SIM_CHUNK;
                jb_rendered(&jb, SIM_CHUNK, nsf_silence_seconds(s.player));
            }
            break;
        }
        sim_check_canary(&s);
        sim_emit(&s, &jb, step++, e->kind, 0, rendered);
        if (e->kind == EV_IN && s.dumped && s.pulled) {
            /* the slot's sense line reports the pull, as cartbus_inserted() would on the board */
            jb_cart_out(&jb);
            sim_emit(&s, &jb, step++, EV_OUT, 1, 0);
        }
    }
    fflush(stdout);
    free(ev);
    free(s.buf);
    return 0;
}

int main(int argc, char **argv)
{
    static nsf_player_t player;
    size_t len = 0, prg_len = 0;
    uint8_t *file;
    const uint8_t *prg;
    int mapper = 0;

    /* before load_file(argv[2]): DBFILE is a text file, not a ROM */
    if (argc >= 2 && !strcmp(argv[1], "jukebox-sim")) return jukebox_sim(argc, argv);
    if (argc < 3) {
        fprintf(stderr, "usage: nesjb_render nsf|cart|info|dump-sim|jukebox-sim ... (see source header)\n");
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

    if (!strcmp(argv[1], "cart") && argc >= 9 && argc <= 11) {
        char r = argv[5][0];
        nsf_bank_write_t writes[NSF_MAX_BANK_WRITES];
        nsf_cart_cfg_t cfg;
        int rc;
        memset(&cfg, 0, sizeof cfg);
        cfg.song_reg = (r == 'X' || r == 'x') ? NSF_SONG_REG_X : (r == 'Y' || r == 'y') ? NSF_SONG_REG_Y : NSF_SONG_REG_A;
        cfg.init_addr = (uint16_t)strtoul(argv[3], NULL, 16);
        cfg.play_addr = (uint16_t)strtoul(argv[4], NULL, 16);
        /* No MAPPER argument: a banked iNES header picks its mapper; anything else runs as NROM, as before. */
        cfg.mapper = (mapper == 1 || mapper == 2 || mapper == 4) ? mapper : 0;
        if (argc >= 10) {
            cfg.mapper = parse_mapper(argv[9]);
            if (cfg.mapper < 0) {
                fprintf(stderr, "bad MAPPER '%s': use 0, 1 (MMC1), 2 (UxROM) or 4 (MMC3)\n", argv[9]);
                return 2;
            }
        }
        if (argc == 11) {
            char err[96];
            int n = parse_writes(argv[10], writes, err, sizeof err);
            if (n < 0) {
                fprintf(stderr, "bad WRITES '%s': %s (want ADDR=VAL,... in hex, or -)\n", argv[10], err);
                return 2;
            }
            cfg.bank_writes = writes;
            cfg.n_bank_writes = (uint8_t)n;
        }
        rc = nsf_open_cart_ex(&player, prg, prg_len, &cfg, RATE);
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
