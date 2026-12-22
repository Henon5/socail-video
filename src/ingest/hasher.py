"""Streaming SHA-256 of file bytes. Never .read() the whole file."""

from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK_SIZE = 64 * 1024  # 64 KB


def sha256_file(path: str | Path, chunk_size: int = CHUNK_SIZE) -> str:
    """Rolling SHA-256 of a file's bytes. Returns 64-char lowercase hex."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()
