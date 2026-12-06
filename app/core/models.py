"""Contratos de datos inmutables entre módulos del sistema."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import (
    CompressionMode,
    ConfidenceLevel,
    EstimationMode,
    FileCategory,
    RiskLevel,
    SupportStatus,
)


class FrozenModel(BaseModel):
    """Base inmutable para todos los contratos entre módulos."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class DetectedFile(FrozenModel):
    """Resultado del File Detection Engine sobre un archivo de entrada."""

    path: Path
    file_size: int = Field(ge=0)
    declared_extension: str
    detected_format: str
    category: FileCategory
    mime_type: str
    magic_signature_hex: str = ""
    extension_mismatch: bool = False
    is_encrypted: bool = False
    is_signed: bool = False
    is_corrupted: bool = False
    is_container: bool = False
    container_entries_count: int | None = Field(default=None, ge=0)
    warnings: tuple[str, ...] = ()


class FileAnalysis(FrozenModel):
    """Resultado del File Analysis Engine antes de estimar o comprimir."""

    detected_file: DetectedFile
    sha256_original: str = Field(min_length=64, max_length=64)
    structure_summary: dict[str, Any] = Field(default_factory=dict)
    embedded_resources_count: int = Field(default=0, ge=0)
    embedded_images_bytes: int = Field(default=0, ge=0)
    metadata_bytes: int = Field(default=0, ge=0)
    duplicate_elements_estimate: int = Field(default=0, ge=0)
    entropy_score: float | None = Field(default=None, ge=0.0, le=8.0)
    already_compressed: bool = False
    lossless_supported: bool = False
    support_status: SupportStatus = SupportStatus.UNSUPPORTED
    risk_level: RiskLevel = RiskLevel.MEDIUM
    recommended_technique: str | None = None
    blockers: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


class CompressionEstimate(FrozenModel):
    """Resultado del Compression Estimator (Modos 1, 2 y 3)."""

    mode: EstimationMode
    original_size: int = Field(ge=0)
    estimated_size: int | None = Field(default=None, ge=0)
    actual_size: int | None = Field(default=None, ge=0)
    estimated_saved_bytes: int | None = Field(default=None, ge=0)
    estimated_reduction_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    estimated_duration_sec: float | None = Field(default=None, ge=0.0)
    recommended_technique: str
    risk_level: RiskLevel
    confidence: ConfidenceLevel
    notes: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _validate_unknown_consistency(self) -> CompressionEstimate:
        if self.confidence == ConfidenceLevel.UNKNOWN and self.estimated_size is not None:
            raise ValueError(
                "Si confidence es UNKNOWN, estimated_size debe ser None para no inventar cifras."
            )
        return self


class CompressionRequest(FrozenModel):
    """Solicitud inmutable para ejecutar un adaptador de compresión."""

    input_path: Path
    output_path: Path
    analysis: FileAnalysis
    allow_lossy: bool = False
    preserve_metadata: bool = True
    timeout_seconds: int = Field(default=300, ge=5)


class CompressionResult(FrozenModel):
    """Resultado devuelto por un adaptador del Compression Engine."""

    success: bool
    output_path: Path | None = None
    algorithm: str
    compression_mode: CompressionMode
    original_size: int = Field(ge=0)
    final_size: int = Field(ge=0)
    duration_ms: float = Field(ge=0.0)
    warnings: tuple[str, ...] = ()
    error: str | None = None

    @property
    def saved_bytes(self) -> int:
        if not self.success or self.final_size >= self.original_size:
            return 0
        return self.original_size - self.final_size

    @property
    def reduction_pct(self) -> float:
        if self.original_size == 0 or self.saved_bytes == 0:
            return 0.0
        return round((self.saved_bytes / self.original_size) * 100.0, 2)


class CheckDetail(FrozenModel):
    """Detalle individual de una comprobación de integridad."""

    name: str
    passed: bool
    message: str = ""


class ValidationResult(FrozenModel):
    """Resultado consolidado del Integrity Validator."""

    passed: bool
    original_intact: bool
    sha256_original_before: str = Field(min_length=64, max_length=64)
    sha256_original_after: str = Field(min_length=64, max_length=64)
    sha256_output: str | None = Field(default=None, min_length=64, max_length=64)
    binary_checks: tuple[CheckDetail, ...] = ()
    structural_checks: tuple[CheckDetail, ...] = ()
    semantic_checks: tuple[CheckDetail, ...] = ()
    failure_reasons: tuple[str, ...] = ()
    validated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _ensure_original_intact_consistency(self) -> ValidationResult:
        if self.passed and not self.original_intact:
            raise ValueError("Una validación no puede aprobarse si el original no está intacto.")
        if self.original_intact and self.sha256_original_before != self.sha256_original_after:
            raise ValueError(
                "original_intact=True es inconsistente con hashes originales distintos."
            )
        return self
