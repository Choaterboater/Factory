"""Tiny synthetic GGUF / safetensors builders. No real model files are used anywhere."""

from __future__ import annotations

import json
import struct

T_U32, T_STRING, T_ARRAY = 4, 8, 9


def gstr(text: str | bytes) -> bytes:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return struct.pack("<Q", len(data)) + data


def kv_str(key: str, value: str) -> bytes:
    return gstr(key) + struct.pack("<I", T_STRING) + gstr(value)


def kv_u32(key: str, value: int) -> bytes:
    return gstr(key) + struct.pack("<I", T_U32) + struct.pack("<I", value)


def kv_str_array(key: str, values: list[str]) -> bytes:
    body = struct.pack("<IQ", T_STRING, len(values)) + b"".join(gstr(v) for v in values)
    return gstr(key) + struct.pack("<I", T_ARRAY) + body


def tensor_info(name: str, dims: list[int], ggml_type: int, offset: int) -> bytes:
    out = gstr(name) + struct.pack("<I", len(dims))
    out += b"".join(struct.pack("<Q", d) for d in dims)
    return out + struct.pack("<IQ", ggml_type, offset)


def make_gguf(kv=(), tensors=(), data: bytes = b"", data_tail: bytes = b"", *,
              version: int = 3, alignment: int = 32, version_bytes: bytes | None = None) -> bytes:
    """kv: encoded KV byte strings (kv_str/...); tensors: (name, dims, type, offset) tuples.

    Header is zero-padded to `alignment`, then `data`, then `data_tail`.
    """
    head = b"GGUF" + (version_bytes or struct.pack("<I", version))
    head += struct.pack("<QQ", len(tensors), len(kv))
    head += b"".join(kv)
    head += b"".join(tensor_info(*t) for t in tensors)
    head += b"\0" * (-len(head) % alignment)
    return head + data + data_tail




# Worked example from the spec: a F32 [4,2] @0 (32 bytes), b Q8_0 [64] @32 (68 bytes).
EXAMPLE_TENSORS = [("a", [4, 2], 0, 0), ("b", [64], 8, 32)]
EXAMPLE_DATA = bytes(range(1, 33)) + bytes([7]) * 68


def example_gguf(kv=(), tensors=None, data: bytes = EXAMPLE_DATA, data_tail: bytes = b"") -> bytes:
    return make_gguf(kv, EXAMPLE_TENSORS if tensors is None else tensors, data, data_tail)


def make_safetensors(tensors: dict, data: bytes, metadata: dict | None = None,
                     raw_header: bytes | None = None) -> bytes:
    header = dict(tensors)
    if metadata is not None:
        header["__metadata__"] = metadata
    blob = raw_header if raw_header is not None else json.dumps(header).encode()
    return struct.pack("<Q", len(blob)) + blob + data


# F32 [2,2] (16 bytes) then BF16 [3] (6 bytes)
ST_TENSORS = {
    "w": {"dtype": "F32", "shape": [2, 2], "data_offsets": [0, 16]},
    "b": {"dtype": "BF16", "shape": [3], "data_offsets": [16, 22]},
}
ST_DATA = bytes(range(22))


def valid_safetensors(**kw) -> bytes:
    return make_safetensors(ST_TENSORS, ST_DATA, **kw)
