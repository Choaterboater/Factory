"""Bounded GGUF parser and exact layout check.

Every length and count is checked against the bytes left in the file before it is used, so a
hostile header can neither allocate memory nor loop for long. The tensor data region itself is
never read: only padding and gap bytes, which are small.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import BinaryIO

from .findings import Finding, hex_evidence
from .templates import scan_metadata_string, template_from_bytes

DEFAULT_ALIGNMENT = 32
MAX_ARRAY_DEPTH = 4
MAX_METADATA_STRING = 1 << 20
TEMPLATE_KEY = "tokenizer.chat_template"

# type id -> (name, block size in elements, bytes per block)
GGML_TYPES: dict[int, tuple[str, int, int]] = {
    0: ("F32", 1, 4), 1: ("F16", 1, 2), 2: ("Q4_0", 32, 18), 3: ("Q4_1", 32, 20),
    6: ("Q5_0", 32, 22), 7: ("Q5_1", 32, 24), 8: ("Q8_0", 32, 34), 9: ("Q8_1", 32, 36),
    10: ("Q2_K", 256, 84), 11: ("Q3_K", 256, 110), 12: ("Q4_K", 256, 144),
    13: ("Q5_K", 256, 176), 14: ("Q6_K", 256, 210), 15: ("Q8_K", 256, 292),
    16: ("IQ2_XXS", 256, 66), 17: ("IQ2_XS", 256, 74), 18: ("IQ3_XXS", 256, 98),
    19: ("IQ1_S", 256, 50), 20: ("IQ4_NL", 32, 18), 21: ("IQ3_S", 256, 110),
    22: ("IQ2_S", 256, 82), 23: ("IQ4_XS", 256, 136), 24: ("I8", 1, 1), 25: ("I16", 1, 2),
    26: ("I32", 1, 4), 27: ("I64", 1, 8), 28: ("F64", 1, 8), 29: ("IQ1_M", 256, 56),
    30: ("BF16", 1, 2), 34: ("TQ1_0", 256, 54), 35: ("TQ2_0", 256, 66), 39: ("MXFP4", 32, 17),
}

# metadata value type -> struct format for fixed-size scalars
_SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?",
            10: "<Q", 11: "<q", 12: "<d"}
T_UINT32, T_STRING, T_ARRAY = 4, 8, 9


class Malformed(Exception):
    def __init__(self, message: str, offset: int):
        super().__init__(message)
        self.offset = offset


def align_up(value: int, alignment: int) -> int:
    return (value + alignment - 1) // alignment * alignment


def tensor_nbytes(dims: list[int], ggml_type: int) -> int:
    """Bytes a tensor occupies; dims[0] must be a multiple of the type's block size."""
    _, block, size = GGML_TYPES[ggml_type]
    n = 1
    for d in dims:
        n *= d
    return n // block * size


class _Reader:
    def __init__(self, f: BinaryIO, size: int):
        self.f = f
        self.size = size
        self.pos = 0

    @property
    def remaining(self) -> int:
        return self.size - self.pos

    def need(self, n: int, what: str) -> None:
        if n < 0 or n > self.remaining:
            raise Malformed(f"{what} needs {n} bytes but only {self.remaining} remain", self.pos)

    def read(self, n: int, what: str) -> bytes:
        self.need(n, what)
        data = self.f.read(n)
        if len(data) != n:
            raise Malformed(f"short read in {what}", self.pos)
        self.pos += n
        return data

    def skip(self, n: int, what: str) -> None:
        self.need(n, what)
        self.pos += n
        self.f.seek(self.pos)

    def unpack(self, fmt: str, what: str):
        return struct.unpack(fmt, self.read(struct.calcsize(fmt), what))[0]

    def u32(self, what: str) -> int:
        return self.unpack("<I", what)

    def u64(self, what: str) -> int:
        return self.unpack("<Q", what)

    def string_len(self, what: str) -> int:
        n = self.u64(what + " length")
        self.need(n, what)
        return n


@dataclass
class _Tensor:
    name: str
    dims: list[int]
    ggml_type: int
    offset: int
    info_pos: int


@dataclass
class GgufResult:
    findings: list[Finding] = field(default_factory=list)
    templates: dict[str, str] = field(default_factory=dict)
    version: int | None = None


def _skip_value(r: _Reader, vtype: int, depth: int, at: int) -> None:
    if vtype in _SCALARS:
        r.skip(struct.calcsize(_SCALARS[vtype]), "metadata value")
    elif vtype == T_STRING:
        r.skip(r.string_len("string value"), "string value")
    elif vtype == T_ARRAY:
        if depth >= MAX_ARRAY_DEPTH:
            raise Malformed(f"arrays nested deeper than {MAX_ARRAY_DEPTH}", at)
        etype = r.u32("array element type")
        count = r.u64("array count")
        if count > r.remaining:
            raise Malformed(f"array count {count} exceeds the {r.remaining} bytes left", r.pos)
        if etype in _SCALARS:
            r.skip(count * struct.calcsize(_SCALARS[etype]), "array elements")
        elif etype in (T_STRING, T_ARRAY):
            for _ in range(count):
                _skip_value(r, etype, depth + 1, at)
        else:
            raise Malformed(f"unknown array element type {etype}", r.pos)
    else:
        raise Malformed(f"unknown metadata value type {vtype}", at)


def _parse(f: BinaryIO, size: int, result: GgufResult) -> None:
    r = _Reader(f, size)
    findings = result.findings
    f.seek(0)
    if size < 4 or f.read(4) != b"GGUF":
        raise Malformed("bad magic: not a GGUF file", 0)
    r.pos = 4
    version = r.u32("version")
    result.version = version
    if version not in (2, 3):
        findings.append(Finding(
            check="gguf.unsupported_version", offset=4,
            message=f"GGUF version {version} (0x{version:08x}) is not 2 or 3; layout not checked"))
        return
    tensor_count = r.u64("tensor count")
    kv_count = r.u64("metadata count")
    if kv_count > r.remaining:
        raise Malformed(f"metadata count {kv_count} exceeds file size", 16)
    if tensor_count > r.remaining:
        raise Malformed(f"tensor count {tensor_count} exceeds file size", 8)

    alignment = DEFAULT_ALIGNMENT
    for _ in range(kv_count):
        key_at = r.pos
        key = r.read(r.string_len("metadata key"), "metadata key").decode("utf-8", "replace")
        vtype = r.u32("metadata value type")
        value_at = r.pos
        if key == "general.alignment":
            if vtype != T_UINT32:
                raise Malformed("general.alignment is not a UINT32", key_at)
            alignment = r.u32("general.alignment")
            if alignment == 0 or alignment & (alignment - 1):
                raise Malformed(f"general.alignment {alignment} is not a power of two", value_at)
            continue
        if vtype != T_STRING:
            _skip_value(r, vtype, 0, value_at)
            continue
        n = r.string_len("string value")
        is_template = key == TEMPLATE_KEY or key.startswith(TEMPLATE_KEY + ".")
        if is_template or n <= MAX_METADATA_STRING:
            text = template_from_bytes(r.read(n, "string value"))
            if is_template:
                result.templates[key] = text
            else:
                findings.extend(scan_metadata_string(text, key))
        else:
            r.skip(n, "string value")

    tensors: list[_Tensor] = []
    for _ in range(tensor_count):
        info_pos = r.pos
        name = r.read(r.string_len("tensor name"), "tensor name").decode("utf-8", "replace")
        n_dims = r.u32("tensor n_dims")
        if not 1 <= n_dims <= 4:
            raise Malformed(f"tensor {name!r} has n_dims {n_dims} (must be 1..4)", info_pos)
        dims = [r.u64("tensor dim") for _ in range(n_dims)]
        if any(d < 1 for d in dims):
            raise Malformed(f"tensor {name!r} has a dimension < 1: {dims}", info_pos)
        ggml_type = r.u32("tensor type")
        offset = r.u64("tensor offset")
        if offset % alignment:
            raise Malformed(
                f"tensor {name!r} offset {offset} is not a multiple of {alignment}", info_pos)
        if ggml_type in GGML_TYPES:
            tname, block, _ = GGML_TYPES[ggml_type]
            if dims[0] % block:
                raise Malformed(
                    f"tensor {name!r} ne[0]={dims[0]} is not a multiple of the {tname} "
                    f"block size {block}", info_pos)
        tensors.append(_Tensor(name, dims, ggml_type, offset, info_pos))

    end_of_infos = r.pos
    data_start = align_up(end_of_infos, alignment)
    _check_layout(f, size, tensors, end_of_infos, data_start, alignment, findings)


def _read_at(f: BinaryIO, pos: int, n: int) -> bytes:
    f.seek(pos)
    return f.read(n)


def _check_zero(f: BinaryIO, start: int, end: int, where: str, findings: list[Finding]) -> None:
    if end <= start:
        return
    data = _read_at(f, start, end - start)
    if any(data):
        first = next(i for i, b in enumerate(data) if b)
        findings.append(Finding(
            check="gguf.nonzero_padding", offset=start + first,
            message=f"non-zero byte in alignment padding ({where})",
            evidence=hex_evidence(len(data), data)))


def _check_layout(f: BinaryIO, size: int, tensors: list[_Tensor], end_of_infos: int,
                  data_start: int, alignment: int, findings: list[Finding]) -> None:
    unknown: dict[int, list[str]] = {}
    for t in tensors:
        if t.ggml_type not in GGML_TYPES:
            unknown.setdefault(t.ggml_type, []).append(t.name)
    if unknown:
        for type_id, names in sorted(unknown.items()):
            findings.append(Finding(
                check="gguf.unknown_tensor_type", offset=None,
                message=(f"ggml type {type_id} is not known ({len(names)} tensor(s), first "
                         f"{names[0]!r}); the data layout cannot be fully checked")))
        known_end = max(
            (data_start + t.offset + tensor_nbytes(t.dims, t.ggml_type)
             for t in tensors if t.ggml_type in GGML_TYPES), default=data_start)
        if size < known_end:
            findings.append(Finding(
                check="gguf.truncated", offset=size,
                message=f"file is {size} bytes but known tensors need {known_end}"))
        return

    spans = sorted(
        (t.offset, t.offset + tensor_nbytes(t.dims, t.ggml_type), t.name) for t in tensors)
    if not spans:
        end = data_start
        if size < end_of_infos:
            findings.append(Finding(
                check="gguf.truncated", offset=size,
                message=f"file ends at {size}, before the end of the header ({end_of_infos})"))
            return
        _check_end(f, size, end_of_infos, end, alignment, findings, allow_short=True)
        return

    end = data_start + max(s[1] for s in spans)
    if size < end:
        findings.append(Finding(
            check="gguf.truncated", offset=size,
            message=f"file is {size} bytes but the last tensor ends at {end}"))
        return

    _check_zero(f, end_of_infos, data_start, "between header and tensor data", findings)
    prev_end = 0
    prev_name = None
    for start, stop, name in spans:
        if start < prev_end:
            findings.append(Finding(
                check="gguf.overlap", offset=data_start + start,
                message=f"tensor {name!r} overlaps tensor {prev_name!r}"))
        elif start - prev_end >= alignment:
            gap = start - prev_end
            head = _read_at(f, data_start + prev_end, min(gap, 16))
            findings.append(Finding(
                check="gguf.gap", offset=data_start + prev_end,
                message=(f"{gap} unused bytes before tensor {name!r} (hidden space)"),
                evidence=hex_evidence(gap, head)))
        else:
            _check_zero(f, data_start + prev_end, data_start + start,
                        f"before tensor {name!r}", findings)
        if stop > prev_end:
            prev_end, prev_name = stop, name
    _check_end(f, size, end, end, alignment, findings, allow_short=False)


def _check_end(f: BinaryIO, size: int, low: int, end: int, alignment: int,
               findings: list[Finding], allow_short: bool) -> None:
    limit = align_up(end, alignment)
    pad_from = low if allow_short else end
    _check_zero(f, pad_from, min(size, limit), "after the last tensor", findings)
    if size > limit:
        extra = size - limit
        head = _read_at(f, limit, 16)
        findings.append(Finding(
            check="gguf.trailing_data", offset=limit,
            message=f"{extra} bytes after the end of the tensor data (hidden payload)",
            evidence=hex_evidence(extra, head)))


def check_gguf(f: BinaryIO, size: int) -> GgufResult:
    """Parse and check an open GGUF file. Never raises for malformed input."""
    result = GgufResult()
    try:
        _parse(f, size, result)
    except Malformed as exc:
        result.findings.append(
            Finding(check="gguf.malformed", message=str(exc), offset=exc.offset))
    return result
