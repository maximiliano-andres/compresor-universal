"""Adaptador opcional de compresión de Audio mediante ffmpeg aislado (sin shell)."""

from __future__ import annotations

import shutil
import time

from app.compression.base import BaseCompressorAdapter
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult
from app.security.guard import SecurityGuard


class AudioCompressorAdapter(BaseCompressorAdapter):
    """Gestiona optimización de audio FLAC/WAV/MP3/AAC usando ffmpeg cuando está disponible."""

    def __init__(self, settings: Settings, guard: SecurityGuard | None = None) -> None:
        self._settings = settings
        self._guard = guard or SecurityGuard(settings)

    @property
    def name(self) -> str:
        return "audio_ffmpeg_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"flac", "wav", "mp3", "aac"})

    @staticmethod
    def is_ffmpeg_available() -> bool:
        return shutil.which("ffmpeg") is not None

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()

        # WAV no admite compresión interna lossless sin cambiar de formato
        if fmt == "wav":
            return CompressionResult(
                success=True,
                output_path=None,
                algorithm="wav_lossless_passthrough",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=(
                    "WAV PCM sin compresión no puede reducirse in-place sin cambiar de formato.",
                ),
            )

        if fmt in {"mp3", "aac"} and not request.allow_lossy:
            return CompressionResult(
                success=True,
                output_path=None,
                algorithm=f"{fmt}_lossless_passthrough",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=(
                    f"{fmt.upper()} ya es un formato con pérdida; omitido en modo Lossless.",
                ),
            )

        ffmpeg_bin = shutil.which("ffmpeg")
        if ffmpeg_bin is None:
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_ffmpeg",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error="Herramienta externa 'ffmpeg' no instalada en el sistema.",
            )

        if fmt == "flac":
            args = [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(request.input_path),
                "-c:a",
                "flac",
                "-compression_level",
                "8",
                str(request.output_path),
            ]
            mode = CompressionMode.LOSSLESS
            algo = "ffmpeg_flac_level8_lossless"
        else:
            codec = "libmp3lame" if fmt == "mp3" else "aac"
            args = [
                ffmpeg_bin,
                "-y",
                "-v",
                "error",
                "-i",
                str(request.input_path),
                "-c:a",
                codec,
                "-b:a",
                "192k",
                str(request.output_path),
            ]
            mode = CompressionMode.LOSSY
            algo = f"ffmpeg_{fmt}_lossy_192k"

        proc = self._guard.run_isolated_subprocess(args, timeout_seconds=request.timeout_seconds)
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        if proc.returncode != 0 or not request.output_path.is_file():
            request.output_path.unlink(missing_ok=True)
            err = proc.stderr.decode("utf-8", errors="ignore").strip() or "Error en ffmpeg."
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=algo,
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=duration_ms,
                error=err,
            )

        return CompressionResult(
            success=True,
            output_path=request.output_path,
            algorithm=algo,
            compression_mode=mode,
            original_size=original_size,
            final_size=request.output_path.stat().st_size,
            duration_ms=duration_ms,
        )
