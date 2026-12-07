"""Función worker serializable para ejecución en ProcessPoolExecutor (modo spawn)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil

from app.core.config import Settings
from app.core.logging import configure_logging, get_logger
from app.integrity.pipeline import DocumentPipeline

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class WorkerTask:
    """Carga útil serializable enviada a un proceso worker."""

    job_id: str
    document_id: str
    file_path: str
    settings_dump: dict[str, Any]
    allow_lossy: bool = False
    preserve_metadata: bool = True


@dataclass(frozen=True, slots=True)
class WorkerResult:
    """Resultado serializable devuelto por el worker tras ejecutar el pipeline."""

    job_id: str
    document_id: str
    status: str
    original_size: int
    final_size: int
    saved_bytes: int
    reduction_pct: float
    algorithm: str
    detected_format: str
    sha256_original: str
    sha256_output: str | None
    published_path: str | None
    validation_passed: bool
    validation_report: dict[str, Any]
    duration_ms: float
    cpu_percent: float
    ram_peak_mb: float
    warnings: tuple[str, ...]
    error: str | None


def execute_worker_task(task: WorkerTask) -> WorkerResult:
    """Ejecuta ``DocumentPipeline.process_file`` en un proceso aislado con telemetría."""
    proc = psutil.Process(os.getpid())
    proc.cpu_percent(interval=None)
    t0 = time.perf_counter()

    settings = Settings.model_validate(task.settings_dump)
    configure_logging(
        log_level=settings.log_level,
        json_logs=settings.log_json,
        log_dir=settings.resolved_logs_dir,
    )
    pipeline = DocumentPipeline(settings)

    outcome = pipeline.process_file(
        Path(task.file_path),
        job_id=task.job_id,
        allow_lossy=task.allow_lossy,
        preserve_metadata=task.preserve_metadata,
    )

    duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    cpu_pct = round(float(proc.cpu_percent(interval=None)), 2)
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)

    orig_size = outcome.detected.file_size
    final_size = (
        outcome.published_path.stat().st_size
        if outcome.published_path is not None and outcome.published_path.is_file()
        else orig_size
    )
    saved_bytes = max(0, orig_size - final_size)
    reduction_pct = (
        round((saved_bytes / orig_size) * 100.0, 2) if orig_size > 0 and saved_bytes > 0 else 0.0
    )
    algorithm = outcome.compression.algorithm if outcome.compression is not None else "none"
    val_passed = (
        outcome.validation.passed
        if outcome.validation is not None
        else outcome.status == "skipped_already_optimal"
    )
    warnings = list(outcome.compression.warnings) if outcome.compression is not None else []
    if ram_mb > settings.max_ram_per_worker_mb:
        warnings.append(
            f"Advertencia de recursos: RSS del worker ({ram_mb} MB) superó "
            f"el umbral configurado ({settings.max_ram_per_worker_mb} MB)."
        )

    val_report: dict[str, Any] = (
        outcome.validation.model_dump(mode="json")
        if outcome.validation is not None
        else {"status": outcome.status}
    )
    val_report["warnings"] = warnings

    return WorkerResult(
        job_id=task.job_id,
        document_id=task.document_id,
        status=outcome.status,
        original_size=orig_size,
        final_size=final_size,
        saved_bytes=saved_bytes,
        reduction_pct=reduction_pct,
        algorithm=algorithm,
        detected_format=outcome.detected.detected_format,
        sha256_original=outcome.analysis.sha256_original,
        sha256_output=outcome.validation.sha256_output if outcome.validation else None,
        published_path=str(outcome.published_path) if outcome.published_path else None,
        validation_passed=val_passed,
        validation_report=val_report,
        duration_ms=duration_ms,
        cpu_percent=cpu_pct,
        ram_peak_mb=ram_mb,
        warnings=tuple(warnings),
        error=outcome.error,
    )
