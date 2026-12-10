"""Cálculo eficiente de entropía de Shannon por muestreo de bloques."""

from __future__ import annotations

import math
from pathlib import Path

_SAMPLE_BLOCK_SIZE = 32_768


def compute_sampled_entropy(path: Path, file_size: int) -> float | None:
    """Calcula la entropía de Shannon (0.0 a 8.0 bits/byte) muestreando inicio, medio y fin.

    Evita cargar archivos grandes completos en memoria RAM y usa ``bytes.count`` en C
    para eliminar el sobrecoste de iteración byte a byte en Python.
    """
    if file_size <= 0:
        return None

    chunks: list[bytes] = []
    with path.open("rb") as handle:
        if file_size <= _SAMPLE_BLOCK_SIZE * 3:
            chunks.append(handle.read(file_size))
        else:
            offsets = (
                0,
                max(0, (file_size // 2) - (_SAMPLE_BLOCK_SIZE // 2)),
                max(0, file_size - _SAMPLE_BLOCK_SIZE),
            )
            for offset in offsets:
                handle.seek(offset)
                chunks.append(handle.read(_SAMPLE_BLOCK_SIZE))

    sample = chunks[0] if len(chunks) == 1 else b"".join(chunks)
    total_bytes = len(sample)
    if total_bytes == 0:
        return None

    entropy = 0.0
    inv_total = 1.0 / total_bytes
    for byte_val in range(256):
        count = sample.count(byte_val)
        if count:
            prob = count * inv_total
            entropy -= prob * math.log2(prob)
    return round(min(max(entropy, 0.0), 8.0), 4)
