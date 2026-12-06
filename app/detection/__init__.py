"""Módulo de identificación real de formatos (File Detection Engine)."""

from app.detection.engine import FileDetectionEngine
from app.detection.signatures import FORMAT_CATALOG, FormatSpec

__all__ = ["FORMAT_CATALOG", "FileDetectionEngine", "FormatSpec"]
