"""Pure-Python GGUF binary header & bounded KV metadata inspector."""

from __future__ import annotations

import contextlib
import hashlib
import struct
from pathlib import Path
from typing import BinaryIO

from localflow.schemas import GGUFInspectResponse

_MAX_KV_SCAN = 256
_MAX_STRING_BYTES = 4096
_MAX_SCALAR_ARRAY_SKIP = 256
_SCALAR_SIZES: dict[int, tuple[str, int]] = {
    0: ("<B", 1),
    1: ("<b", 1),
    2: ("<H", 2),
    3: ("<h", 2),
    4: ("<I", 4),
    5: ("<i", 4),
    6: ("<f", 4),
    7: ("<?", 1),
    10: ("<Q", 8),
    11: ("<q", 8),
    12: ("<d", 8),
}
_FILE_TYPE_MAP: dict[int, str] = {
    0: "F32",
    1: "F16",
    2: "Q4_0",
    3: "Q4_1",
    7: "Q8_0",
    8: "Q5_0",
    9: "Q5_1",
    10: "Q2_K",
    11: "Q3_K_S",
    12: "Q3_K_M",
    13: "Q3_K_L",
    14: "Q4_K_S",
    15: "Q4_K_M",
    16: "Q5_K_S",
    17: "Q5_K_M",
    18: "Q6_K",
    30: "BF16",
}


class GGUFValidationError(Exception):
    """Raised when a target GGUF file path is invalid, unsafe, or unreadable."""


def _read_exact(handle: BinaryIO, count: int) -> bytes | None:
    data = handle.read(count)
    return data if len(data) == count else None


def _read_gguf_string(handle: BinaryIO) -> str | None:
    len_bytes = _read_exact(handle, 8)
    if len_bytes is None:
        return None
    (length,) = struct.unpack("<Q", len_bytes)
    if length > _MAX_STRING_BYTES:
        return None
    raw = _read_exact(handle, length)
    if raw is None:
        return None
    return raw.decode("utf-8", errors="replace")


def _parse_early_kv_metadata(
    target: Path,
    metadata_kv_count: int,
) -> tuple[str | None, str | None, int | None, str | None]:
    """Decode architecture, name, context_length, and file_type from early GGUF KV entries."""
    architecture: str | None = None
    model_name: str | None = None
    quantization: str | None = None
    context_candidates: dict[str, int] = {}

    with contextlib.suppress(OSError, struct.error), target.open("rb") as handle:
        handle.seek(24)
        for _ in range(min(metadata_kv_count, _MAX_KV_SCAN)):
            key = _read_gguf_string(handle)
            vtype_bytes = _read_exact(handle, 4)
            if key is None or vtype_bytes is None:
                break
            (vtype,) = struct.unpack("<I", vtype_bytes)

            if vtype == 8:
                val_str = _read_gguf_string(handle)
                if val_str is None:
                    break
                if key == "general.architecture":
                    architecture = val_str
                elif key == "general.name":
                    model_name = val_str
            elif vtype in _SCALAR_SIZES:
                fmt, size = _SCALAR_SIZES[vtype]
                raw = _read_exact(handle, size)
                if raw is None:
                    break
                (scalar,) = struct.unpack(fmt, raw)
                if isinstance(scalar, int):
                    if key.endswith(".context_length"):
                        prefix = key.split(".", 1)[0]
                        context_candidates[prefix] = int(scalar)
                    elif key == "general.file_type":
                        quantization = _FILE_TYPE_MAP.get(int(scalar), f"ftype-{scalar}")
            elif vtype == 9:
                # Safely skip small scalar arrays while halting before tokenizer vocab arrays
                arr_hdr = _read_exact(handle, 12)
                if arr_hdr is None:
                    break
                elem_type, arr_len = struct.unpack("<IQ", arr_hdr)
                if elem_type not in _SCALAR_SIZES or arr_len > _MAX_SCALAR_ARRAY_SKIP:
                    break
                _, elem_size = _SCALAR_SIZES[elem_type]
                if _read_exact(handle, arr_len * elem_size) is None:
                    break
            else:
                break

    ctx_len: int | None = None
    if architecture and architecture in context_candidates:
        ctx_len = context_candidates[architecture]
    elif context_candidates:
        ctx_len = next(iter(context_candidates.values()))
    return architecture, model_name, ctx_len, quantization


def inspect_gguf_file(raw_path: str, allowed_dir: Path | None = None) -> GGUFInspectResponse:
    """Safely inspect GGUF magic header (24 bytes), early KV metadata, and SHA-256.

    When ``allowed_dir`` is supplied (e.g. non-loopback LAN exposure), target paths are
    resolved and strictly confined within ``allowed_dir``. Invalid magic headers fail
    fast without hashing full multi-gigabyte files.
    """
    cleaned = raw_path.strip()
    if not cleaned or "\x00" in cleaned or ".." in Path(cleaned).parts:
        raise GGUFValidationError("Invalid file path: relative '..' traversal and null bytes are rejected.")

    candidate = Path(cleaned).expanduser()
    if allowed_dir is not None:
        base_dir = allowed_dir.resolve()
        target = (candidate if candidate.is_absolute() else base_dir / candidate).resolve()
        if not target.is_relative_to(base_dir):
            raise GGUFValidationError("File path escapes the permitted models directory.")
    else:
        target = candidate.resolve()

    if not target.exists() or not target.is_file():
        raise GGUFValidationError(f"File not found: '{cleaned}'.")

    file_size = target.stat().st_size
    if file_size < 24:
        raise GGUFValidationError("File is smaller than the 24-byte GGUF header.")

    with target.open("rb") as handle:
        header = handle.read(24)
        magic_bytes, version, tensor_count, metadata_kv_count = struct.unpack("<4sIQQ", header)
        magic_str = magic_bytes.decode("ascii", errors="replace")
        valid = magic_bytes == b"GGUF" and 1 <= version <= 10
        if not valid:
            return GGUFInspectResponse(
                file_path=str(target),
                file_size_bytes=file_size,
                sha256="skipped-invalid-gguf",
                magic=magic_str,
                version=version,
                tensor_count=tensor_count,
                metadata_kv_count=metadata_kv_count,
                valid_gguf=False,
            )

        hasher = hashlib.sha256()
        hasher.update(header)
        while chunk := handle.read(1024 * 1024):
            hasher.update(chunk)

    architecture, model_name, context_length, quantization = _parse_early_kv_metadata(
        target, metadata_kv_count
    )
    return GGUFInspectResponse(
        file_path=str(target),
        file_size_bytes=file_size,
        sha256=hasher.hexdigest(),
        magic=magic_str,
        version=version,
        tensor_count=tensor_count,
        metadata_kv_count=metadata_kv_count,
        valid_gguf=True,
        architecture=architecture,
        model_name=model_name,
        context_length=context_length,
        quantization=quantization,
    )
