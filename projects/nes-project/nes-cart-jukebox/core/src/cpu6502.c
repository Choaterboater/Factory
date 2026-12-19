/* cpu6502.c - 2A03 CPU core. See cpu6502.h. */
#include "cpu6502.h"

enum { M_IMP, M_ACC, M_IMM, M_ZP, M_ZPX, M_ZPY, M_ABS, M_ABX, M_ABY, M_IND, M_IZX, M_IZY, M_REL };

static const uint8_t k_cycles[256] = {
    /*      0 1 2 3 4 5 6 7 8 9 A B C D E F */
    /* 0 */ 7,6,2,8,3,3,5,5,3,2,2,2,4,4,6,6,
    /* 1 */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    /* 2 */ 6,6,2,8,3,3,5,5,4,2,2,2,4,4,6,6,
    /* 3 */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    /* 4 */ 6,6,2,8,3,3,5,5,3,2,2,2,3,4,6,6,
    /* 5 */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    /* 6 */ 6,6,2,8,3,3,5,5,4,2,2,2,5,4,6,6,
    /* 7 */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    /* 8 */ 2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4,
    /* 9 */ 2,6,2,6,4,4,4,4,2,5,2,5,5,5,5,5,
    /* A */ 2,6,2,6,3,3,3,3,2,2,2,2,4,4,4,4,
    /* B */ 2,5,2,5,4,4,4,4,2,4,2,4,4,4,4,4,
    /* C */ 2,6,2,8,3,3,5,5,2,2,2,2,4,4,6,6,
    /* D */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
    /* E */ 2,6,2,8,3,3,5,5,2,2,2,2,4,4,6,6,
    /* F */ 2,5,2,8,4,4,6,6,2,4,2,7,4,4,7,7,
};

/* Addressing mode follows the regular 6502 opcode matrix. */
static int mode_of(uint8_t op)
{
    int row = op >> 4, col = op & 0x0F, odd = row & 1;
    switch (col) {
    case 0x0:
        if (odd) return M_REL;
        if (op == 0x20) return M_ABS;
        return row >= 8 ? M_IMM : M_IMP;
    case 0x1: case 0x3: return odd ? M_IZY : M_IZX;
    case 0x2: return (!odd && row >= 8) ? M_IMM : M_IMP;
    case 0x4: case 0x5: return odd ? M_ZPX : M_ZP;
    case 0x6: case 0x7:
        if (op == 0x96 || op == 0x97 || op == 0xB6 || op == 0xB7) return M_ZPY;
        return odd ? M_ZPX : M_ZP;
    case 0x8: return M_IMP;
    case 0x9: case 0xB: return odd ? M_ABY : M_IMM;
    case 0xA: return (!odd && row < 8) ? M_ACC : M_IMP;
    case 0xC:
        if (op == 0x6C) return M_IND;
        return odd ? M_ABX : M_ABS;
    case 0xD: return odd ? M_ABX : M_ABS;
    default: /* E, F */
        if (op == 0x9E || op == 0x9F || op == 0xBE || op == 0xBF) return M_ABY;
        return odd ? M_ABX : M_ABS;
    }
}

static uint8_t k_mode[256];
static int k_mode_ready;

#define RD(a) c->read(c->ctx, (uint16_t)(a))
#define WR(a, v) c->write(c->ctx, (uint16_t)(a), (uint8_t)(v))
/* Memory read-modify-write: the 6502 writes the unmodified value back, then the new one.
 * rmw_second flags the second write so a mapper (MMC1) can ignore it. */
#define RMW_WR(a, old, v) do { WR(a, old); c->rmw_second = 1; WR(a, v); c->rmw_second = 0; } while (0)

void cpu_init(cpu6502_t *c, void *ctx, cpu_read_fn rd, cpu_write_fn wr)
{
    int i;
    if (!k_mode_ready) {
        for (i = 0; i < 256; i++) k_mode[i] = (uint8_t)mode_of((uint8_t)i);
        k_mode_ready = 1;
    }
    c->pc = 0; c->a = c->x = c->y = 0; c->s = 0xFD; c->p = 0x24;
    c->cycles = 0; c->jammed = 0; c->rmw_second = 0;
    c->ctx = ctx; c->read = rd; c->write = wr;
}

static void push(cpu6502_t *c, uint8_t v) { WR(0x100 | c->s, v); c->s--; }
static uint8_t pull(cpu6502_t *c) { c->s++; return RD(0x100 | c->s); }
void cpu_push16(cpu6502_t *c, uint16_t v) { push(c, (uint8_t)(v >> 8)); push(c, (uint8_t)v); }
static uint16_t pull16(cpu6502_t *c) { uint16_t lo = pull(c); return (uint16_t)(lo | (pull(c) << 8)); }
static uint16_t rd16(cpu6502_t *c, uint16_t a) { return (uint16_t)(RD(a) | (RD(a + 1) << 8)); }

void cpu_reset(cpu6502_t *c)
{
    c->s = 0xFD; c->p = 0x24; c->jammed = 0;
    c->pc = rd16(c, 0xFFFC);
    c->cycles += 7;
}

void cpu_nmi(cpu6502_t *c)
{
    cpu_push16(c, c->pc);
    push(c, (uint8_t)((c->p & ~CPU_FLAG_B) | CPU_FLAG_U));
    c->p |= CPU_FLAG_I;
    c->pc = rd16(c, 0xFFFA);
    c->cycles += 7;
}

int cpu_irq(cpu6502_t *c)
{
    if (c->p & CPU_FLAG_I) return 0;
    cpu_push16(c, c->pc);
    push(c, (uint8_t)((c->p & ~CPU_FLAG_B) | CPU_FLAG_U));
    c->p |= CPU_FLAG_I;
    c->pc = rd16(c, 0xFFFE);
    c->cycles += 7;
    return 7;
}

static void setzn(cpu6502_t *c, uint8_t v)
{
    c->p = (uint8_t)((c->p & ~(CPU_FLAG_Z | CPU_FLAG_N)) | (v ? 0 : CPU_FLAG_Z) | (v & 0x80));
}

static void adc(cpu6502_t *c, uint8_t v)
{
    unsigned sum = (unsigned)c->a + v + (c->p & CPU_FLAG_C);
    uint8_t r = (uint8_t)sum;
    c->p &= (uint8_t)~(CPU_FLAG_C | CPU_FLAG_V);
    if (sum > 0xFF) c->p |= CPU_FLAG_C;
    if (~(c->a ^ v) & (c->a ^ r) & 0x80) c->p |= CPU_FLAG_V;
    c->a = r;
    setzn(c, r);
}

static void cmp(cpu6502_t *c, uint8_t reg, uint8_t v)
{
    uint8_t r = (uint8_t)(reg - v);
    c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (reg >= v ? CPU_FLAG_C : 0));
    setzn(c, r);
}

static uint8_t asl(cpu6502_t *c, uint8_t v)
{
    c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (v >> 7));
    v = (uint8_t)(v << 1); setzn(c, v); return v;
}
static uint8_t lsr(cpu6502_t *c, uint8_t v)
{
    c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (v & 1));
    v >>= 1; setzn(c, v); return v;
}
static uint8_t rol(cpu6502_t *c, uint8_t v)
{
    uint8_t cin = c->p & CPU_FLAG_C;
    c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (v >> 7));
    v = (uint8_t)((v << 1) | cin); setzn(c, v); return v;
}
static uint8_t ror(cpu6502_t *c, uint8_t v)
{
    uint8_t cin = (uint8_t)((c->p & CPU_FLAG_C) << 7);
    c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (v & 1));
    v = (uint8_t)((v >> 1) | cin); setzn(c, v); return v;
}

int cpu_step(cpu6502_t *c)
{
    uint8_t op, v, t, o;
    uint16_t ea = 0, base;
    int mode, cyc, cross = 0;

    if (c->jammed) { c->cycles += 2; return 2; }

    op = RD(c->pc++);
    mode = k_mode[op];
    cyc = k_cycles[op];

    switch (mode) {
    case M_IMM: ea = c->pc++; break;
    case M_ZP: ea = RD(c->pc++); break;
    case M_ZPX: ea = (uint8_t)(RD(c->pc++) + c->x); break;
    case M_ZPY: ea = (uint8_t)(RD(c->pc++) + c->y); break;
    case M_ABS: ea = rd16(c, c->pc); c->pc += 2; break;
    case M_ABX: base = rd16(c, c->pc); c->pc += 2; ea = (uint16_t)(base + c->x);
        cross = (base ^ ea) & 0xFF00; break;
    case M_ABY: base = rd16(c, c->pc); c->pc += 2; ea = (uint16_t)(base + c->y);
        cross = (base ^ ea) & 0xFF00; break;
    case M_IND: base = rd16(c, c->pc); c->pc += 2;
        ea = (uint16_t)(RD(base) | (RD((base & 0xFF00) | ((base + 1) & 0xFF)) << 8)); break;
    case M_IZX: t = (uint8_t)(RD(c->pc++) + c->x);
        ea = (uint16_t)(RD(t) | (RD((uint8_t)(t + 1)) << 8)); break;
    case M_IZY: t = RD(c->pc++);
        base = (uint16_t)(RD(t) | (RD((uint8_t)(t + 1)) << 8));
        ea = (uint16_t)(base + c->y); cross = (base ^ ea) & 0xFF00; break;
    case M_REL: ea = c->pc++; break;
    default: break;
    }
    /* Read instructions pay +1 on a page cross; stores/RMW already include it. */
    if (cross && (((mode == M_ABX || mode == M_ABY) && cyc == 4) || (mode == M_IZY && cyc == 5)))
        cyc++;

#define LOAD() RD(ea)
#define BRANCH(cond) do { int8_t off = (int8_t)RD(ea); if (cond) { uint16_t np = (uint16_t)(c->pc + off); \
        cyc += ((np ^ c->pc) & 0xFF00) ? 2 : 1; c->pc = np; } } while (0)

    switch (op) {
    /* --- loads/stores --- */
    case 0xA9: case 0xA5: case 0xB5: case 0xAD: case 0xBD: case 0xB9: case 0xA1: case 0xB1:
        c->a = LOAD(); setzn(c, c->a); break;
    case 0xA2: case 0xA6: case 0xB6: case 0xAE: case 0xBE:
        c->x = LOAD(); setzn(c, c->x); break;
    case 0xA0: case 0xA4: case 0xB4: case 0xAC: case 0xBC:
        c->y = LOAD(); setzn(c, c->y); break;
    case 0x85: case 0x95: case 0x8D: case 0x9D: case 0x99: case 0x81: case 0x91: WR(ea, c->a); break;
    case 0x86: case 0x96: case 0x8E: WR(ea, c->x); break;
    case 0x84: case 0x94: case 0x8C: WR(ea, c->y); break;
    /* --- transfers --- */
    case 0xAA: c->x = c->a; setzn(c, c->x); break;
    case 0xA8: c->y = c->a; setzn(c, c->y); break;
    case 0x8A: c->a = c->x; setzn(c, c->a); break;
    case 0x98: c->a = c->y; setzn(c, c->a); break;
    case 0xBA: c->x = c->s; setzn(c, c->x); break;
    case 0x9A: c->s = c->x; break;
    /* --- stack --- */
    case 0x48: push(c, c->a); break;
    case 0x08: push(c, (uint8_t)(c->p | CPU_FLAG_B | CPU_FLAG_U)); break;
    case 0x68: c->a = pull(c); setzn(c, c->a); break;
    case 0x28: c->p = (uint8_t)((pull(c) & ~CPU_FLAG_B) | CPU_FLAG_U); break;
    /* --- logic/arith --- */
    case 0x29: case 0x25: case 0x35: case 0x2D: case 0x3D: case 0x39: case 0x21: case 0x31:
        c->a &= LOAD(); setzn(c, c->a); break;
    case 0x09: case 0x05: case 0x15: case 0x0D: case 0x1D: case 0x19: case 0x01: case 0x11:
        c->a |= LOAD(); setzn(c, c->a); break;
    case 0x49: case 0x45: case 0x55: case 0x4D: case 0x5D: case 0x59: case 0x41: case 0x51:
        c->a ^= LOAD(); setzn(c, c->a); break;
    case 0x69: case 0x65: case 0x75: case 0x6D: case 0x7D: case 0x79: case 0x61: case 0x71:
        adc(c, LOAD()); break;
    case 0xE9: case 0xEB: case 0xE5: case 0xF5: case 0xED: case 0xFD: case 0xF9: case 0xE1: case 0xF1:
        adc(c, (uint8_t)~LOAD()); break;
    case 0xC9: case 0xC5: case 0xD5: case 0xCD: case 0xDD: case 0xD9: case 0xC1: case 0xD1:
        cmp(c, c->a, LOAD()); break;
    case 0xE0: case 0xE4: case 0xEC: cmp(c, c->x, LOAD()); break;
    case 0xC0: case 0xC4: case 0xCC: cmp(c, c->y, LOAD()); break;
    case 0x24: case 0x2C:
        v = LOAD();
        c->p = (uint8_t)((c->p & ~(CPU_FLAG_Z | CPU_FLAG_V | CPU_FLAG_N)) | (v & 0xC0) | ((v & c->a) ? 0 : CPU_FLAG_Z));
        break;
    /* --- inc/dec --- */
    case 0xE6: case 0xF6: case 0xEE: case 0xFE: o = LOAD(); v = (uint8_t)(o + 1); RMW_WR(ea, o, v); setzn(c, v); break;
    case 0xC6: case 0xD6: case 0xCE: case 0xDE: o = LOAD(); v = (uint8_t)(o - 1); RMW_WR(ea, o, v); setzn(c, v); break;
    case 0xE8: c->x++; setzn(c, c->x); break;
    case 0xC8: c->y++; setzn(c, c->y); break;
    case 0xCA: c->x--; setzn(c, c->x); break;
    case 0x88: c->y--; setzn(c, c->y); break;
    /* --- shifts --- */
    case 0x0A: c->a = asl(c, c->a); break;
    case 0x4A: c->a = lsr(c, c->a); break;
    case 0x2A: c->a = rol(c, c->a); break;
    case 0x6A: c->a = ror(c, c->a); break;
    case 0x06: case 0x16: case 0x0E: case 0x1E: o = LOAD(); v = asl(c, o); RMW_WR(ea, o, v); break;
    case 0x46: case 0x56: case 0x4E: case 0x5E: o = LOAD(); v = lsr(c, o); RMW_WR(ea, o, v); break;
    case 0x26: case 0x36: case 0x2E: case 0x3E: o = LOAD(); v = rol(c, o); RMW_WR(ea, o, v); break;
    case 0x66: case 0x76: case 0x6E: case 0x7E: o = LOAD(); v = ror(c, o); RMW_WR(ea, o, v); break;
    /* --- jumps --- */
    case 0x4C: case 0x6C: c->pc = ea; break;
    case 0x20: cpu_push16(c, (uint16_t)(c->pc - 1)); c->pc = ea; break;
    case 0x60: c->pc = (uint16_t)(pull16(c) + 1); break;
    case 0x40: c->p = (uint8_t)((pull(c) & ~CPU_FLAG_B) | CPU_FLAG_U); c->pc = pull16(c); break;
    case 0x00:
        cpu_push16(c, (uint16_t)(c->pc + 1));
        push(c, (uint8_t)(c->p | CPU_FLAG_B | CPU_FLAG_U));
        c->p |= CPU_FLAG_I;
        c->pc = rd16(c, 0xFFFE);
        break;
    /* --- branches --- */
    case 0x10: BRANCH(!(c->p & CPU_FLAG_N)); break;
    case 0x30: BRANCH(c->p & CPU_FLAG_N); break;
    case 0x50: BRANCH(!(c->p & CPU_FLAG_V)); break;
    case 0x70: BRANCH(c->p & CPU_FLAG_V); break;
    case 0x90: BRANCH(!(c->p & CPU_FLAG_C)); break;
    case 0xB0: BRANCH(c->p & CPU_FLAG_C); break;
    case 0xD0: BRANCH(!(c->p & CPU_FLAG_Z)); break;
    case 0xF0: BRANCH(c->p & CPU_FLAG_Z); break;
    /* --- flags --- */
    case 0x18: c->p &= (uint8_t)~CPU_FLAG_C; break;
    case 0x38: c->p |= CPU_FLAG_C; break;
    case 0x58: c->p &= (uint8_t)~CPU_FLAG_I; break;
    case 0x78: c->p |= CPU_FLAG_I; break;
    case 0xB8: c->p &= (uint8_t)~CPU_FLAG_V; break;
    case 0xD8: c->p &= (uint8_t)~CPU_FLAG_D; break;
    case 0xF8: c->p |= CPU_FLAG_D; break;
    case 0xEA: break;

    /* --- unofficial, stable --- */
    case 0x1A: case 0x3A: case 0x5A: case 0x7A: case 0xDA: case 0xFA: break;
    case 0x80: case 0x82: case 0x89: case 0xC2: case 0xE2:
    case 0x04: case 0x44: case 0x64: case 0x14: case 0x34: case 0x54: case 0x74: case 0xD4: case 0xF4:
    case 0x0C: case 0x1C: case 0x3C: case 0x5C: case 0x7C: case 0xDC: case 0xFC:
        (void)LOAD(); break;
    case 0xA7: case 0xB7: case 0xAF: case 0xBF: case 0xA3: case 0xB3: case 0xAB:
        c->a = c->x = LOAD(); setzn(c, c->a); break;
    case 0x87: case 0x97: case 0x8F: case 0x83: WR(ea, c->a & c->x); break;
    case 0xC7: case 0xD7: case 0xCF: case 0xDF: case 0xDB: case 0xC3: case 0xD3:
        o = LOAD(); v = (uint8_t)(o - 1); RMW_WR(ea, o, v); cmp(c, c->a, v); break;
    case 0xE7: case 0xF7: case 0xEF: case 0xFF: case 0xFB: case 0xE3: case 0xF3:
        o = LOAD(); v = (uint8_t)(o + 1); RMW_WR(ea, o, v); adc(c, (uint8_t)~v); break;
    case 0x07: case 0x17: case 0x0F: case 0x1F: case 0x1B: case 0x03: case 0x13:
        o = LOAD(); v = asl(c, o); RMW_WR(ea, o, v); c->a |= v; setzn(c, c->a); break;
    case 0x27: case 0x37: case 0x2F: case 0x3F: case 0x3B: case 0x23: case 0x33:
        o = LOAD(); v = rol(c, o); RMW_WR(ea, o, v); c->a &= v; setzn(c, c->a); break;
    case 0x47: case 0x57: case 0x4F: case 0x5F: case 0x5B: case 0x43: case 0x53:
        o = LOAD(); v = lsr(c, o); RMW_WR(ea, o, v); c->a ^= v; setzn(c, c->a); break;
    case 0x67: case 0x77: case 0x6F: case 0x7F: case 0x7B: case 0x63: case 0x73:
        o = LOAD(); v = ror(c, o); RMW_WR(ea, o, v); adc(c, v); break;
    case 0x0B: case 0x2B:
        c->a &= LOAD(); setzn(c, c->a);
        c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (c->a >> 7)); break;
    case 0x4B: c->a &= LOAD(); c->a = lsr(c, c->a); break;
    case 0x6B:
        c->a &= LOAD();
        c->a = (uint8_t)((c->a >> 1) | ((c->p & CPU_FLAG_C) << 7)); setzn(c, c->a);
        c->p &= (uint8_t)~(CPU_FLAG_C | CPU_FLAG_V);
        if (c->a & 0x40) c->p |= CPU_FLAG_C;
        if (((c->a >> 6) ^ (c->a >> 5)) & 1) c->p |= CPU_FLAG_V;
        break;
    case 0xCB: {
        uint8_t ax = c->a & c->x; v = LOAD();
        c->p = (uint8_t)((c->p & ~CPU_FLAG_C) | (ax >= v ? CPU_FLAG_C : 0));
        c->x = (uint8_t)(ax - v); setzn(c, c->x); break;
    }
    case 0xBB: c->a = c->x = c->s = (uint8_t)(LOAD() & c->s); setzn(c, c->a); break;
    case 0x8B: c->a = (uint8_t)(c->x & LOAD()); setzn(c, c->a); break;
    case 0x9C: WR(ea, c->y & (uint8_t)((ea >> 8) + 1)); break;
    case 0x9E: WR(ea, c->x & (uint8_t)((ea >> 8) + 1)); break;
    case 0x93: case 0x9F: WR(ea, c->a & c->x & (uint8_t)((ea >> 8) + 1)); break;
    case 0x9B: c->s = c->a & c->x; WR(ea, c->s & (uint8_t)((ea >> 8) + 1)); break;
    default: /* JAM/KIL: 02 12 22 32 42 52 62 72 92 B2 D2 F2 */
        c->jammed = 1; c->pc--; break;
    }
#undef LOAD
#undef BRANCH
    c->cycles += (uint64_t)cyc;
    return cyc;
}
