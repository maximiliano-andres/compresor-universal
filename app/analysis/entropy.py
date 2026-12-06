"""Cálculo eficiente de entropía de Shannon por muestreo de bloques."""

from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

_SAMPLE_BLOCK_SIZE = 32_768


def compute_sampled_entropy(path: Path, file_size: int) -> float | None:
    """Calcula la entropía de Shannon (0.0 a 8.0 bits/byte) muestreando inicio, medio y fin.

    Evita cargar archivos grandes completos en memoria RAM.
    """
    if file_size <= 0:
        return None

    counts: Counter[int] = Counter()
    total_bytes = 0

    with path.open("rb") as handle:
        if file_size <= _SAMPLE_BLOCK_SIZE * 3:
            data = handle.read(file_size)
            counts.update(data)
            total_bytes = len(data)
        else:
            offsets = (
                0,
                max(0, (file_size // 2) - (_SAMPLE_BLOCK_SIZE // 2)),
                max(0, file_size - _SAMPLE_BLOCK_SIZE),
            )
            for offset in offsets:
                handle.seek(offset)
                chunk = handle.read(_SAMPLE_BLOCK_SIZE)
                counts.update(chunk)
                total_bytes += len(chunk)

    if total_bytes == 0:
        return None

    entropy = 0.0
    for count in counts.values():
        prob = count / total_bytes
        entropy -= prob * math.log2(prob)
    return round(min(max(entropy, 0.0), 8.0), 4)
