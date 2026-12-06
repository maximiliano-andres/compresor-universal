"""Adaptador Lossless para datos estructurados (JSON, XML y SVG)."""

from __future__ import annotations

import json
import re
import time

from defusedxml import ElementTree as DefusedET

from app.compression.base import BaseCompressorAdapter
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult

_INTER_TAG_WS_RE = re.compile(r">\s+<")


class StructuredTextCompressorAdapter(BaseCompressorAdapter):
    """Minificación estructural segura de JSON, XML y SVG sin pérdida semántica."""

    @property
    def name(self) -> str:
        return "structured_text_lossless_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"json", "xml", "svg"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()

        try:
            if fmt == "json":
                raw = request.input_path.read_text(encoding="utf-8-sig")
                parsed = json.loads(raw)
                compact = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
                request.output_path.write_text(compact, encoding="utf-8")
                algo = "json_safe_minify"
            elif fmt in {"xml", "svg"}:
                raw_bytes = request.input_path.read_bytes()
                # Parseo seguro con defusedxml contra XXE y Billion Laughs
                DefusedET.fromstring(raw_bytes)
                text = raw_bytes.decode("utf-8-sig")
                if 'xml:space="preserve"' in text or "<Signature" in text or ":Signature" in text:
                    return CompressionResult(
                        success=True,
                        output_path=None,
                        algorithm=f"{fmt}_passthrough",
                        compression_mode=CompressionMode.PASSTHROUGH,
                        original_size=original_size,
                        final_size=original_size,
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                        warnings=(
                            "XML/SVG con xml:space='preserve' o firma XMLDSig: "
                            "se omite modificación para preservar integridad.",
                        ),
                    )
                compact_xml = _INTER_TAG_WS_RE.sub("><", text.strip())
                # Verificar que el resultado sigue parseando correctamente con defusedxml
                DefusedET.fromstring(compact_xml.encode("utf-8"))
                request.output_path.write_text(compact_xml, encoding="utf-8")
                algo = f"{fmt}_safe_compact"
            else:
                return CompressionResult(
                    success=False,
                    output_path=None,
                    algorithm="none",
                    compression_mode=CompressionMode.PASSTHROUGH,
                    original_size=original_size,
                    final_size=original_size,
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                    error=f"Formato no soportado por StructuredTextCompressorAdapter: {fmt}",
                )

            final_size = request.output_path.stat().st_size
            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm=algo,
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
                algorithm=f"{fmt}_safe",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error optimizando {fmt}: {exc}",
            )
