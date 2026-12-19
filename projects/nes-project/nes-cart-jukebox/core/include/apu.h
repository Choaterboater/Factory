/* apu.h - NES 2A03 audio processing unit (NTSC).
 *
 * Two pulse channels, triangle, noise and DMC, frame sequencer, and the
 * non-linear mixer. Clocked per CPU cycle and resampled to a host rate
 * (box-filter decimation + DC-blocking high-pass), output as mono int16.
 */
#ifndef NESJB_APU_H
#define NESJB_APU_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define APU_CPU_HZ_NTSC 1789773u
#define APU_RING_SIZE 4096u /* power of two */

typedef uint8_t (*apu_dmc_read_fn)(void *ctx, uint16_t addr);

typedef struct {
    uint8_t enabled, duty, seq;
    uint8_t env_loop, env_const, env_period, env_div, env_decay, env_start;
    uint8_t sweep_en, sweep_period, sweep_neg, sweep_shift, sweep_div, sweep_reload;
    uint16_t timer_period, timer;
    uint8_t length;
    uint8_t ones_complement; /* pulse 1 negates with one's complement */
} apu_pulse_t;

typedef struct {
    uint8_t enabled, control, linear_reload, linear, reload_flag, seq, length;
    uint16_t timer_period, timer;
} apu_triangle_t;

typedef struct {
    uint8_t enabled, mode, length;
    uint8_t env_loop, env_const, env_period, env_div, env_decay, env_start;
    uint16_t lfsr, timer_period, timer;
} apu_noise_t;

typedef struct {
    uint8_t enabled, irq_en, loop, irq_flag;
    uint16_t rate, timer;
    uint8_t output;          /* 7-bit DAC */
    uint16_t sample_addr, sample_len;
    uint16_t cur_addr, bytes_left;
    uint8_t shift, bits_left, buffer, buffer_full, silence;
} apu_dmc_t;

typedef struct apu {
    apu_pulse_t p1, p2;
    apu_triangle_t tri;
    apu_noise_t noise;
    apu_dmc_t dmc;

    uint8_t frame_mode5, frame_irq_inhibit, frame_irq;
    uint32_t frame_cycle;
    uint8_t odd;             /* pulse/noise run on APU (half) cycles */

    apu_dmc_read_fn dmc_read;
    void *dmc_ctx;

    /* resampler */
    uint32_t sample_rate, cpu_hz, rs_acc;
    float mix_acc;
    uint32_t mix_n;
    float hp_prev_in, hp_prev_out, hp_coef;

    int16_t ring[APU_RING_SIZE];
    uint32_t ring_w, ring_r;
    float gain;
} apu_t;

void apu_init(apu_t *a, uint32_t sample_rate, apu_dmc_read_fn dmc_read, void *ctx);
void apu_write(apu_t *a, uint16_t addr, uint8_t v);   /* $4000-$4017 */
uint8_t apu_read_status(apu_t *a);                      /* $4015 */
void apu_run(apu_t *a, uint32_t cpu_cycles);
size_t apu_samples_available(const apu_t *a);
size_t apu_take_samples(apu_t *a, int16_t *out, size_t max);

#ifdef __cplusplus
}
#endif
#endif
