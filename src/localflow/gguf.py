"""Pure-Python GGUF binary header inspector and integrity verifier."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from localflow.schemas import GGUFInspectResponse


class GGUFValidationError(Exception):
    """Raised when a target GGUF file path is invalid, unsafe, or unreadable."""


def inspect_gguf_file(raw_path: str) -> GGUFInspectResponse:
    """Safely inspect GGUF magic header (24 bytes), version, counts, and SHA-256."""
    cleaned = raw_path.strip()
    if not cleaned or "\x00" in cleaned or ".." in Path(cleaned).parts:
        raise GGUFValidationError("Invalid file path: relative '..' traversal and null bytes are rejected.")
    target = Path(cleaned).expanduser().resolve()
    if not target.exists() or not target.is_file():
        raise GGUFValidationError(f"File not found: '{cleaned}'.")

    file_size = target.stat().st_size
    if file_size < 24:
        raise GGUFValidationError("File is smaller than the 24-byte GGUF header.")

    hasher = hashlib.sha256()
    with target.open("rb") as handle:
        header = handle.read(24)
        hasher.update(header)
        while chunk := handle.read(1024 * 1024):
            hasher.update(chunk)

    magic_bytes, version, tensor_count, metadata_kv_count = struct.unpack("<4sIQQ", header)
    magic_str = magic_bytes.decode("ascii", errors="replace")
    valid = magic_bytes == b"GGUF" and 1 <= version <= 10
    return GGUFInspectResponse(
        file_path=str(target),
        file_size_bytes=file_size,
        sha256=hasher.hexdigest(),
        magic=magic_str,
        version=version,
        tensor_count=tensor_count,
        metadata_kv_count=metadata_kv_count,
        valid_gguf=valid,
    )
