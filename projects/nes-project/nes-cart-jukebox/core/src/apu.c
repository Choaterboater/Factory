/* apu.c - NES 2A03 APU. See apu.h. */
#include "apu.h"
#include <string.h>

static const uint8_t k_length[32] = {
    10, 254, 20, 2, 40, 4, 80, 6, 160, 8, 60, 10, 14, 12, 26, 14,
    12, 16, 24, 18, 48, 20, 96, 22, 192, 24, 72, 26, 16, 28, 32, 30
};
static const uint8_t k_duty[4][8] = {
    {0, 1, 0, 0, 0, 0, 0, 0},
    {0, 1, 1, 0, 0, 0, 0, 0},
    {0, 1, 1, 1, 1, 0, 0, 0},
    {1, 0, 0, 1, 1, 1, 1, 1}
};
static const uint8_t k_tri[32] = {
    15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0,
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
};
static const uint16_t k_noise_period[16] = {
    4, 8, 16, 32, 64, 96, 128, 160, 202, 254, 380, 508, 762, 1016, 2034, 4068
};
static const uint16_t k_dmc_rate[16] = {
    428, 380, 340, 320, 286, 254, 226, 214, 190, 160, 142, 128, 106, 84, 72, 54
};

static float k_pulse_mix[31];
static float k_tnd_mix[203];
static int k_mix_ready;

static void build_mix_tables(void)
{
    int i;
    if (k_mix_ready) return;
    k_pulse_mix[0] = 0.0f;
    for (i = 1; i < 31; i++) k_pulse_mix[i] = 95.52f / (8128.0f / (float)i + 100.0f);
    k_tnd_mix[0] = 0.0f;
    for (i = 1; i < 203; i++) k_tnd_mix[i] = 163.67f / (24329.0f / (float)i + 100.0f);
    k_mix_ready = 1;
}

void apu_init(apu_t *a, uint32_t sample_rate, apu_dmc_read_fn dmc_read, void *ctx)
{
    build_mix_tables();
    memset(a, 0, sizeof(*a));
    a->p1.ones_complement = 1;
    a->noise.lfsr = 1;
    a->noise.timer_period = k_noise_period[0];
    a->dmc.rate = k_dmc_rate[0];
    a->dmc.timer = a->dmc.rate;
    a->dmc.bits_left = 8;
    a->dmc.silence = 1;
    a->dmc_read = dmc_read;
    a->dmc_ctx = ctx;
    a->sample_rate = sample_rate;
    a->cpu_hz = APU_CPU_HZ_NTSC;
    /* one-pole DC blocker around 30 Hz */
    a->hp_coef = 1.0f - (6.2831853f * 30.0f / (float)sample_rate);
    a->gain = 40000.0f;
}

/* ---------- envelope / sweep / length helpers ---------- */

static void env_clock(uint8_t *start, uint8_t *div, uint8_t *decay, uint8_t period, uint8_t loop)
{
    if (*start) {
        *start = 0; *decay = 15; *div = period;
    } else if (*div == 0) {
        *div = period;
        if (*decay) (*decay)--;
        else if (loop) *decay = 15;
    } else {
        (*div)--;
    }
}

static uint16_t sweep_target(const apu_pulse_t *p)
{
    uint16_t change = (uint16_t)(p->timer_period >> p->sweep_shift);
    if (p->sweep_neg) {
        int t = (int)p->timer_period - (int)change - (p->ones_complement ? 1 : 0);
        return (uint16_t)(t < 0 ? 0 : t);
    }
    return (uint16_t)(p->timer_period + change);
}

static int pulse_muted(const apu_pulse_t *p)
{
    return p->timer_period < 8 || (!p->sweep_neg && sweep_target(p) > 0x7FF);
}

static void sweep_clock(apu_pulse_t *p)
{
    if (p->sweep_div == 0 && p->sweep_en && p->sweep_shift && !pulse_muted(p))
        p->timer_period = sweep_target(p);
    if (p->sweep_div == 0 || p->sweep_reload) {
        p->sweep_div = p->sweep_period;
        p->sweep_reload = 0;
    } else {
        p->sweep_div--;
    }
}

static void quarter_frame(apu_t *a)
{
    env_clock(&a->p1.env_start, &a->p1.env_div, &a->p1.env_decay, a->p1.env_period, a->p1.env_loop);
    env_clock(&a->p2.env_start, &a->p2.env_div, &a->p2.env_decay, a->p2.env_period, a->p2.env_loop);
    env_clock(&a->noise.env_start, &a->noise.env_div, &a->noise.env_decay, a->noise.env_period, a->noise.env_loop);
    if (a->tri.reload_flag) a->tri.linear = a->tri.linear_reload;
    else if (a->tri.linear) a->tri.linear--;
    if (!a->tri.control) a->tri.reload_flag = 0;
}

static void half_frame(apu_t *a)
{
    if (a->p1.length && !a->p1.env_loop) a->p1.length--;
    if (a->p2.length && !a->p2.env_loop) a->p2.length--;
    if (a->tri.length && !a->tri.control) a->tri.length--;
    if (a->noise.length && !a->noise.env_loop) a->noise.length--;
    sweep_clock(&a->p1);
    sweep_clock(&a->p2);
}

/* ---------- register interface ---------- */

static void pulse_write(apu_pulse_t *p, int reg, uint8_t v)
{
    switch (reg) {
    case 0:
        p->duty = v >> 6; p->env_loop = (v >> 5) & 1; p->env_const = (v >> 4) & 1;
        p->env_period = v & 15; break;
    case 1:
        p->sweep_en = v >> 7; p->sweep_period = (v >> 4) & 7; p->sweep_neg = (v >> 3) & 1;
        p->sweep_shift = v & 7; p->sweep_reload = 1; break;
    case 2:
        p->timer_period = (uint16_t)((p->timer_period & 0x700) | v); break;
    default:
        p->timer_period = (uint16_t)((p->timer_period & 0xFF) | ((v & 7) << 8));
        if (p->enabled) p->length = k_length[v >> 3];
        p->seq = 0; p->env_start = 1; break;
    }
}

static void dmc_restart(apu_dmc_t *d)
{
    d->cur_addr = d->sample_addr;
    d->bytes_left = d->sample_len;
}

void apu_write(apu_t *a, uint16_t addr, uint8_t v)
{
    switch (addr) {
    case 0x4000: case 0x4001: case 0x4002: case 0x4003: pulse_write(&a->p1, addr & 3, v); break;
    case 0x4004: case 0x4005: case 0x4006: case 0x4007: pulse_write(&a->p2, addr & 3, v); break;
    case 0x4008: a->tri.control = v >> 7; a->tri.linear_reload = v & 0x7F; break;
    case 0x400A: a->tri.timer_period = (uint16_t)((a->tri.timer_period & 0x700) | v); break;
    case 0x400B:
        a->tri.timer_period = (uint16_t)((a->tri.timer_period & 0xFF) | ((v & 7) << 8));
        if (a->tri.enabled) a->tri.length = k_length[v >> 3];
        a->tri.reload_flag = 1; break;
    case 0x400C:
        a->noise.env_loop = (v >> 5) & 1; a->noise.env_const = (v >> 4) & 1;
        a->noise.env_period = v & 15; break;
    case 0x400E: a->noise.mode = v >> 7; a->noise.timer_period = k_noise_period[v & 15]; break;
    case 0x400F:
        if (a->noise.enabled) a->noise.length = k_length[v >> 3];
        a->noise.env_start = 1; break;
    case 0x4010:
        a->dmc.irq_en = v >> 7; a->dmc.loop = (v >> 6) & 1; a->dmc.rate = k_dmc_rate[v & 15];
        if (!a->dmc.irq_en) a->dmc.irq_flag = 0;
        break;
    case 0x4011: a->dmc.output = v & 0x7F; break;
    case 0x4012: a->dmc.sample_addr = (uint16_t)(0xC000 + v * 64); break;
    case 0x4013: a->dmc.sample_len = (uint16_t)(v * 16 + 1); break;
    case 0x4015:
        a->p1.enabled = v & 1;
        a->p2.enabled = (v >> 1) & 1;
        a->tri.enabled = (v >> 2) & 1;
        a->noise.enabled = (v >> 3) & 1;
        if (!a->p1.enabled) a->p1.length = 0;
        if (!a->p2.enabled) a->p2.length = 0;
        if (!a->tri.enabled) a->tri.length = 0;
        if (!a->noise.enabled) a->noise.length = 0;
        a->dmc.enabled = (v >> 4) & 1;
        if (!a->dmc.enabled) a->dmc.bytes_left = 0;
        else if (a->dmc.bytes_left == 0) dmc_restart(&a->dmc);
        a->dmc.irq_flag = 0;
        break;
    case 0x4017:
        a->frame_mode5 = v >> 7;
        a->frame_irq_inhibit = (v >> 6) & 1;
        if (a->frame_irq_inhibit) a->frame_irq = 0;
        a->frame_cycle = 0;
        if (a->frame_mode5) { quarter_frame(a); half_frame(a); }
        break;
    default: break;
    }
}

uint8_t apu_read_status(apu_t *a)
{
    uint8_t s = 0;
    if (a->p1.length) s |= 0x01;
    if (a->p2.length) s |= 0x02;
    if (a->tri.length) s |= 0x04;
    if (a->noise.length) s |= 0x08;
    if (a->dmc.bytes_left) s |= 0x10;
    if (a->frame_irq) s |= 0x40;
    if (a->dmc.irq_flag) s |= 0x80;
    a->frame_irq = 0;
    return s;
}

/* ---------- clocking ---------- */

static void frame_step(apu_t *a)
{
    uint32_t fc = ++a->frame_cycle;
    if (fc == 7457 || fc == 22371) {
        quarter_frame(a);
    } else if (fc == 14913) {
        quarter_frame(a); half_frame(a);
    } else if (!a->frame_mode5 && fc == 29829) {
        quarter_frame(a); half_frame(a);
        if (!a->frame_irq_inhibit) a->frame_irq = 1;
    } else if (!a->frame_mode5 && fc >= 29830) {
        a->frame_cycle = 0;
    } else if (a->frame_mode5 && fc == 37281) {
        quarter_frame(a); half_frame(a);
    } else if (a->frame_mode5 && fc >= 37282) {
        a->frame_cycle = 0;
    }
}

static void pulse_tick(apu_pulse_t *p)
{
    if (p->timer == 0) { p->timer = p->timer_period; p->seq = (uint8_t)((p->seq + 1) & 7); }
    else p->timer--;
}

static uint8_t pulse_out(const apu_pulse_t *p)
{
    if (!p->length || pulse_muted(p) || !k_duty[p->duty][p->seq]) return 0;
    return p->env_const ? p->env_period : p->env_decay;
}

static void dmc_tick(apu_t *a)
{
    apu_dmc_t *d = &a->dmc;
    if (!d->buffer_full && d->bytes_left) {
        d->buffer = a->dmc_read ? a->dmc_read(a->dmc_ctx, d->cur_addr) : 0;
        d->buffer_full = 1;
        d->cur_addr = (uint16_t)(d->cur_addr == 0xFFFF ? 0x8000 : d->cur_addr + 1);
        if (--d->bytes_left == 0) {
            if (d->loop) dmc_restart(d);
            else if (d->irq_en) d->irq_flag = 1;
        }
    }
    if (d->timer > 1) { d->timer--; return; }
    d->timer = d->rate;
    if (!d->silence) {
        if (d->shift & 1) { if (d->output <= 125) d->output += 2; }
        else if (d->output >= 2) d->output -= 2;
    }
    d->shift >>= 1;
    if (--d->bits_left == 0) {
        d->bits_left = 8;
        if (d->buffer_full) { d->silence = 0; d->shift = d->buffer; d->buffer_full = 0; }
        else d->silence = 1;
    }
}

static void emit(apu_t *a, float x)
{
    float y = x - a->hp_prev_in + a->hp_coef * a->hp_prev_out;
    float s;
    int v;
    a->hp_prev_in = x;
    a->hp_prev_out = y;
    s = y * a->gain;
    v = (int)(s >= 0 ? s + 0.5f : s - 0.5f);
    if (v > 32767) v = 32767;
    if (v < -32768) v = -32768;
    if (a->ring_w - a->ring_r >= APU_RING_SIZE) a->ring_r++; /* drop oldest on overflow */
    a->ring[a->ring_w & (APU_RING_SIZE - 1)] = (int16_t)v;
    a->ring_w++;
}

void apu_run(apu_t *a, uint32_t cycles)
{
    while (cycles--) {
        uint8_t p1, p2, t = 0, n = 0;

        frame_step(a);

        /* triangle: every CPU cycle; freeze ultrasonic periods to avoid hiss */
        if (a->tri.timer == 0) {
            a->tri.timer = a->tri.timer_period;
            if (a->tri.length && a->tri.linear && a->tri.timer_period >= 2)
                a->tri.seq = (uint8_t)((a->tri.seq + 1) & 31);
        } else {
            a->tri.timer--;
        }

        a->odd ^= 1;
        if (a->odd) {
            pulse_tick(&a->p1);
            pulse_tick(&a->p2);
            if (a->noise.timer == 0) {
                uint16_t fb;
                a->noise.timer = (uint16_t)(a->noise.timer_period / 2 - 1);
                fb = (uint16_t)((a->noise.lfsr ^ (a->noise.lfsr >> (a->noise.mode ? 6 : 1))) & 1);
                a->noise.lfsr = (uint16_t)((a->noise.lfsr >> 1) | (fb << 14));
            } else {
                a->noise.timer--;
            }
        }
        dmc_tick(a);

        p1 = pulse_out(&a->p1);
        p2 = pulse_out(&a->p2);
        t = k_tri[a->tri.seq];
        if (a->noise.length && !(a->noise.lfsr & 1))
            n = a->noise.env_const ? a->noise.env_period : a->noise.env_decay;

        a->mix_acc += k_pulse_mix[p1 + p2] + k_tnd_mix[3 * t + 2 * n + a->dmc.output];
        a->mix_n++;

        a->rs_acc += a->sample_rate;
        if (a->rs_acc >= a->cpu_hz) {
            a->rs_acc -= a->cpu_hz;
            emit(a, a->mix_acc / (float)a->mix_n);
            a->mix_acc = 0.0f;
            a->mix_n = 0;
        }
    }
}

size_t apu_samples_available(const apu_t *a) { return (size_t)(a->ring_w - a->ring_r); }

size_t apu_take_samples(apu_t *a, int16_t *out, size_t max)
{
    size_t n = 0;
    while (n < max && a->ring_r != a->ring_w) {
        out[n++] = a->ring[a->ring_r & (APU_RING_SIZE - 1)];
        a->ring_r++;
    }
    return n;
}
