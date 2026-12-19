"""Suggest a carts.json entry (sound init, play, song register, tracks) for an NROM PRG dump.

This automates the first pass of docs/DISCOVERY.md. It does not replace the REA check: every
suggestion comes with the evidence (vectors, call stacks, register dataflow, a song sweep) that
you confirm in REA and by ear before adding the entry.

How it works
  1. Trace: boot the PRG from RESET on the off-the-shelf py65 6502 core (pinned in
     tools/requirements.txt) and fire NMI once per NTSC frame while $2000 bit 7 is set. A JSR/RTS
     shadow stack records which routine instance is active at every APU write and RAM access.
  2. Play: per frame, the routines that enclose *all* APU writes of that frame are voted for;
     the deepest routine with (near-)maximal votes is play.
  3. Init: routines outside play whose subtree writes $4015 / APU registers / the RAM that play
     reads, scored. The song register is the one the routine reads before overwriting it, and
     the caller's `LDA/LDX/LDY #n` right before the JSR gives the song number.
  4. Sweep: re-run the candidates the way the jukebox core does (core/src/nsf.c nsf_start_song:
     zeroed RAM, A=X=Y=0 except the song register, $2002 toggling) for songs 0..N and fingerprint
     the APU writes of the first frames. Distinct fingerprints mean the register really selects songs.

usage: python tools/suggest_entry.py build/dump.prg [--frames 240] [--songs 32] [--press-start 60]
                                                    [--json] [--write-json out.json]
Input: raw PRG (16 KiB mirrored at $8000/$C000, or 32 KiB at $8000). A 16-byte iNES header is
stripped if present (mapper 0 only).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import sys
import zlib
from dataclasses import dataclass, field

from py65.devices.mpu6502 import MPU

FRAME_CYCLES = 29781          # NTSC CPU cycles per frame
TRAP = 0x3FF8                 # same trap address as core/src/nsf.c (unmapped, never executed)
APU_REGS = set(range(0x4000, 0x4014)) | {0x4015, 0x4017}
NOTE_REGS = {0x4002, 0x4003, 0x4006, 0x4007, 0x400A, 0x400B, 0x400E, 0x400F}

# --- register dataflow tables (which 6502 instructions read / write A, X, Y) -------------------
_READ_A = {"STA", "TAX", "TAY", "PHA", "CMP", "ADC", "SBC", "AND", "ORA", "EOR", "BIT"}
_READ_X = {"STX", "TXA", "TXS", "CPX", "INX", "DEX"}
_READ_Y = {"STY", "TYA", "CPY", "INY", "DEY"}
_WRITE_A = {"LDA", "TXA", "TYA", "PLA"}
_WRITE_X = {"LDX", "TAX", "TSX"}
_WRITE_Y = {"LDY", "TAY"}
_SHIFT = {"ASL", "LSR", "ROL", "ROR"}
OPINFO = MPU().disassemble  # [(mnemonic, mode)] * 256


def reg_effects(op: int) -> tuple[set, set]:
    """(registers read, registers written) by one opcode. Reads are evaluated first."""
    mn, mode = OPINFO[op]
    r, w = set(), set()
    if mn in _READ_A or (mn in _SHIFT and mode == "acc"):
        r.add("A")
    if mn in _READ_X or mode in ("abx", "zpx", "inx"):
        r.add("X")
    if mn in _READ_Y or mode in ("aby", "zpy", "iny"):
        r.add("Y")
    if mn in _WRITE_A or mn in ("ADC", "SBC", "AND", "ORA", "EOR") or (mn in _SHIFT and mode == "acc"):
        w.add("A")
    if mn in _WRITE_X or mn in ("INX", "DEX"):
        w.add("X")
    if mn in _WRITE_Y or mn in ("INY", "DEY"):
        w.add("Y")
    return r, w


# --- PRG loading -------------------------------------------------------------------------------
def load_prg(path: pathlib.Path) -> bytes:
    data = path.read_bytes()
    if data[:4] == b"NES\x1a":
        mapper = (data[6] >> 4) | (data[7] & 0xF0)
        if mapper != 0:
            raise SystemExit(f"{path}: iNES mapper {mapper}; only NROM (mapper 0) is supported")
        trainer = 512 if data[6] & 4 else 0
        data = data[16 + trainer: 16 + trainer + data[4] * 0x4000]
    if len(data) not in (0x4000, 0x8000):
        raise SystemExit(f"{path}: PRG is {len(data)} bytes; expected 16384 or 32768 (NROM)")
    return data


class Bus:
    """NES CPU address space as the jukebox core models it in cart mode (core/src/nsf.c)."""

    def __init__(self, prg: bytes, buttons=None):
        self.prg = prg
        self.mask = len(prg) - 1
        self.ram = bytearray(0x800)
        self.wram = bytearray(0x2000)
        self.ppustatus = 0
        self.nmi_enabled = False
        self.buttons = buttons or (lambda: 0)  # callable -> 8-bit A,B,Sel,Start,U,D,L,R
        self.pad_shift = 0
        self.on_write = None  # callback(addr, value)
        self.on_read = None   # callback(addr)

    def peek(self, addr: int) -> int:
        if addr >= 0x8000:
            return self.prg[(addr - 0x8000) & self.mask]
        if addr < 0x2000:
            return self.ram[addr & 0x7FF]
        if addr >= 0x6000:
            return self.wram[addr - 0x6000]
        return 0

    def __getitem__(self, addr: int) -> int:
        if addr >= 0x8000:
            return self.prg[(addr - 0x8000) & self.mask]
        if addr < 0x2000:
            if self.on_read:
                self.on_read(addr & 0x7FF)
            return self.ram[addr & 0x7FF]
        if addr >= 0x6000:
            return self.wram[addr - 0x6000]
        if addr < 0x4000 and (addr & 7) == 2:
            self.ppustatus ^= 1  # alternate vblank/sprite-0 set and clear, like the core
            return 0xC0 if self.ppustatus else 0x00
        if addr == 0x4016:
            bit = (self.buttons() >> (7 - self.pad_shift)) & 1 if self.pad_shift < 8 else 1
            self.pad_shift += 1
            return 0x40 | bit
        return 0

    def __setitem__(self, addr: int, v: int) -> None:
        if self.on_write:
            self.on_write(addr, v)
        if addr < 0x2000:
            self.ram[addr & 0x7FF] = v
        elif 0x6000 <= addr < 0x8000:
            self.wram[addr - 0x6000] = v
        elif addr < 0x4000 and (addr & 7) == 0:
            self.nmi_enabled = bool(v & 0x80)
        elif addr == 0x4016 and v & 1:
            self.pad_shift = 0
        # $8000+ writes are ignored (NROM has no mapper registers)


# --- tracing -----------------------------------------------------------------------------------
@dataclass
class Inst:
    """One dynamic call of a routine (JSR target) or of an interrupt handler."""
    id: int
    target: int
    kind: str            # "JSR", "RESET", "NMI"
    caller_pc: int
    sp_before: int
    parent: "Inst | None"
    regs: dict
    frame: int
    depth: int
    pending: set = field(default_factory=lambda: {"A", "X", "Y"})
    reads_arg: set = field(default_factory=set)
    ram_w: set = field(default_factory=set)
    ram_r: set = field(default_factory=set)
    apu: list = field(default_factory=list)
    steps: int = 0
    children: list = field(default_factory=list)

    def chain(self):
        node, out = self, []
        while node:
            out.append(node)
            node = node.parent
        return out[::-1]


@dataclass
class ApuWrite:
    frame: int
    pc: int
    addr: int
    value: int
    inst: Inst


class Tracer:
    def __init__(self, prg: bytes, press_start: list[int] | None = None):
        self.frame = 0
        presses = press_start or []
        self.bus = Bus(prg, buttons=lambda: 0x10 if any(p <= self.frame < p + 8 for p in presses) else 0)
        self.bus.on_write = self._write
        self.bus.on_read = self._read
        self.mpu = MPU(memory=self.bus)
        self.vectors = {name: self.bus.peek(a) | self.bus.peek(a + 1) << 8
                        for name, a in (("NMI", 0xFFFA), ("RESET", 0xFFFC), ("IRQ", 0xFFFE))}
        self.insts: list[Inst] = []
        self.stack: list[Inst] = []
        self.apu: list[ApuWrite] = []
        self.pc = 0
        self.steps = 0

    def _new(self, target, kind, caller_pc, sp_before, regs):
        parent = self.stack[-1] if self.stack else None
        inst = Inst(len(self.insts), target, kind, caller_pc, sp_before, parent, regs, self.frame,
                    (parent.depth + 1) if parent else 0)
        if kind != "JSR":
            inst.pending = set()
        elif parent is not None:
            inst.pending = set(parent.pending) | {"A", "X", "Y"}
        if parent:
            parent.children.append(inst)
        self.insts.append(inst)
        self.stack.append(inst)
        return inst

    def _write(self, addr, v):
        if not self.stack:
            return
        top = self.stack[-1]
        if addr < 0x2000:
            top.ram_w.add(addr & 0x7FF)
        elif addr in APU_REGS:
            top.apu.append((addr, v))
            self.apu.append(ApuWrite(self.frame, self.pc, addr, v, top))

    def _read(self, addr):
        if self.stack:
            self.stack[-1].ram_r.add(addr)

    def _dataflow(self, op):
        reads, writes = reg_effects(op)
        for reg in ("A", "X", "Y"):
            if reg not in reads and reg not in writes:
                continue
            for inst in reversed(self.stack):
                if reg not in inst.pending:
                    break
                inst.pending.discard(reg)
                if reg in reads:
                    inst.reads_arg.add(reg)

    def step(self):
        mpu, bus = self.mpu, self.bus
        pc = self.pc = mpu.pc
        op = bus.peek(pc)
        sp, regs = mpu.sp, {"A": mpu.a, "X": mpu.x, "Y": mpu.y}
        if self.stack:
            top = self.stack[-1]
            top.steps += 1
            if top.steps > 400:  # only the routine prologue matters for argument detection
                top.pending.clear()
            if any(i.pending for i in self.stack[-1:]):
                self._dataflow(op)
        mpu.step()
        self.steps += 1
        if op == 0x20:
            self._new(mpu.pc, "JSR", pc, sp, regs)
        elif op in (0x60, 0x40):
            while self.stack and self.stack[-1].kind != "RESET" and self.stack[-1].sp_before <= mpu.sp:
                self.stack.pop()

    def nmi(self):
        sp = self.mpu.sp
        self.mpu.nmi()
        self._new(self.vectors["NMI"], "NMI", self.mpu.pc, sp, {})

    def run(self, frames: int, max_steps: int = 3_000_000):
        mpu = self.mpu
        mpu.pc = self.vectors["RESET"]
        mpu.sp = 0xFD
        mpu.p = 0x24
        self._new(mpu.pc, "RESET", 0, 0x1FF, {})
        next_frame = FRAME_CYCLES
        while self.frame < frames and self.steps < max_steps:
            self.step()
            if mpu.processorCycles >= next_frame:
                next_frame += FRAME_CYCLES
                self.frame += 1
                nmis_open = sum(1 for i in self.stack if i.kind == "NMI")
                if self.bus.nmi_enabled and nmis_open < 2:
                    self.nmi()
        return self


# --- analysis ----------------------------------------------------------------------------------
def subtree(inst: Inst):
    todo = [inst]
    while todo:
        node = todo.pop()
        yield node
        todo.extend(node.children)


def find_play(tr: Tracer):
    """Vote, per (frame, interrupt-context) group, for routines that enclose every APU write."""
    groups: dict = {}
    for w in tr.apu:
        root = w.inst.chain()[0]
        ctx = next((i for i in w.inst.chain() if i.kind == "NMI"), root)
        groups.setdefault((w.frame, ctx.id), []).append(w)
    votes, depth, direct = {}, {}, 0
    for writes in groups.values():
        chains = [w.inst.chain() for w in writes]
        common = []
        for level in zip(*chains):
            if all(x is level[0] for x in level):
                common.append(level[0])
            else:
                break
        jsr = [i for i in common if i.kind == "JSR"]
        if not jsr:
            direct += 1
        for i in jsr:
            votes[i.target] = votes.get(i.target, 0) + 1
            depth.setdefault(i.target, []).append(i.depth)
    if not votes:
        return None, {"groups": len(groups), "direct_in_handler": direct, "votes": {}}
    top = max(votes.values())
    near = [t for t, v in votes.items() if v >= 0.9 * top]
    play = max(near, key=lambda t: (sum(depth[t]) / len(depth[t]), votes[t]))
    play_insts = [i for i in tr.insts if i.target == play and i.kind == "JSR"]
    frames_called = {}
    for i in play_insts:
        frames_called[i.frame] = frames_called.get(i.frame, 0) + 1
    parents = sorted({f"{i.parent.target:04X}({i.parent.kind})" for i in play_insts if i.parent})
    sites = sorted({f"{i.caller_pc:04X}" for i in play_insts})
    ev = {
        "groups": len(groups), "direct_in_handler": direct,
        "votes": {f"{t:04X}": v for t, v in sorted(votes.items(), key=lambda kv: -kv[1])[:8]},
        "calls": len(play_insts),
        "frames_with_calls": len(frames_called),
        "max_calls_per_frame": max(frames_called.values()) if frames_called else 0,
        "called_from": sites, "parents": parents,
        "apu_regs_written": sorted({f"{a:04X}" for i in play_insts for n in subtree(i) for a, _ in n.apu}),
    }
    return play, ev


def caller_immediate(prg_peek, caller_pc: int):
    """`LDA/LDX/LDY #n` right before the JSR at caller_pc -> (reg, n)."""
    op = prg_peek(caller_pc - 2)
    reg = {0xA9: "A", 0xA2: "X", 0xA0: "Y"}.get(op)
    return (reg, prg_peek(caller_pc - 1)) if reg else (None, None)


def find_init(tr: Tracer, play: int | None):
    play_reads = set()
    for i in tr.insts:
        if play is not None and i.target == play and i.kind == "JSR":
            for n in subtree(i):
                play_reads |= n.ram_r
    peek = tr.bus.peek
    best: dict = {}
    for inst in tr.insts:
        if inst.kind != "JSR" or inst.target == play:
            continue
        chain_targets = {c.target for c in inst.chain()}
        if play is not None and play in chain_targets:
            continue  # inside play
        nodes = list(subtree(inst))
        if play is not None and any(n.target == play and n.kind == "JSR" for n in nodes):
            continue  # ancestor of play (main loop / frame update)
        apu = [(a, v) for n in nodes for a, v in n.apu]
        ram_w = set().union(*(n.ram_w for n in nodes))
        steps = sum(n.steps for n in nodes)
        w4015 = [v for a, v in apu if a == 0x4015]
        overlap = len(ram_w & play_reads)
        if not apu and overlap < 2:
            continue
        imm_reg, imm_val = caller_immediate(peek, inst.caller_pc)
        score, why = 0, []
        if w4015:
            score += 3
            why.append("writes $4015=" + ",".join(f"#${v:02X}" for v in sorted(set(w4015))))
        other = sorted({a for a, _ in apu if a != 0x4015})
        if other:
            score += 1
            why.append("writes APU " + ",".join(f"${a:04X}" for a in other[:6]))
        if overlap >= 2:
            score += 2
            why.append(f"writes {overlap} RAM bytes that play reads")
        if len(ram_w) > 512:
            score -= 3
            why.append(f"clears {len(ram_w)} RAM bytes (looks like a RAM wipe)")
        arg = None
        if imm_reg and imm_reg in inst.reads_arg:
            score += 4
            arg = imm_reg
            why.append(f"caller does LD{imm_reg} #${imm_val:02X} and the routine consumes {imm_reg}")
        elif inst.reads_arg:
            score += 1
            arg = sorted(inst.reads_arg)[0]
            why.append("routine consumes " + "/".join(sorted(inst.reads_arg)) + " from its caller")
        elif imm_reg:
            why.append(f"caller does LD{imm_reg} #${imm_val:02X} (not consumed)")
        key = inst.target
        cand = best.get(key)
        entry = {"score": score, "why": why, "song_reg": arg, "steps": steps, "inst": inst,
                 "song_values": set(), "sites": set()}
        if cand is None or (score, -steps) > (cand["score"], -cand["steps"]):
            if cand:
                entry["song_values"], entry["sites"] = cand["song_values"], cand["sites"]
            best[key] = cand = entry
        cand["sites"].add(inst.caller_pc)
        if imm_reg and imm_reg == cand["song_reg"]:
            cand["song_values"].add(imm_val)
        elif cand["song_reg"]:
            cand["song_values"].add(inst.regs[cand["song_reg"]])
    ranked = sorted(best.items(), key=lambda kv: (-kv[1]["score"], kv[1]["steps"]))
    return ranked


def static_hints(prg: bytes):
    """Byte-pattern fallback: STA/STX/STY abs to $4015 and the JSR targets that precede them."""
    base = 0x10000 - len(prg)
    jsr_targets = set()
    for i in range(len(prg) - 2):
        if prg[i] == 0x20:
            t = prg[i + 1] | prg[i + 2] << 8
            if t >= 0x8000:
                jsr_targets.add(base + ((t - 0x8000) & (len(prg) - 1)))
    hits = []
    for i in range(len(prg) - 2):
        if prg[i] in (0x8D, 0x8E, 0x8C) and prg[i + 2] == 0x40 and prg[i + 1] == 0x15:
            addr = base + i
            enclosing = max((t for t in jsr_targets if t <= addr), default=None)
            hits.append({"store_4015_at": f"{addr:04X}",
                         "nearest_jsr_target_before": f"{enclosing:04X}" if enclosing else None})
    return hits[:16]


# --- verification sweep (mirrors core/src/nsf.c cart mode) -------------------------------------
def call_routine(mpu: MPU, bus: Bus, addr: int, budget: int) -> bool:
    mpu.sp = 0xFF
    ret = TRAP - 1
    mpu.stPushWord(ret)
    mpu.pc = addr
    start = mpu.processorCycles
    while mpu.processorCycles - start < budget:
        if mpu.pc == TRAP:
            return True
        mpu.step()
    return mpu.pc == TRAP


def render_fingerprint(prg: bytes, init: int, play: int, reg: str, song: int,
                       frames: int, init_budget: int):
    bus = Bus(prg)
    writes = []
    frame = [0]
    bus.on_write = lambda a, v: writes.append((frame[0], a, v)) if a in APU_REGS else None
    mpu = MPU(memory=bus)
    mpu.a = mpu.x = mpu.y = 0
    setattr(mpu, reg.lower(), song)
    mpu.p = 0x24
    if not call_routine(mpu, bus, init, init_budget):
        return {"song": song, "init_ok": False}
    init_writes = len(writes)
    writes.clear()
    stuck = 0
    for f in range(frames):
        frame[0] = f
        if not call_routine(mpu, bus, play, FRAME_CYCLES):
            stuck += 1
            if stuck > 3:
                break
    notes = [w for w in writes if w[1] in NOTE_REGS]
    digest = hashlib.sha1(repr(writes).encode()).hexdigest()[:12]
    return {"song": song, "init_ok": True, "init_apu_writes": init_writes, "play_apu_writes": len(writes),
            "note_writes": len(notes), "play_timeouts": stuck, "fingerprint": digest}


def sweep(prg, init, play, reg, songs, frames, init_budget):
    rows = [render_fingerprint(prg, init, play, reg, s, frames, init_budget) for s in range(songs)]
    playable = [r for r in rows if r["init_ok"] and r["note_writes"] and r["play_timeouts"] == 0]
    distinct = {}
    for r in playable:
        distinct.setdefault(r["fingerprint"], r["song"])
    return rows, playable, sorted(distinct.values())


# --- main --------------------------------------------------------------------------------------
def suggest(prg: bytes, frames=240, songs=32, sweep_frames=60, init_budget=400_000, press_start=None):
    tr = Tracer(prg, press_start).run(frames)
    vectors = {k: f"{v:04X}" for k, v in tr.vectors.items()}
    play, play_ev = find_play(tr)
    inits = find_init(tr, play)
    result = {
        "crc32": f"{zlib.crc32(prg):08X}", "prg_size": len(prg), "vectors": vectors,
        "trace": {"frames": tr.frame, "instructions": tr.steps, "apu_writes": len(tr.apu),
                  "nmi_enabled": tr.bus.nmi_enabled},
        "play": f"{play:04X}" if play is not None else None, "play_evidence": play_ev,
        "init_candidates": [], "static_hints": static_hints(prg), "warnings": [],
    }
    if play is None:
        result["warnings"].append(
            "no APU-writing JSR target found in the trace: the driver may write the APU directly in the "
            "NMI handler, or music starts only after input (try --press-start 60) or later (--frames)")
    elif play_ev["max_calls_per_frame"] > 1:
        result["warnings"].append("play is called more than once per frame; check it is not a channel helper")

    for target, c in inits[:5]:
        regs = [c["song_reg"]] if c["song_reg"] else ["A", "X", "Y"]
        sweeps = {}
        if play is not None:
            for reg in regs:
                rows, playable, distinct = sweep(prg, target, play, reg, songs, sweep_frames, init_budget)
                sweeps[reg] = {"distinct_songs": distinct, "playable": [r["song"] for r in playable],
                               "rows": rows}
        chosen = c["song_reg"] or (max(sweeps, key=lambda r: len(sweeps[r]["distinct_songs"])) if sweeps else "A")
        result["init_candidates"].append({
            "init": f"{target:04X}", "score": c["score"], "why": c["why"], "song_reg": chosen,
            "song_reg_source": "dataflow" if c["song_reg"] else "sweep",
            "called_from": sorted(f"{s:04X}" for s in c["sites"]),
            "song_values_seen": sorted(c["song_values"]), "subtree_instructions": c["steps"],
            "sweep": sweeps.get(chosen),
        })
    if not inits:
        result["warnings"].append("no init candidate: see static_hints for $4015 stores and check them in REA")

    if play is not None and result["init_candidates"]:
        best = result["init_candidates"][0]
        sw = best["sweep"] or {"distinct_songs": []}
        seen = best["song_values_seen"]
        tracks = seen if seen else sw["distinct_songs"][:1]
        if len(sw["distinct_songs"]) > len(seen):
            result["warnings"].append(
                f"sweep found {len(sw['distinct_songs'])} distinct-sounding song numbers "
                f"({sw['distinct_songs'][:16]}); out-of-range numbers often index past the song table, "
                "so listen before adding them to tracks")
        if best["sweep"] and not best["sweep"]["playable"]:
            result["warnings"].append("init/play never produced note writes in the sweep: verify in REA")
        result["carts_json_entry"] = {
            "crc32": result["crc32"], "title": "TODO", "mapper": 0, "prg_size": len(prg),
            "init": best["init"], "play": result["play"], "song_reg": best["song_reg"],
            "tracks": tracks, "max_seconds": 120,
            "discovered_with": (f"suggest_entry.py (py65 trace): play {result['play']} "
                                f"({play_ev['votes'].get(result['play'], 0)} frame votes, called from "
                                f"{','.join(play_ev['called_from'])}); init {best['init']} "
                                f"({'; '.join(best['why'])}). TODO confirm with REA per docs/DISCOVERY.md"),
        }
        result["verify_command"] = (f"build/nesjb_render cart <prg> {best['init']} {result['play']} "
                                    f"{best['song_reg']} {tracks[0] if tracks else 0} 10 out.wav")
    return result


def print_report(r, path):
    print(f"PRG {path}  size={r['prg_size']}  crc32={r['crc32']}")
    v = r["vectors"]
    print(f"vectors: NMI=${v['NMI']} RESET=${v['RESET']} IRQ=${v['IRQ']}")
    t = r["trace"]
    print(f"trace: {t['frames']} frames, {t['instructions']} instructions, {t['apu_writes']} APU writes")
    if r["play"]:
        pe = r["play_evidence"]
        print(f"\nplay  = ${r['play']}  (frame votes {pe['votes']}; called from {pe['called_from']}"
              f" in {pe['parents']}; {pe['frames_with_calls']} frames, max {pe['max_calls_per_frame']}/frame;"
              f" writes {pe['apu_regs_written']})")
    for n, c in enumerate(r["init_candidates"]):
        tag = "init  =" if n == 0 else "   alt:"
        print(f"{tag} ${c['init']}  reg {c['song_reg']} ({c['song_reg_source']})  score {c['score']}  "
              f"called from {c['called_from']}  songs seen {c['song_values_seen']}")
        for w in c["why"]:
            print(f"          - {w}")
        if c["sweep"]:
            print(f"          sweep: playable {c['sweep']['playable'][:16]}  distinct {c['sweep']['distinct_songs'][:16]}")
    for h in r["static_hints"]:
        print(f"static: STA $4015 at ${h['store_4015_at']} (nearest JSR target before: ${h['nearest_jsr_target_before']})")
    for w in r["warnings"]:
        print(f"WARNING: {w}")
    if "carts_json_entry" in r:
        print("\nsuggested carts.json entry (confirm with REA, then listen):")
        print(json.dumps(r["carts_json_entry"], indent=2))
        print(f"verify: {r['verify_command'].replace('<prg>', str(path))}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prg", type=pathlib.Path)
    ap.add_argument("--frames", type=int, default=240, help="NTSC frames to trace from RESET (default 240)")
    ap.add_argument("--songs", type=int, default=32, help="song numbers to sweep (default 0..31)")
    ap.add_argument("--sweep-frames", type=int, default=60)
    ap.add_argument("--init-budget", type=int, default=400_000, help="CPU cycles allowed for init in the sweep")
    ap.add_argument("--press-start", type=int, action="append", help="press Start for 8 frames at frame N")
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    ap.add_argument("--write-json", type=pathlib.Path)
    a = ap.parse_args(argv)
    r = suggest(load_prg(a.prg), a.frames, a.songs, a.sweep_frames, a.init_budget, a.press_start)
    if a.write_json:
        a.write_json.write_text(json.dumps(r, indent=2), encoding="utf-8")
    if a.json:
        print(json.dumps(r, indent=2))
    else:
        print_report(r, a.prg)
    return 0 if "carts_json_entry" in r else 1


if __name__ == "__main__":
    sys.exit(main())
