"""Validate carts.json and generate the firmware's compiled-in cart table (C source).

The player handles mappers 0, 1, 2 and 4, so validate() accepts all four. The firmware is still
NROM-only until board bring-up, so render_c() emits only the mapper-0 entries.

usage: python tools/gen_cartdb.py carts.json firmware/src/cartdb_gen.c
"""
import json
import pathlib
import sys

REGS = {"A": 0, "X": 1, "Y": 2}
SUPPORTED_MAPPERS = {0, 1, 2, 4}  # what core/src/mapper.c plays. The dumper also reads 3,7,9,10,11,34,66.
FIRMWARE_MAPPERS = {0}            # the firmware table stays NROM-only until bring-up (ATLAS-CHECKIN 2026-12-11)
MAX_BANK_WRITES = 8               # NSF_MAX_BANK_WRITES in core/include/nsf.h
BANKED_PRG_SIZES = {1 << n for n in range(15, 20)}  # 32 KiB .. 512 KiB
MAX_TRACK = 254                   # nsf.c rejects song 255 (total_songs = 255), so the DB does too
MAX_SECONDS_RANGE = (10, 3600)    # per-track time limit; below 10 s a bad entry machine-guns tracks
DEFAULT_MAX_SECONDS = 150


class CartDbError(ValueError):
    pass


def _is_int(v):
    """A JSON integer: int but not bool (True == 1 in Python, and 1.0 == 1)."""
    return isinstance(v, int) and not isinstance(v, bool)


def _title(entry):
    return str(entry.get("title", "?"))


def _hex(entry, key, lo, hi):
    raw = entry.get(key)
    if not isinstance(raw, str):
        raise CartDbError(f"{_title(entry)}: '{key}' must be a hex string")
    try:
        val = int(raw, 16)
    except ValueError:
        raise CartDbError(f"{_title(entry)}: '{key}'={raw!r} is not hex") from None
    if not lo <= val <= hi:
        raise CartDbError(f"{_title(entry)}: '{key}'=${val:04X} outside ${lo:04X}-${hi:04X}")
    return val


def _prg_size_ok(mapper, size):
    if not _is_int(size):
        return False
    if mapper == 0:
        return size in (0x4000, 0x8000)
    return size in BANKED_PRG_SIZES


def _bank_writes(entry):
    """Optional `bank_writes`: [[addr_hex, value_hex], ...], addr $8000-$FFFF, value $00-$FF, at most 8."""
    title = _title(entry)
    raw = entry.get("bank_writes", [])
    if not isinstance(raw, list):
        raise CartDbError(f"{title}: 'bank_writes' must be a list of [addr_hex, value_hex] pairs")
    if len(raw) > MAX_BANK_WRITES:
        raise CartDbError(f"{title}: at most {MAX_BANK_WRITES} bank_writes, got {len(raw)}")
    out = []
    for i, pair in enumerate(raw):
        if not isinstance(pair, list) or len(pair) != 2:
            raise CartDbError(f"{title}: bank_writes[{i}] must be a [addr_hex, value_hex] pair")
        pe = {"title": title, "addr": pair[0], "value": pair[1]}
        out.append((_hex(pe, "addr", 0x8000, 0xFFFF), _hex(pe, "value", 0, 0xFF)))
    return out


def _max_seconds(entry):
    lo, hi = MAX_SECONDS_RANGE
    raw = entry.get("max_seconds", DEFAULT_MAX_SECONDS)
    if not _is_int(raw) or not lo <= raw <= hi:
        raise CartDbError(f"{_title(entry)}: max_seconds must be an integer {lo}..{hi}, got {raw!r}")
    return raw


def validate(db):
    """Check a parsed carts.json. Raises CartDbError (never another exception) for any bad JSON value."""
    if not isinstance(db, dict):
        raise CartDbError(f"carts.json must be an object with a 'carts' list, got {type(db).__name__}")
    carts = db.get("carts", [])
    if not isinstance(carts, list):
        raise CartDbError(f"'carts' must be a list, got {type(carts).__name__}")
    out, seen = [], set()
    for i, e in enumerate(carts):
        if not isinstance(e, dict):
            raise CartDbError(f"carts[{i}] must be an object, got {type(e).__name__}")
        crc = _hex(e, "crc32", 0, 0xFFFFFFFF)
        if crc in seen:
            raise CartDbError(f"duplicate crc32 {crc:08X}")
        seen.add(crc)
        mapper = e.get("mapper")
        if not _is_int(mapper) or mapper not in SUPPORTED_MAPPERS:
            raise CartDbError(f"{_title(e)}: mapper {mapper!r} not supported by the player yet")
        if not _prg_size_ok(mapper, e.get("prg_size")):
            raise CartDbError(f"{_title(e)}: prg_size {e.get('prg_size')!r} invalid for mapper {mapper} "
                              "(NROM: 16384 or 32768; MMC1/UxROM/MMC3: a power of two from 32768 to 524288)")
        bank_writes = _bank_writes(e)
        reg = e.get("song_reg", "A")
        if not isinstance(reg, str) or reg not in REGS:
            raise CartDbError(f"{_title(e)}: song_reg must be A, X or Y")
        tracks = e.get("tracks")
        if (not isinstance(tracks, list) or not 1 <= len(tracks) <= 64
                or not all(_is_int(t) and 0 <= t <= MAX_TRACK for t in tracks)):
            raise CartDbError(f"{_title(e)}: tracks must be 1-64 ints in 0..{MAX_TRACK} "
                              "(the player rejects song 255)")
        out.append({
            "crc32": crc, "title": str(e.get("title", ""))[:47], "mapper": mapper, "prg_size": e["prg_size"],
            "init": _hex(e, "init", 0x8000, 0xFFFF), "play": _hex(e, "play", 0x8000, 0xFFFF),
            "song_reg": REGS[reg], "tracks": tracks, "max_seconds": _max_seconds(e),
            "bank_writes": bank_writes,
        })
    return out


def render_c(entries):
    entries = [e for e in entries if e["mapper"] in FIRMWARE_MAPPERS]
    lines = ["/* Generated by tools/gen_cartdb.py from carts.json - do not edit. */",
             '#include "cartdb.h"', ""]
    for i, e in enumerate(entries):
        lines.append(f"static const uint8_t k_tracks_{i}[] = {{{', '.join(str(t) for t in e['tracks'])}}};")
    lines.append("const cartdb_entry_t g_cartdb[] = {")
    for i, e in enumerate(entries):
        title = e["title"].replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'    {{0x{e["crc32"]:08X}u, "{title}", {e["mapper"]}, {e["prg_size"]}u, 0x{e["init"]:04X}, '
                     f'0x{e["play"]:04X}, {e["song_reg"]}, k_tracks_{i}, {len(e["tracks"])}, {e["max_seconds"]}}},')
    lines += ["};", f"const unsigned g_cartdb_count = {len(entries)};", ""]
    return "\n".join(lines)


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    entries = validate(json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8")))
    pathlib.Path(argv[2]).write_text(render_c(entries), encoding="utf-8")
    emitted = sum(e["mapper"] in FIRMWARE_MAPPERS for e in entries)
    print(f"{len(entries)} cart(s) valid, {emitted} emitted for the firmware (mapper 0) -> {argv[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
