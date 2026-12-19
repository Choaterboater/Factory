/* cpu6502.h - Ricoh 2A03 CPU core (6502 without decimal mode).
 *
 * Instruction-level, cycle-counted. Implements every official opcode plus the
 * stable unofficial ones used by commercial NES code and nestest.
 * Portable C99, no allocation; used by both the ESP32 firmware and host tools.
 */
#ifndef NESJB_CPU6502_H
#define NESJB_CPU6502_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum {
    CPU_FLAG_C = 0x01,
    CPU_FLAG_Z = 0x02,
    CPU_FLAG_I = 0x04,
    CPU_FLAG_D = 0x08,
    CPU_FLAG_B = 0x10,
    CPU_FLAG_U = 0x20,
    CPU_FLAG_V = 0x40,
    CPU_FLAG_N = 0x80
};

typedef uint8_t (*cpu_read_fn)(void *ctx, uint16_t addr);
typedef void (*cpu_write_fn)(void *ctx, uint16_t addr, uint8_t value);

typedef struct cpu6502 {
    uint16_t pc;
    uint8_t a, x, y, s, p;
    uint64_t cycles;   /* total CPU cycles executed */
    int jammed;        /* set when a KIL/JAM opcode executes */
    uint8_t rmw_second; /* 1 only during the second (modified-value) write of a memory RMW instruction */
    void *ctx;
    cpu_read_fn read;
    cpu_write_fn write;
} cpu6502_t;

/* Bind memory callbacks and zero registers. */
void cpu_init(cpu6502_t *c, void *ctx, cpu_read_fn rd, cpu_write_fn wr);
/* Power-on/reset: S=$FD, P=$24, PC from $FFFC, 7 cycles. */
void cpu_reset(cpu6502_t *c);
/* Execute one instruction; returns the cycles it took. */
int cpu_step(cpu6502_t *c);
/* Service an NMI (7 cycles). */
void cpu_nmi(cpu6502_t *c);
/* Service an IRQ if I flag is clear; returns cycles (0 if masked). */
int cpu_irq(cpu6502_t *c);
/* Push a 16-bit value (used by the NSF driver to fake JSR returns). */
void cpu_push16(cpu6502_t *c, uint16_t v);

#ifdef __cplusplus
}
#endif
#endif
