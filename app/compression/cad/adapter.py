"""Adaptador Lossless para formatos abiertos CAD/BIM (DXF, IFC) y 3D (GLTF, GLB, STEP, OBJ, STL)."""

from __future__ import annotations

import json
import struct
import time
from pathlib import Path

from app.compression.base import BaseCompressorAdapter
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult

_GLB_MAGIC = b"glTF"
_GLB_CHUNK_JSON = 0x4E4F534A  # 'JSON'
_GLB_CHUNK_BIN = 0x004E4942   # 'BIN\0'


class CadAnd3DCompressorAdapter(BaseCompressorAdapter):
    """Optimización lossless conservadora para CAD/BIM y 3D abiertos.

    Los formatos propietarios cerrados (DWG, DGN, RVT, RFA, 3DS, FBX) nunca se registran
    aquí y permanecen bloqueados con estado explícito ``PROPRIETARY_READONLY``.
    """

    @property
    def name(self) -> str:
        return "cad_3d_open_lossless_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"gltf", "glb", "dxf", "ifc", "step", "iges", "obj", "stl"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()

        try:
            if fmt == "gltf":
                algo = "gltf_json_lossless_minify"
                self._optimize_gltf(request.input_path, request.output_path)
            elif fmt == "glb":
                algo = "glb_json_chunk_minify_preserve_bin"
                self._optimize_glb(request.input_path, request.output_path)
            elif fmt in {"ifc", "step", "iges", "obj", "stl", "dxf"}:
                algo = f"{fmt}_ascii_whitespace_safe_normalize"
                if not self._optimize_open_ascii(fmt, request.input_path, request.output_path):
                    return CompressionResult(
                        success=True,
                        output_path=None,
                        algorithm=f"{fmt}_passthrough",
                        compression_mode=CompressionMode.PASSTHROUGH,
                        original_size=original_size,
                        final_size=original_size,
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                        warnings=(
                            f"Archivo {fmt.upper()} binario o no apto para normalización ASCII.",
                        ),
                    )
            else:
                return CompressionResult(
                    success=False,
                    output_path=None,
                    algorithm="none",
                    compression_mode=CompressionMode.PASSTHROUGH,
                    original_size=original_size,
                    final_size=original_size,
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                    error=f"Formato CAD/3D no soportado: {fmt}",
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
                algorithm=f"{fmt}_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error optimizando {fmt.upper()}: {exc}",
            )

    @staticmethod
    def _optimize_gltf(src: Path, dst: Path) -> None:
        parsed = json.loads(src.read_text(encoding="utf-8-sig"))
        compact = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False)
        dst.write_text(compact, encoding="utf-8")

    @staticmethod
    def _optimize_glb(src: Path, dst: Path) -> None:
        raw = src.read_bytes()
        if len(raw) < 20 or raw[:4] != _GLB_MAGIC:
            raise ValueError("Cabecera GLB inválida.")

        version, declared_length = struct.unpack_from("<II", raw, 4)
        if version != 2 or declared_length != len(raw):
            raise ValueError("Versión GLB no soportada o longitud inconsistente.")

        # Primer chunk debe ser JSON
        json_len, json_type = struct.unpack_from("<II", raw, 12)
        if json_type != _GLB_CHUNK_JSON or 20 + json_len > len(raw):
            raise ValueError("Chunk JSON GLB inválido.")

        json_bytes = raw[20 : 20 + json_len]
        remainder = raw[20 + json_len :]

        parsed = json.loads(json_bytes.decode("utf-8"))
        compact = json.dumps(parsed, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        # Especificación glTF 2.0: chunk JSON debe alinearse a 4 bytes con espacios (0x20)
        pad = (4 - (len(compact) % 4)) % 4
        compact_padded = compact + (b" " * pad)

        new_total_len = 12 + 8 + len(compact_padded) + len(remainder)
        header = struct.pack("<4sII", _GLB_MAGIC, 2, new_total_len)
        json_chunk_hdr = struct.pack("<II", len(compact_padded), _GLB_CHUNK_JSON)
        dst.write_bytes(header + json_chunk_hdr + compact_padded + remainder)

    @staticmethod
    def _optimize_open_ascii(fmt: str, src: Path, dst: Path) -> bool:
        raw = src.read_bytes()
        if b"\x00" in raw:
            return False
        text = raw.decode("utf-8-sig")
        lines = text.splitlines()
        if fmt == "dxf":
            # En DXF, los códigos de grupo y valores van en pares; solo quitar espacios al final
            cleaned = "\n".join(line.rstrip(" \t") for line in lines) + "\n"
        else:
            # IFC, STEP, IGES, OBJ, STL ASCII: quitar espacios sobrantes al inicio/fin y vacías
            cleaned = "\n".join(line.strip() for line in lines if line.strip()) + "\n"
        dst.write_text(cleaned, encoding="utf-8", newline="\n")
        return True
