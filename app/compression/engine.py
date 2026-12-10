"""Motor principal de compresión con registro modular de adaptadores por formato."""

from __future__ import annotations

from pathlib import Path

from app.compression.base import BaseCompressorAdapter
from app.core.config import Settings
from app.core.enums import CompressionMode, RiskLevel
from app.core.exceptions import OriginalIntegrityError
from app.core.logging import get_logger
from app.core.models import CompressionRequest, CompressionResult, FileAnalysis
from app.security.guard import SecurityGuard
from app.storage.manager import StorageManager

logger = get_logger(__name__)


class CompressionEngine:
    """Despacha solicitudes de compresión al adaptador adecuado con seguridad e integridad."""

    def __init__(
        self,
        settings: Settings,
        storage: StorageManager | None = None,
        guard: SecurityGuard | None = None,
        adapters: list[BaseCompressorAdapter] | None = None,
    ) -> None:
        self._settings = settings
        self._storage = storage or StorageManager(settings)
        self._guard = guard or SecurityGuard(settings)
        self._registry: dict[str, BaseCompressorAdapter] = {}

        if adapters is not None:
            for adapter in adapters:
                self.register(adapter)
        else:
            self._register_default_adapters()

    def register(self, adapter: BaseCompressorAdapter) -> None:
        """Registra un adaptador para todos sus formatos soportados."""
        for fmt in adapter.supported_formats:
            self._registry[fmt] = adapter

    def get_adapter(self, format_id: str) -> BaseCompressorAdapter | None:
        """Devuelve el adaptador registrado para un formato o None si no existe."""
        return self._registry.get(format_id)

    @property
    def registered_formats(self) -> frozenset[str]:
        return frozenset(self._registry.keys())

    def compress(
        self,
        *,
        analysis: FileAnalysis,
        output_path: Path,
        allow_lossy: bool | None = None,
        preserve_metadata: bool | None = None,
    ) -> CompressionResult:
        """Ejecuta compresión controlada en ``output_path`` sin tocar el archivo original."""
        detected = analysis.detected_file
        original_path = detected.path
        original_size = detected.file_size
        effective_lossy = (
            self._settings.allow_lossy_by_default if allow_lossy is None else allow_lossy
        )
        effective_preserve_meta = (
            self._settings.preserve_metadata_by_default
            if preserve_metadata is None
            else preserve_metadata
        )

        # Validación de seguridad previa y chequeo de bloqueos
        if analysis.risk_level == RiskLevel.BLOCKED or not analysis.lossless_supported:
            reason = "; ".join(analysis.blockers) or "Formato bloqueado o no soportado."
            logger.warning(
                "compression_blocked",
                module_folder="app/compression",
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
                reason=reason,
            )
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm="none",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=0.0,
                error=reason,
            )

        if output_path.resolve() == original_path.resolve():
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm="none",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=0.0,
                error=(
                    "Operación prohibida: output_path no puede coincidir con el archivo original."
                ),
            )

        adapter = self.get_adapter(detected.detected_format)
        if adapter is None:
            logger.warning(
                "compression_no_adapter",
                module_folder="app/compression",
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
            )
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm="none",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=0.0,
                error=(
                    f"No hay adaptador de compresión registrado para '{detected.detected_format}'."
                ),
            )

        request = CompressionRequest(
            input_path=original_path,
            output_path=output_path,
            analysis=analysis,
            allow_lossy=effective_lossy,
            preserve_metadata=effective_preserve_meta,
            timeout_seconds=self._settings.job_timeout_seconds,
        )

        result = adapter.compress(request)

        if not result.success:
            logger.error(
                "compression_adapter_failed",
                module_folder="app/compression",
                adapter=adapter.name,
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
                error=result.error,
            )

        # Garantía estricta: nunca ejecutar operación lossy si no fue autorizada explícitamente
        if result.compression_mode == CompressionMode.LOSSY and not effective_lossy:
            if output_path.exists():
                output_path.unlink(missing_ok=True)
            logger.error(
                "compression_lossy_policy_violation",
                module_folder="app/compression",
                adapter=adapter.name,
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
            )
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=result.algorithm,
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=result.duration_ms,
                error="Violación de política: un adaptador devolvió modo LOSSY sin autorización.",
            )

        # Verificar que el original no haya sido alterado en absoluto
        sha_after = self._storage.compute_sha256(original_path)
        if sha_after != analysis.sha256_original:
            raise OriginalIntegrityError(
                "Violación crítica: el archivo original fue modificado durante la compresión."
            )

        # Regla anti-inflado: si el archivo resultante no es menor que el original, descartarlo
        if result.success and result.output_path is not None and result.final_size >= original_size:
            if result.output_path.exists():
                result.output_path.unlink(missing_ok=True)
            warnings = (
                *result.warnings,
                "Archivo ya óptimo: la compresión no redujo el tamaño original (ahorro 0%).",
            )
            logger.warning(
                "compression_no_size_reduction",
                module_folder="app/compression",
                adapter=adapter.name,
                algorithm=result.algorithm,
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
                original_size=original_size,
                attempted_final_size=result.final_size,
                warnings=list(warnings),
            )
            return CompressionResult(
                success=True,
                output_path=None,
                algorithm=result.algorithm,
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=result.duration_ms,
                warnings=warnings,
            )

        if result.success and result.compression_mode == CompressionMode.PASSTHROUGH:
            logger.warning(
                "compression_passthrough",
                module_folder="app/compression",
                adapter=adapter.name,
                algorithm=result.algorithm,
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
                original_size=original_size,
                warnings=list(result.warnings),
            )
        elif result.success:
            logger.info(
                "compression_succeeded",
                module_folder="app/compression",
                adapter=adapter.name,
                algorithm=result.algorithm,
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=detected.detected_format,
                original_size=original_size,
                final_size=result.final_size,
                saved_bytes=result.saved_bytes,
                reduction_pct=result.reduction_pct,
                duration_ms=result.duration_ms,
            )

        return result

    def make_simulator_callback(
        self,
        original_path: Path,
        staged_output: Path,
        analysis: FileAnalysis,
    ) -> Path | None:
        """Adaptador compatible con ``CompressionEstimator.estimate_simulation``."""
        result = self.compress(analysis=analysis, output_path=staged_output, allow_lossy=False)
        if not result.success:
            return None
        if result.output_path is None:
            # No redujo tamaño -> devolver original_path indica 0% ahorro sin error
            return original_path
        return result.output_path

    def _register_default_adapters(self) -> None:
        from app.compression.archives.adapter import ArchiveCompressorAdapter
        from app.compression.audio.adapter import AudioCompressorAdapter
        from app.compression.cad.adapter import CadAnd3DCompressorAdapter
        from app.compression.images.adapter import ImageCompressorAdapter
        from app.compression.office.adapter import OfficeCompressorAdapter
        from app.compression.pdf.adapter import PdfCompressorAdapter
        from app.compression.structured import StructuredTextCompressorAdapter
        from app.compression.video.adapter import VideoCompressorAdapter

        for adapter in (
            ArchiveCompressorAdapter(self._settings, self._guard),
            StructuredTextCompressorAdapter(),
            ImageCompressorAdapter(),
            OfficeCompressorAdapter(self._settings, self._guard),
            PdfCompressorAdapter(),
            CadAnd3DCompressorAdapter(),
            AudioCompressorAdapter(self._settings, self._guard),
            VideoCompressorAdapter(self._settings, self._guard),
        ):
            self.register(adapter)
