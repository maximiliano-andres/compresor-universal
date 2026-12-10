"""Adaptador de compresión Lossless para PDF basado en pikepdf (qpdf C++) y MozJPEG."""

from __future__ import annotations

import io
import time

import mozjpeg_lossless_optimization
import pikepdf
from PIL import Image

from app.compression.base import BaseCompressorAdapter
from app.core.enums import CompressionMode
from app.core.logging import get_logger
from app.core.models import CompressionRequest, CompressionResult

logger = get_logger(__name__)


class PdfCompressorAdapter(BaseCompressorAdapter):
    """Optimiza estructura, streams, objetos y XObjects JPEG embebidos en PDF sin pérdida."""

    @property
    def name(self) -> str:
        return "pdf_lossless_pikepdf_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"pdf"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        detected = request.analysis.detected_file
        original_size = detected.file_size
        start = time.perf_counter()

        if detected.is_encrypted or detected.is_signed:
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm="pdf_pikepdf_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error="PDF cifrado o firmado digitalmente: modificación bloqueada.",
            )

        optimized_jpegs = 0
        try:
            with pikepdf.open(request.input_path) as pdf:
                if pdf.is_encrypted:
                    return CompressionResult(
                        success=False,
                        output_path=None,
                        algorithm="pdf_pikepdf_lossless",
                        compression_mode=CompressionMode.PASSTHROUGH,
                        original_size=original_size,
                        final_size=original_size,
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                        error="PDF cifrado detectado por pikepdf.",
                    )

                if request.allow_lossy:
                    optimized_jpegs = self._optimize_embedded_images_lossy(pdf)
                    algo = "pdf_pikepdf_lossy_scanned_images"
                    mode = CompressionMode.LOSSY
                else:
                    optimized_jpegs = self._optimize_embedded_jpegs(pdf)
                    algo = "pdf_pikepdf_lossless_objstreams"
                    mode = CompressionMode.LOSSLESS

                pdf.remove_unreferenced_resources()
                pdf.save(
                    request.output_path,
                    compress_streams=True,
                    stream_decode_level=pikepdf.StreamDecodeLevel.generalized,
                    object_stream_mode=pikepdf.ObjectStreamMode.generate,
                    recompress_flate=True,
                    linearize=False,
                )

            final_size = request.output_path.stat().st_size
            if optimized_jpegs > 0:
                note = (
                    f"Se optimizaron {optimized_jpegs} imágenes incrustadas (modo Máximo ahorro)."
                    if request.allow_lossy
                    else f"Se optimizaron {optimized_jpegs} imágenes JPEG incrustadas sin pérdida."
                )
                warnings: tuple[str, ...] = (note,)
            else:
                warnings = ()
            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm=algo,
                compression_mode=mode,
                original_size=original_size,
                final_size=final_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                warnings=warnings,
            )
        except Exception as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm="pdf_pikepdf_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error optimizando PDF con pikepdf: {exc}",
            )

    @staticmethod
    def _optimize_embedded_jpegs(pdf: pikepdf.Pdf) -> int:
        """Optimiza flujos DCTDecode (JPEG) incrustados usando MozJPEG lossless (0 pérdida)."""
        optimized_count = 0
        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Stream):
                continue
            if obj.get("/Subtype") != pikepdf.Name.Image:
                continue
            if obj.get("/Filter") != pikepdf.Name.DCTDecode:
                continue
            try:
                raw_jpeg = obj.read_raw_bytes()
                if len(raw_jpeg) < 128 or not raw_jpeg.startswith(b"\xff\xd8\xff"):
                    continue
                opt_jpeg = mozjpeg_lossless_optimization.optimize(
                    raw_jpeg,
                    copy=mozjpeg_lossless_optimization.COPY_MARKERS.NONE,
                )
                if len(opt_jpeg) < len(raw_jpeg):
                    obj.write(opt_jpeg, filter=pikepdf.Name.DCTDecode)
                    optimized_count += 1
            except Exception as exc:
                logger.debug(
                    "pdf_embedded_jpeg_skipped",
                    module_folder="app/compression/pdf",
                    error=str(exc),
                )
                continue
        return optimized_count

    @staticmethod
    def _optimize_embedded_images_lossy(pdf: pikepdf.Pdf) -> int:
        """Optimiza imágenes pesadas dentro de PDFs escaneados cuando allow_lossy=True."""
        optimized_count = 0
        max_dim = 2000
        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Stream):
                continue
            if obj.get("/Subtype") != pikepdf.Name.Image:
                continue
            # Evitar máscaras de transparencia o imágenes con SMask/ImageMask
            if obj.get("/ImageMask") or obj.get("/SMask") or obj.get("/Mask"):
                continue
            try:
                raw_len = len(obj.read_raw_bytes())
                if raw_len < 4096:
                    continue
                pdf_img = pikepdf.PdfImage(obj)
                pil_img = pdf_img.as_pil_image()
                if pil_img.mode not in {"RGB", "L"}:
                    if pil_img.mode in {"RGBA", "LA", "P"}:
                        continue
                    pil_img = pil_img.convert("RGB")

                if max(pil_img.size) > max_dim:
                    pil_img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

                buf = io.BytesIO()
                pil_img.save(buf, format="JPEG", quality=78, optimize=True, progressive=True)
                new_bytes = buf.getvalue()

                if len(new_bytes) < raw_len:
                    obj.write(new_bytes, filter=pikepdf.Name.DCTDecode)
                    obj["/Width"] = pil_img.width
                    obj["/Height"] = pil_img.height
                    obj["/ColorSpace"] = (
                        pikepdf.Name.DeviceGray
                        if pil_img.mode == "L"
                        else pikepdf.Name.DeviceRGB
                    )
                    obj["/BitsPerComponent"] = 8
                    optimized_count += 1
            except Exception as exc:
                logger.debug(
                    "pdf_embedded_lossy_image_skipped",
                    module_folder="app/compression/pdf",
                    error=str(exc),
                )
                continue
        return optimized_count
