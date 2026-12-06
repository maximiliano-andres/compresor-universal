"""Adaptador de compresión Lossless para PDF basado en pikepdf (qpdf C++)."""

from __future__ import annotations

import time

import pikepdf

from app.compression.base import BaseCompressorAdapter
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult


class PdfCompressorAdapter(BaseCompressorAdapter):
    """Optimiza estructura, streams y objetos PDF de forma 100% Lossless."""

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
            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm="pdf_pikepdf_lossless_objstreams",
                compression_mode=CompressionMode.LOSSLESS,
                original_size=original_size,
                final_size=final_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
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
