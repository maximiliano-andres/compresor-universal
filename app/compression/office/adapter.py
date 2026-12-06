"""Adaptador de compresión Lossless para documentos Office (OOXML y ODF)."""

from __future__ import annotations

import time
import zipfile
import zlib
from pathlib import Path

import oxipng

from app.compression.base import BaseCompressorAdapter
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.core.exceptions import PathTraversalError, ZipBombError
from app.core.models import CompressionRequest, CompressionResult
from app.security.guard import SecurityGuard

_ODF_FORMATS = frozenset({"odt", "ods", "odp"})
_PRECOMPRESSED_MEDIA_EXTS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mp3"})


class OfficeCompressorAdapter(BaseCompressorAdapter):
    """Optimiza contenedores OOXML (DOCX/XLSX/XLSM/PPTX) y ODF (ODT/ODS/ODP) sin pérdida.

    - Preserva estrictamente ``mimetype`` sin compresión en offset 0 para ODF.
    - Preserva byte a byte ``vbaProject.bin`` en libros con macros (XLSM).
    - Optimiza imágenes PNG incrustadas con ``oxipng`` en modo lossless.
    - Recomprime partes XML y estructurales con DEFLATE nivel 9.
    """

    def __init__(self, settings: Settings, guard: SecurityGuard | None = None) -> None:
        self._settings = settings
        self._guard = guard or SecurityGuard(settings)

    @property
    def name(self) -> str:
        return "office_lossless_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()
        is_odf = fmt in _ODF_FORMATS
        optimized_images = 0

        try:
            with zipfile.ZipFile(request.input_path, "r") as zin:
                infos = zin.infolist()
                self._guard.check_archive_limits(
                    entries_count=len(infos),
                    compressed_bytes=sum(i.compress_size for i in infos),
                    uncompressed_bytes=sum(i.file_size for i in infos),
                )
                for info in infos:
                    self._guard.validate_archive_member_path(
                        info.filename, Path("/__virtual_root__")
                    )

                with zipfile.ZipFile(
                    request.output_path,
                    "w",
                    compression=zipfile.ZIP_DEFLATED,
                    compresslevel=9,
                ) as zout:
                    # Regla estricta ODF: 'mimetype' debe ser la primera entrada y STORED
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
                        if info.is_dir():
                            zout.writestr(info, b"")
                            continue

                        data = zin.read(info)
                        lower_name = info.filename.lower()
                        ext = Path(lower_name).suffix

                        # Preservar macros VBA intactas
                        if lower_name.endswith("vbaproject.bin"):
                            zout.writestr(
                                info.filename,
                                data,
                                compress_type=zipfile.ZIP_DEFLATED,
                                compresslevel=9,
                            )
                            continue

                        # Optimización lossless de imágenes PNG incrustadas
                        if ext == ".png" and len(data) > 64:
                            opt_png = self._try_optimize_png_bytes(
                                data, preserve_metadata=request.preserve_metadata
                            )
                            if opt_png is not None and len(opt_png) < len(data):
                                data = opt_png
                                optimized_images += 1

                        # Elegir entre STORED y DEFLATED nivel 9 según cuál ocupa menos bytes
                        if ext in _PRECOMPRESSED_MEDIA_EXTS:
                            deflated_probe = zlib.compress(data, level=9)[2:-4]
                            if len(deflated_probe) < len(data):
                                zout.writestr(
                                    info.filename,
                                    data,
                                    compress_type=zipfile.ZIP_DEFLATED,
                                    compresslevel=9,
                                )
                            else:
                                zout.writestr(
                                    info.filename,
                                    data,
                                    compress_type=zipfile.ZIP_STORED,
                                )
                        else:
                            zout.writestr(
                                info.filename,
                                data,
                                compress_type=zipfile.ZIP_DEFLATED,
                                compresslevel=9,
                            )

            final_size = request.output_path.stat().st_size
            warnings: tuple[str, ...] = ()
            if optimized_images > 0:
                warnings = (
                    f"Se optimizaron {optimized_images} imágenes PNG incrustadas sin pérdida.",
                )

            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm=f"{fmt}_lossless_deflate9_oxipng",
                compression_mode=CompressionMode.LOSSLESS,
                original_size=original_size,
                final_size=final_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=warnings,
            )
        except (ZipBombError, PathTraversalError) as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Bloqueo de seguridad en documento Office: {exc}",
            )
        except Exception as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error optimizando documento {fmt}: {exc}",
            )

    @staticmethod
    def _try_optimize_png_bytes(data: bytes, *, preserve_metadata: bool) -> bytes | None:
        try:
            strip = oxipng.StripChunks.none() if preserve_metadata else oxipng.StripChunks.safe()
            return oxipng.optimize_from_memory(data, level=3, strip=strip, optimize_alpha=False)
        except Exception:
            return None
