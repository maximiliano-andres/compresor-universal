"""Orquestador transaccional por documento con validación estricta y publicación atómica."""

from __future__ import annotations

from pathlib import Path

from app.analysis.engine import FileAnalysisEngine
from app.compression.engine import CompressionEngine
from app.core.config import Settings
from app.core.enums import CompressionMode, RiskLevel
from app.core.models import (
    CompressionEstimate,
    CompressionResult,
    DetectedFile,
    FileAnalysis,
    FrozenModel,
    ValidationResult,
)
from app.detection.engine import FileDetectionEngine
from app.estimation.estimator import CompressionEstimator
from app.integrity.validator import IntegrityValidator
from app.storage.manager import StorageManager


class PipelineOutcome(FrozenModel):
    """Resultado integral y auditable de procesar un documento."""

    status: str  # published | skipped_already_optimal | blocked | rejected_validation | failed
    detected: DetectedFile
    analysis: FileAnalysis
    estimate: CompressionEstimate | None = None
    compression: CompressionResult | None = None
    validation: ValidationResult | None = None
    published_path: Path | None = None
    error: str | None = None


class DocumentPipeline:
    """Ejecuta Detección -> Análisis -> Compresión -> Validación -> Publicación Atómica.

    Garantías:
    - El archivo original nunca se modifica ni se reemplaza.
    - Ningún archivo cuya validación falle se publica en ``processed/``.
    - Todos los temporales se eliminan automáticamente al salir de ``staging_workspace``.
    """

    def __init__(
        self,
        settings: Settings,
        storage: StorageManager | None = None,
        detector: FileDetectionEngine | None = None,
        analyzer: FileAnalysisEngine | None = None,
        estimator: CompressionEstimator | None = None,
        compressor: CompressionEngine | None = None,
        validator: IntegrityValidator | None = None,
    ) -> None:
        self._settings = settings
        self.storage = storage or StorageManager(settings)
        self.storage.ensure_directories()
        self.detector = detector or FileDetectionEngine(settings)
        self.analyzer = analyzer or FileAnalysisEngine(settings, self.storage)
        self.estimator = estimator or CompressionEstimator(settings, self.storage)
        self.compressor = compressor or CompressionEngine(settings, self.storage)
        self.validator = validator or IntegrityValidator(settings, self.storage)

    def process_file(
        self,
        path: Path,
        *,
        job_id: str | None = None,
        allow_lossy: bool = False,
        preserve_metadata: bool = True,
        subfolder: str | None = None,
    ) -> PipelineOutcome:
        """Procesa un documento de principio a fin con rollback automático ante cualquier fallo."""
        detected = self.detector.detect(path)
        analysis = self.analyzer.analyze(detected.path, detected)

        if analysis.risk_level == RiskLevel.BLOCKED or not analysis.lossless_supported:
            return PipelineOutcome(
                status="blocked",
                detected=detected,
                analysis=analysis,
                error="; ".join(analysis.blockers) or "Formato bloqueado o no soportado.",
            )

        with self.storage.staging_workspace(job_id or detected.path.stem) as workspace:
            staged_out = workspace / detected.path.name
            comp_result = self.compressor.compress(
                analysis=analysis,
                output_path=staged_out,
                allow_lossy=allow_lossy,
                preserve_metadata=preserve_metadata,
            )

            if not comp_result.success:
                return PipelineOutcome(
                    status="failed",
                    detected=detected,
                    analysis=analysis,
                    compression=comp_result,
                    error=comp_result.error,
                )

            # Si el archivo ya estaba óptimo (0% ahorro), no publicar duplicado
            if (
                comp_result.compression_mode == CompressionMode.PASSTHROUGH
                or comp_result.output_path is None
            ):
                actual_est = self.estimator.build_actual_estimate(analysis, comp_result)
                return PipelineOutcome(
                    status="skipped_already_optimal",
                    detected=detected,
                    analysis=analysis,
                    estimate=actual_est,
                    compression=comp_result,
                )

            # Validación obligatoria de integridad binaria, estructural y semántica
            validation = self.validator.validate(
                original_path=detected.path,
                processed_path=comp_result.output_path,
                analysis=analysis,
                compression_mode=comp_result.compression_mode,
            )

            if not validation.passed:
                return PipelineOutcome(
                    status="rejected_validation",
                    detected=detected,
                    analysis=analysis,
                    compression=comp_result,
                    validation=validation,
                    published_path=None,
                    error="; ".join(validation.failure_reasons),
                )

            published = self.storage.publish_processed(
                staged_file=comp_result.output_path,
                original_file=detected.path,
                original_sha256_before=analysis.sha256_original,
                subfolder=subfolder,
            )
            actual_est = self.estimator.build_actual_estimate(analysis, comp_result)

            return PipelineOutcome(
                status="published",
                detected=detected,
                analysis=analysis,
                estimate=actual_est,
                compression=comp_result,
                validation=validation,
                published_path=published,
            )
