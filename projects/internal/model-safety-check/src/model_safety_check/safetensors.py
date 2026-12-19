"""safetensors header and layout check (header JSON only; tensor data is never read)."""

from __future__ import annotations

import json
import struct
from typing import BinaryIO

from .findings import Finding, hex_evidence
from .templates import scan_metadata_string

MAX_HEADER = 100 * 1024 * 1024
DTYPE_SIZES = {
    "F64": 8, "F32": 4, "F16": 2, "BF16": 2, "I64": 8, "I32": 4, "I16": 2, "I8": 1,
    "U64": 8, "U32": 4, "U16": 2, "U8": 1, "BOOL": 1, "F8_E4M3": 1, "F8_E5M2": 1,
}


class _Malformed(Exception):
    pass


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise _Malformed(f"duplicate key {key!r} in header")
        out[key] = value
    return out


def _is_uint(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _parse_header(f: BinaryIO, size: int) -> tuple[int, dict]:
    if size < 8:
        raise _Malformed(f"file is {size} bytes, too short for the 8-byte header length")
    f.seek(0)
    n = struct.unpack("<Q", f.read(8))[0]
    if n < 2:
        raise _Malformed(f"header length {n} is < 2")
    if n > MAX_HEADER:
        raise _Malformed(f"header length {n} is over the {MAX_HEADER}-byte limit")
    if n > size - 8:
        raise _Malformed(f"header length {n} is larger than the file ({size} bytes)")
    raw = f.read(n)
    try:
        header = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except _Malformed:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise _Malformed(f"header is not UTF-8 JSON: {exc}") from None
    if not isinstance(header, dict):
        raise _Malformed(f"header is a JSON {type(header).__name__}, not an object")
    return n, header


def check_safetensors(f: BinaryIO, size: int) -> list[Finding]:
    """Check an open safetensors file. Never raises for malformed input."""
    try:
        return _check(f, size)
    except _Malformed as exc:
        return [Finding(check="safetensors.malformed", message=str(exc), offset=0)]


def _check(f: BinaryIO, size: int) -> list[Finding]:
    n, header = _parse_header(f, size)
    findings: list[Finding] = []
    data_start = 8 + n
    data_len = size - data_start

    meta = header.pop("__metadata__", None)
    if meta is not None:
        if not isinstance(meta, dict) or not all(isinstance(v, str) for v in meta.values()):
            raise _Malformed("__metadata__ must map strings to strings")
        for key, value in meta.items():
            findings.extend(scan_metadata_string(value, f"__metadata__.{key}"))

    spans: list[tuple[int, int, str]] = []
    for name, entry in header.items():
        if not isinstance(entry, dict) or not {"dtype", "shape", "data_offsets"} <= entry.keys():
            raise _Malformed(f"tensor {name!r} needs dtype, shape and data_offsets")
        dtype, shape, offsets = entry["dtype"], entry["shape"], entry["data_offsets"]
        if not isinstance(dtype, str):
            raise _Malformed(f"tensor {name!r} dtype is not a string")
        if not isinstance(shape, list) or not all(_is_uint(d) for d in shape):
            raise _Malformed(f"tensor {name!r} shape is not a list of non-negative integers")
        if not (isinstance(offsets, list) and len(offsets) == 2 and all(map(_is_uint, offsets))):
            raise _Malformed(f"tensor {name!r} data_offsets is not two non-negative integers")
        begin, end = offsets
        if begin > end:
            raise _Malformed(f"tensor {name!r} data_offsets begin {begin} > end {end}")
        if dtype not in DTYPE_SIZES:
            findings.append(Finding(
                check="safetensors.unknown_dtype", source=name, offset=data_start + begin,
                message=f"tensor {name!r} has unknown dtype {dtype!r}; size not checked"))
        else:
            count = 1
            for d in shape:
                count *= d
            expected = count * DTYPE_SIZES[dtype]
            if end - begin != expected:
                findings.append(Finding(
                    check="safetensors.size_mismatch", source=name, offset=data_start + begin,
                    message=(f"tensor {name!r} {dtype} {shape} needs {expected} bytes but "
                             f"data_offsets span {end - begin}")))
        spans.append((begin, end, name))

    spans.sort()
    prev_end, prev_name = 0, None
    for begin, end, name in spans:
        if begin < prev_end:
            findings.append(Finding(
                check="safetensors.overlap", source=name, offset=data_start + begin,
                message=f"tensor {name!r} overlaps tensor {prev_name!r}"))
        elif begin > prev_end:
            findings.append(Finding(
                check="safetensors.gap", source=name, offset=data_start + prev_end,
                message=f"{begin - prev_end} unused bytes before tensor {name!r} (hidden space)"))
        if end > prev_end:
            prev_end, prev_name = end, name

    if data_len < prev_end:
        findings.append(Finding(
            check="safetensors.truncated", offset=size,
            message=f"data region is {data_len} bytes but tensors need {prev_end}"))
    elif data_len > prev_end:
        extra = data_len - prev_end
        f.seek(data_start + prev_end)
        head = f.read(16)
        findings.append(Finding(
            check="safetensors.trailing_data", offset=data_start + prev_end,
            message=f"{extra} bytes after the last tensor (hidden payload)",
            evidence=hex_evidence(extra, head)))
    return findings
