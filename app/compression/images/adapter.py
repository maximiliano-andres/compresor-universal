"""Adaptador de compresión de imágenes con garantía Lossless por defecto."""

from __future__ import annotations

import time
from pathlib import Path

import oxipng
from PIL import Image, ImageSequence

from app.compression.base import BaseCompressorAdapter
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult


class ImageCompressorAdapter(BaseCompressorAdapter):
    """Optimiza imágenes PNG (Rust oxipng), TIFF, GIF y WebP sin pérdida de píxeles.

    En JPEG, la recodificación DCT con Pillow es lossy, por lo que permanece bloqueada
    salvo autorización explícita (`allow_lossy=True`).
    """

    @property
    def name(self) -> str:
        return "image_lossless_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"png", "tiff", "gif", "webp", "jpeg"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()

        try:
            if fmt == "png":
                self._optimize_png_lossless(
                    request.input_path,
                    request.output_path,
                    preserve_metadata=request.preserve_metadata,
                )
                algo = "oxipng_lossless_level4"
                mode = CompressionMode.LOSSLESS
            elif fmt == "tiff":
                self._optimize_tiff_lossless(request.input_path, request.output_path)
                algo = "tiff_lossless_deflate"
                mode = CompressionMode.LOSSLESS
            elif fmt == "gif":
                self._optimize_gif_lossless(request.input_path, request.output_path)
                algo = "gif_lossless_optimize"
                mode = CompressionMode.LOSSLESS
            elif fmt == "webp":
                self._optimize_webp_lossless(request.input_path, request.output_path)
                algo = "webp_lossless_method6"
                mode = CompressionMode.LOSSLESS
            elif fmt == "jpeg":
                if not request.allow_lossy:
                    return CompressionResult(
                        success=True,
                        output_path=None,
                        algorithm="jpeg_lossless_passthrough",
                        compression_mode=CompressionMode.PASSTHROUGH,
                        original_size=original_size,
                        final_size=original_size,
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                        warnings=(
                            "JPEG omitido en modo Lossless estricto para evitar recodificación "
                            "DCT con pérdida (requiere autorización explícita para modo Lossy).",
                        ),
                    )
                self._optimize_jpeg_lossy(
                    request.input_path,
                    request.output_path,
                    preserve_metadata=request.preserve_metadata,
                )
                algo = "jpeg_lossy_q85_progressive"
                mode = CompressionMode.LOSSY
            else:
                return CompressionResult(
                    success=False,
                    output_path=None,
                    algorithm="none",
                    compression_mode=CompressionMode.PASSTHROUGH,
                    original_size=original_size,
                    final_size=original_size,
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                    error=f"Formato de imagen no soportado: {fmt}",
                )

            final_size = request.output_path.stat().st_size
            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm=algo,
                compression_mode=mode,
                original_size=original_size,
                final_size=final_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
            )
        except Exception as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_optimize",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error optimizando imagen {fmt}: {exc}",
            )

    @staticmethod
    def _optimize_png_lossless(src: Path, dst: Path, *, preserve_metadata: bool) -> None:
        strip = oxipng.StripChunks.none() if preserve_metadata else oxipng.StripChunks.safe()
        oxipng.optimize(
            src,
            dst,
            level=4,
            strip=strip,
            optimize_alpha=False,
        )

    @staticmethod
    def _optimize_tiff_lossless(src: Path, dst: Path) -> None:
        with Image.open(src) as img:
            frames = [frame.copy() for frame in ImageSequence.Iterator(img)]
            if len(frames) == 1:
                frames[0].save(dst, format="TIFF", compression="tiff_adobe_deflate")
            else:
                frames[0].save(
                    dst,
                    format="TIFF",
                    save_all=True,
                    append_images=frames[1:],
                    compression="tiff_adobe_deflate",
                )

    @staticmethod
    def _optimize_gif_lossless(src: Path, dst: Path) -> None:
        with Image.open(src) as img:
            if getattr(img, "is_animated", False):
                frames = [frame.copy() for frame in ImageSequence.Iterator(img)]
                frames[0].save(
                    dst,
                    format="GIF",
                    save_all=True,
                    append_images=frames[1:],
                    optimize=True,
                    loop=img.info.get("loop", 0),
                    duration=img.info.get("duration", 100),
                )
            else:
                img.save(dst, format="GIF", optimize=True)

    @staticmethod
    def _optimize_webp_lossless(src: Path, dst: Path) -> None:
        with Image.open(src) as img:
            img.save(dst, format="WEBP", lossless=True, quality=100, method=6)

    @staticmethod
    def _optimize_jpeg_lossy(src: Path, dst: Path, *, preserve_metadata: bool) -> None:
        with Image.open(src) as img:
            save_kwargs: dict[str, object] = {
                "format": "JPEG",
                "quality": 85,
                "optimize": True,
                "progressive": True,
            }
            if preserve_metadata and "exif" in img.info:
                save_kwargs["exif"] = img.info["exif"]
            if preserve_metadata and "icc_profile" in img.info:
                save_kwargs["icc_profile"] = img.info["icc_profile"]
            img.save(dst, **save_kwargs)  # type: ignore[arg-type]
