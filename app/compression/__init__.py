"""Motor de compresión y adaptadores por categoría documental."""

from app.compression.base import BaseCompressorAdapter
from app.compression.engine import CompressionEngine

__all__ = ["BaseCompressorAdapter", "CompressionEngine"]
