"""Motor de estimación de compresión en 3 modos (Rápida, Simulación, Definitiva)."""

from __future__ import annotations

import gzip
import json
import re
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from app.core.config import Settings
from app.core.enums import ConfidenceLevel, EstimationMode, RiskLevel, SupportStatus
from app.core.exceptions import OriginalIntegrityError
from app.core.logging import get_logger
from app.core.models import CompressionEstimate, CompressionResult, FileAnalysis
from app.storage.manager import StorageManager

SimulatorFn = Callable[[Path, Path, FileAnalysis], Path | None]

_MAX_SIMULATION_DIRECT_BYTES = 100 * 1024 * 1024  # 100 MB

logger = get_logger(__name__)


class CompressionEstimator:
    """Calcula estimaciones verificables de ahorro sin inventar porcentajes."""

    def __init__(self, settings: Settings, storage: StorageManager | None = None) -> None:
        self._settings = settings
        self._storage = storage or StorageManager(settings)

    def estimate_fast(self, analysis: FileAnalysis) -> CompressionEstimate:
        """Modo 1: Estimación rápida basada exclusivamente en hechos estructurales medibles."""
        detected = analysis.detected_file
        original_size = detected.file_size
        technique = analysis.recommended_technique or "none"

        if analysis.risk_level == RiskLevel.BLOCKED or not analysis.lossless_supported:
            return CompressionEstimate(
                mode=EstimationMode.FAST,
                original_size=original_size,
                estimated_size=None,
                recommended_technique="none",
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.UNKNOWN,
                notes=analysis.blockers
                or ("El formato no admite optimización lossless segura.",),
            )

        summary = analysis.structure_summary
        fmt = detected.detected_format

        # 1. JSON con medición exacta de minificación disponible
        if fmt == "json" and "exact_minified_bytes" in summary:
            est_size = min(original_size, int(summary["exact_minified_bytes"]))
            return self._build_estimate(
                mode=EstimationMode.FAST,
                original_size=original_size,
                estimated_size=est_size,
                duration_sec=max(0.01, original_size / (50 * 1024 * 1024)),
                technique=technique,
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.HIGH,
                notes=("Estimación calculada sobre minificación JSON exacta sin pérdida.",),
            )

        # 2. XML / SVG con sobrecarga de espacios medida
        if fmt in {"xml", "svg"} and "compact_tag_bytes_est" in summary:
            est_size = min(original_size, int(summary["compact_tag_bytes_est"]))
            return self._build_estimate(
                mode=EstimationMode.FAST,
                original_size=original_size,
                estimated_size=est_size,
                duration_sec=max(0.01, original_size / (40 * 1024 * 1024)),
                technique=technique,
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.MEDIUM,
                notes=("Estimación conservadora basada en espacios redundantes entre etiquetas.",),
            )

        # 3. Contenedores ZIP / OOXML / ODF con bytes STORED sin comprimir
        if fmt in {"zip", "docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"}:
            stored_bytes = int(summary.get("stored_bytes", 0))
            # En ODF, 'mimetype' (~40-80 bytes) debe permanecer STORED obligatoriamente
            effective_stored = max(0, stored_bytes - (100 if fmt in {"odt", "ods", "odp"} else 0))
            if effective_stored > 4096 and not analysis.already_compressed:
                # Estimación conservadora (solo sobre entradas STORED con entropía moderada)
                entropy = analysis.entropy_score if analysis.entropy_score is not None else 6.0
                if entropy < 7.5:
                    # Límite teórico de Shannon: entropy / 8.0, con margen de seguridad +10%
                    factor = min(0.95, (entropy / 8.0) + 0.10)
                    saved_on_stored = int(effective_stored * (1.0 - factor))
                    est_size = max(0, original_size - saved_on_stored)
                    return self._build_estimate(
                        mode=EstimationMode.FAST,
                        original_size=original_size,
                        estimated_size=est_size,
                        duration_sec=max(0.05, original_size / (20 * 1024 * 1024)),
                        technique=technique,
                        risk_level=analysis.risk_level,
                        confidence=ConfidenceLevel.LOW,
                        notes=(
                            f"Detectados {effective_stored} bytes sin comprimir (STORED); "
                            "se recomienda Modo 2 (simulación) para precisión alta.",
                        ),
                    )

            return CompressionEstimate(
                mode=EstimationMode.FAST,
                original_size=original_size,
                estimated_size=None,
                recommended_technique=technique,
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.UNKNOWN,
                notes=(
                    "El contenedor ya se encuentra comprimido; ejecute simulación real (Modo 2) "
                    "para determinar si la recompresión o media incrustada ofrece ahorro.",
                ),
            )

        # 4. Otros formatos (PDF, imágenes, archivos comprimidos, texto en contenedor):
        # No inventar porcentajes sin simulación real.
        note = (
            "Estimación rápida insuficiente para calcular ahorro con precisión; "
            "ejecute simulación real (Modo 2)."
        )
        if analysis.already_compressed:
            note = (
                "Archivo con alta entropía o compresión previa; ahorro incierto sin "
                "simulación real (Modo 2)."
            )
        return CompressionEstimate(
            mode=EstimationMode.FAST,
            original_size=original_size,
            estimated_size=None,
            recommended_technique=technique,
            risk_level=analysis.risk_level,
            confidence=ConfidenceLevel.UNKNOWN,
            notes=(note,),
        )

    def estimate_simulation(
        self,
        analysis: FileAnalysis,
        *,
        simulator_fn: SimulatorFn | None = None,
    ) -> CompressionEstimate:
        """Modo 2: Simulación real en staging temporal aislado sin modificar el original."""
        detected = analysis.detected_file
        original_path = detected.path
        original_size = detected.file_size
        technique = analysis.recommended_technique or "none"

        if analysis.risk_level == RiskLevel.BLOCKED or not analysis.lossless_supported:
            return CompressionEstimate(
                mode=EstimationMode.SIMULATION,
                original_size=original_size,
                estimated_size=None,
                recommended_technique="none",
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.UNKNOWN,
                notes=analysis.blockers
                or ("Simulación omitida: formato bloqueado o no soportado.",),
            )

        if original_size > _MAX_SIMULATION_DIRECT_BYTES and simulator_fn is None:
            return CompressionEstimate(
                mode=EstimationMode.SIMULATION,
                original_size=original_size,
                estimated_size=None,
                recommended_technique=technique,
                risk_level=analysis.risk_level,
                confidence=ConfidenceLevel.UNKNOWN,
                notes=(
                    "Archivo supera el umbral de simulación directa (100 MB); "
                    "requiere adaptador de muestreo específico.",
                ),
            )

        start = time.perf_counter()
        with self._storage.staging_workspace("simulation") as workspace:
            staged_output = workspace / f"sim_{original_path.name}"
            produced: Path | None
            if simulator_fn is not None:
                produced = simulator_fn(original_path, staged_output, analysis)
            else:
                produced = self._run_builtin_simulation(original_path, staged_output, analysis)

            elapsed = round(time.perf_counter() - start, 4)

            # Verificar que el original no haya sufrido ninguna alteración
            sha_after = self._storage.compute_sha256(original_path)
            if sha_after != analysis.sha256_original:
                raise OriginalIntegrityError(
                    "Violación crítica: el archivo original cambió durante la simulación."
                )

            if produced is None or not produced.is_file():
                logger.warning(
                    "estimation_simulation_unavailable",
                    module_folder="app/estimation",
                    file_path=str(original_path),
                    parent_dir=str(original_path.parent),
                    detected_format=detected.detected_format,
                    technique=technique,
                )
                return CompressionEstimate(
                    mode=EstimationMode.SIMULATION,
                    original_size=original_size,
                    estimated_size=None,
                    estimated_duration_sec=elapsed,
                    recommended_technique=technique,
                    risk_level=analysis.risk_level,
                    confidence=ConfidenceLevel.UNKNOWN,
                    notes=(
                        "No hay simulador disponible aún para este formato; "
                        "no se reporta ahorro estimado.",
                    ),
                )

            sim_size = produced.stat().st_size

        # Si el resultado simulado no reduce tamaño, reportar 0% de ahorro honestamente
        effective_size = min(original_size, sim_size)
        logger.info(
            "estimation_simulation_completed",
            module_folder="app/estimation",
            file_path=str(original_path),
            parent_dir=str(original_path.parent),
            detected_format=detected.detected_format,
            original_size=original_size,
            simulated_size=sim_size,
            effective_size=effective_size,
            elapsed_sec=elapsed,
        )
        notes = (
            ("Simulación real completada en copia temporal aislada.",)
            if sim_size < original_size
            else (
                "Simulación completada: el archivo ya está óptimo y no se reduce con esta técnica.",
            )
        )
        return self._build_estimate(
            mode=EstimationMode.SIMULATION,
            original_size=original_size,
            estimated_size=effective_size,
            duration_sec=elapsed,
            technique=technique,
            risk_level=analysis.risk_level,
            confidence=ConfidenceLevel.HIGH,
            notes=notes,
        )

    def build_actual_estimate(
        self,
        analysis: FileAnalysis,
        result: CompressionResult,
    ) -> CompressionEstimate:
        """Modo 3: Registra los valores reales obtenidos tras el procesamiento definitivo."""
        effective_final = (
            min(result.original_size, result.final_size)
            if result.success
            else result.original_size
        )
        return CompressionEstimate(
            mode=EstimationMode.ACTUAL,
            original_size=result.original_size,
            estimated_size=effective_final,
            actual_size=result.final_size,
            estimated_saved_bytes=result.saved_bytes,
            estimated_reduction_pct=result.reduction_pct,
            estimated_duration_sec=round(result.duration_ms / 1000.0, 4),
            recommended_technique=result.algorithm,
            risk_level=analysis.risk_level,
            confidence=ConfidenceLevel.HIGH,
            notes=result.warnings,
        )

    @staticmethod
    def _run_builtin_simulation(
        original_path: Path,
        staged_output: Path,
        analysis: FileAnalysis,
    ) -> Path | None:
        fmt = analysis.detected_file.detected_format

        if fmt == "json":
            raw = original_path.read_text(encoding="utf-8-sig")
            parsed = json.loads(raw)
            minified = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
            staged_output.write_text(minified, encoding="utf-8")
            return staged_output

        if fmt in {"xml", "svg"}:
            text = original_path.read_text(encoding="utf-8-sig")
            compact = re.sub(r">\s+<", "><", text.strip())
            staged_output.write_text(compact, encoding="utf-8")
            return staged_output

        if fmt in {"zip", "docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"}:
            is_odf = fmt in {"odt", "ods", "odp"}
            with (
                zipfile.ZipFile(original_path, "r") as zin,
                zipfile.ZipFile(
                    staged_output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
                ) as zout,
            ):
                infos = zin.infolist()
                if is_odf:
                    for info in infos:
                        if info.filename == "mimetype":
                            zout.writestr(
                                info.filename,
                                zin.read(info),
                                compress_type=zipfile.ZIP_STORED,
                            )
                            break
                for info in infos:
                    if is_odf and info.filename == "mimetype":
                        continue
                    data = zin.read(info)
                    zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
            return staged_output

        if analysis.support_status == SupportStatus.SUPPORTED_CONTAINER_ONLY:
            with (
                original_path.open("rb") as src,
                gzip.open(staged_output, "wb", compresslevel=9) as dst,
            ):
                while chunk := src.read(262_144):
                    dst.write(chunk)
            return staged_output

        return None

    @staticmethod
    def _build_estimate(
        *,
        mode: EstimationMode,
        original_size: int,
        estimated_size: int,
        duration_sec: float,
        technique: str,
        risk_level: RiskLevel,
        confidence: ConfidenceLevel,
        notes: tuple[str, ...],
    ) -> CompressionEstimate:
        saved = max(0, original_size - estimated_size)
        pct = round((saved / original_size) * 100.0, 2) if original_size > 0 and saved > 0 else 0.0
        return CompressionEstimate(
            mode=mode,
            original_size=original_size,
            estimated_size=estimated_size,
            estimated_saved_bytes=saved,
            estimated_reduction_pct=pct,
            estimated_duration_sec=duration_sec,
            recommended_technique=technique,
            risk_level=risk_level,
            confidence=confidence,
            notes=notes,
        )
