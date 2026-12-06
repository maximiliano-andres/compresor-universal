"""Protocolos e interfaces desacopladas entre los módulos del sistema."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from app.core.models import (
    CompressionEstimate,
    CompressionRequest,
    CompressionResult,
    DetectedFile,
    FileAnalysis,
    ValidationResult,
)


@runtime_checkable
class FormatDetector(Protocol):
    """Contrato para el motor de identificación real de archivos."""

    def detect(self, path: Path) -> DetectedFile:
        """Identifica el formato real leyendo cabeceras binarias y estructura."""
        ...


@runtime_checkable
class FormatAnalyzer(Protocol):
    """Contrato para analizar un archivo ya detectado."""

    def analyze(self, path: Path, detected: DetectedFile) -> FileAnalysis:
        """Analiza estructura interna, recursos, riesgos y compresibilidad."""
        ...


@runtime_checkable
class FormatAdapter(Protocol):
    """Contrato para plugins/adaptadores específicos por formato."""

    @property
    def name(self) -> str:
        """Identificador único del adaptador."""
        ...

    @property
    def supported_formats(self) -> frozenset[str]:
        """Conjunto de formatos normalizados soportados (ej. {'pdf'}, {'png'})."""
        ...

    def analyze(self, path: Path, detected: DetectedFile) -> FileAnalysis:
        """Inspección específica del formato."""
        ...

    def estimate_fast(self, analysis: FileAnalysis) -> CompressionEstimate:
        """Estimación rápida basada en el análisis estructural (Modo 1)."""
        ...

    def compress(self, request: CompressionRequest) -> CompressionResult:
        """Ejecuta compresión sobre input_path escribiendo en output_path."""
        ...

    def validate(
        self,
        original_path: Path,
        processed_path: Path,
        analysis: FileAnalysis,
    ) -> ValidationResult:
        """Valida integridad estructural y semántica del archivo resultante."""
        ...
