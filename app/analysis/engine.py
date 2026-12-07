"""Motor de análisis estructural previo a estimación y compresión (File Analysis Engine)."""

from __future__ import annotations

import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from app.analysis.entropy import compute_sampled_entropy
from app.core.config import Settings
from app.core.enums import RiskLevel, SupportStatus
from app.core.logging import get_logger
from app.core.models import DetectedFile, FileAnalysis
from app.detection.signatures import FORMAT_CATALOG
from app.storage.manager import StorageManager

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".webp"})
_PDF_STREAM_RE = re.compile(rb"\bstream\r?\n")
_PDF_FLATE_RE = re.compile(rb"/FlateDecode\b")
_PDF_IMAGE_RE = re.compile(rb"/Subtype\s*/Image\b")
_PDF_METADATA_RE = re.compile(rb"/Metadata\b")

logger = get_logger(__name__)

_TECHNIQUE_BY_FORMAT: dict[str, str] = {
    "pdf": "pdf_lossless_optimization",
    "docx": "ooxml_lossless_recompress",
    "xlsx": "ooxml_lossless_recompress",
    "xlsm": "ooxml_lossless_recompress_preserve_vba",
    "pptx": "ooxml_lossless_recompress",
    "odt": "odf_lossless_recompress",
    "ods": "odf_lossless_recompress",
    "odp": "odf_lossless_recompress",
    "zip": "zip_lossless_recompress",
    "tar": "tar_lossless_recompress",
    "gz": "gzip_lossless_recompress",
    "bz2": "bzip2_lossless_recompress",
    "xz": "xz_lossless_recompress",
    "zst": "zstd_lossless_recompress",
    "png": "png_lossless_oxipng",
    "jpeg": "jpeg_lossless_huffman",
    "tiff": "tiff_lossless_deflate",
    "gif": "gif_lossless_optimize",
    "webp": "webp_lossless_recompress",
    "svg": "svg_xml_safe_optimize",
    "json": "json_safe_minify",
    "xml": "xml_safe_optimize",
    "gltf": "gltf_json_lossless_minify",
    "glb": "glb_json_chunk_minify_preserve_bin",
    "dxf": "dxf_ascii_whitespace_safe_normalize",
    "ifc": "ifc_ascii_whitespace_safe_normalize",
    "step": "step_ascii_whitespace_safe_normalize",
    "iges": "iges_ascii_whitespace_safe_normalize",
    "obj": "obj_ascii_whitespace_safe_normalize",
    "stl": "stl_ascii_whitespace_safe_normalize",
    "flac": "ffmpeg_flac_level8_lossless",
    "wav": "wav_lossless_passthrough",
    "txt": "container_zstd_archive",
    "csv": "container_zstd_archive",
    "rtf": "container_zstd_archive",
    "bmp": "container_zstd_archive",
    "eml": "container_zstd_archive",
}


class FileAnalysisEngine:
    """Analiza estructura interna, recursos incrustados, entropía y riesgos de un documento."""

    def __init__(self, settings: Settings, storage: StorageManager | None = None) -> None:
        self._settings = settings
        self._storage = storage or StorageManager(settings)

    def analyze(self, path: Path, detected: DetectedFile) -> FileAnalysis:
        """Produce un ``FileAnalysis`` inmutable y auditable sin modificar el archivo."""
        sha256 = self._storage.compute_sha256(detected.path)
        spec = FORMAT_CATALOG.get(detected.detected_format, FORMAT_CATALOG["unknown"])
        entropy = compute_sampled_entropy(detected.path, detected.file_size)

        blockers: list[str] = []
        warnings: list[str] = list(detected.warnings)
        structure_summary: dict[str, Any] = {"format": detected.detected_format}
        embedded_resources = 0
        embedded_images_bytes = 0
        metadata_bytes = 0
        duplicate_elements = 0

        # Evaluación de bloqueos críticos de integridad / seguridad
        if detected.is_corrupted:
            blockers.append("Archivo dañado, vacío o truncado: procesamiento bloqueado.")
        if detected.is_encrypted:
            blockers.append("Archivo cifrado: no puede optimizarse sin clave ni autorización.")
        if detected.is_signed:
            blockers.append(
                "Documento firmado digitalmente: modificar su estructura invalidaría la firma."
            )
        if spec.support_status == SupportStatus.CRYPTO_PROTECTED:
            blockers.append("Contenedor criptográfico protegido (PFX/P12): modificación prohibida.")
        elif spec.support_status == SupportStatus.PROPRIETARY_READONLY:
            blockers.append(
                f"Formato propietario ({detected.detected_format}): no modificable in-place."
            )
        elif spec.support_status == SupportStatus.UNSUPPORTED:
            blockers.append("Formato desconocido o no soportado.")

        if any("zip bomb" in w.lower() for w in detected.warnings):
            blockers.append("Bloqueado por alerta de ZIP Bomb.")
        if any("path traversal" in w.lower() for w in detected.warnings):
            blockers.append("Bloqueado por detección de Path Traversal en el contenedor.")

        # Inspección estructural específica por formato (solo si no está corrupto ni bloqueado)
        if not detected.is_corrupted and not any("zip bomb" in b.lower() for b in blockers):
            if detected.detected_format in {
                "zip",
                "docx",
                "xlsx",
                "xlsm",
                "pptx",
                "odt",
                "ods",
                "odp",
            }:
                zip_info = self._analyze_zip_structure(detected.path)
                structure_summary.update(zip_info["summary"])
                embedded_resources = zip_info["embedded_resources"]
                embedded_images_bytes = zip_info["embedded_images_bytes"]
                metadata_bytes = zip_info["metadata_bytes"]
                duplicate_elements = zip_info["duplicate_elements"]
            elif detected.detected_format == "pdf":
                pdf_info = self._analyze_pdf_structure(detected.path, detected.file_size)
                structure_summary.update(pdf_info["summary"])
                embedded_resources = pdf_info["embedded_resources"]
                metadata_bytes = pdf_info["metadata_bytes"]
            elif detected.detected_format in {"json", "xml", "svg", "csv", "txt"}:
                text_info = self._analyze_text_structure(
                    detected.path, detected.detected_format, detected.file_size
                )
                structure_summary.update(text_info)

        already_compressed = self._is_already_compressed(
            detected.detected_format, entropy, structure_summary
        )

        risk_level = self._compute_risk_level(detected, spec.support_status, blockers)
        lossless_possible = spec.lossless_supported and not blockers
        recommended_technique = (
            _TECHNIQUE_BY_FORMAT.get(detected.detected_format) if lossless_possible else None
        )

        if blockers:
            logger.warning(
                "analysis_blocked",
                module_folder="app/analysis",
                file_path=str(detected.path),
                parent_dir=str(detected.path.parent),
                detected_format=detected.detected_format,
                support_status=str(spec.support_status),
                blockers=blockers,
            )
        else:
            logger.info(
                "analysis_completed",
                module_folder="app/analysis",
                file_path=str(detected.path),
                parent_dir=str(detected.path.parent),
                detected_format=detected.detected_format,
                entropy_score=entropy,
                already_compressed=already_compressed,
                recommended_technique=recommended_technique,
            )

        return FileAnalysis(
            detected_file=detected,
            sha256_original=sha256,
            structure_summary=structure_summary,
            embedded_resources_count=embedded_resources,
            embedded_images_bytes=embedded_images_bytes,
            metadata_bytes=metadata_bytes,
            duplicate_elements_estimate=duplicate_elements,
            entropy_score=entropy,
            already_compressed=already_compressed,
            lossless_supported=lossless_possible,
            support_status=spec.support_status,
            risk_level=risk_level,
            recommended_technique=recommended_technique,
            blockers=tuple(blockers),
            warnings=tuple(warnings),
        )

    @staticmethod
    def _analyze_zip_structure(path: Path) -> dict[str, Any]:
        stored_bytes = 0
        deflated_compressed_bytes = 0
        deflated_uncompressed_bytes = 0
        embedded_resources = 0
        embedded_images_bytes = 0
        metadata_bytes = 0
        crc_counter: Counter[tuple[int, int]] = Counter()
        xml_bytes = 0

        try:
            with zipfile.ZipFile(path, "r") as zf:
                infos = zf.infolist()
                for info in infos:
                    if info.is_dir():
                        continue
                    embedded_resources += 1
                    lower_name = info.filename.lower()
                    ext = Path(lower_name).suffix

                    if info.compress_type == zipfile.ZIP_STORED:
                        stored_bytes += info.file_size
                    else:
                        deflated_compressed_bytes += info.compress_size
                        deflated_uncompressed_bytes += info.file_size

                    if ext in _IMAGE_EXTENSIONS:
                        embedded_images_bytes += info.compress_size
                    if lower_name.startswith("docprops/") or lower_name == "meta.xml":
                        metadata_bytes += info.compress_size
                    if ext == ".xml" or ext == ".rels":
                        xml_bytes += info.file_size

                    if info.file_size > 0:
                        crc_counter[(info.file_size, info.CRC)] += 1
        except (zipfile.BadZipFile, OSError):
            return {
                "summary": {"zip_read_error": True},
                "embedded_resources": 0,
                "embedded_images_bytes": 0,
                "metadata_bytes": 0,
                "duplicate_elements": 0,
            }

        duplicate_elements = sum(count - 1 for count in crc_counter.values() if count > 1)
        return {
            "summary": {
                "entries_count": embedded_resources,
                "stored_bytes": stored_bytes,
                "deflated_compressed_bytes": deflated_compressed_bytes,
                "deflated_uncompressed_bytes": deflated_uncompressed_bytes,
                "xml_uncompressed_bytes": xml_bytes,
            },
            "embedded_resources": embedded_resources,
            "embedded_images_bytes": embedded_images_bytes,
            "metadata_bytes": metadata_bytes,
            "duplicate_elements": duplicate_elements,
        }

    @staticmethod
    def _analyze_pdf_structure(path: Path, file_size: int) -> dict[str, Any]:
        # Lectura acotada hasta 2 MB para análisis estructural rápido sin agotar RAM
        read_limit = min(file_size, 2 * 1024 * 1024)
        with path.open("rb") as handle:
            sample = handle.read(read_limit)

        streams_count = len(_PDF_STREAM_RE.findall(sample))
        flate_streams = len(_PDF_FLATE_RE.findall(sample))
        image_xobjects = len(_PDF_IMAGE_RE.findall(sample))
        metadata_refs = len(_PDF_METADATA_RE.findall(sample))
        uncompressed_streams_est = max(0, streams_count - flate_streams)

        return {
            "summary": {
                "sampled_bytes": read_limit,
                "streams_detected": streams_count,
                "flate_streams_detected": flate_streams,
                "uncompressed_streams_est": uncompressed_streams_est,
                "image_xobjects_detected": image_xobjects,
            },
            "embedded_resources": image_xobjects,
            "metadata_bytes": metadata_refs * 512,
        }

    @staticmethod
    def _analyze_text_structure(path: Path, fmt: str, file_size: int) -> dict[str, Any]:
        read_limit = min(file_size, 512 * 1024)
        with path.open("rb") as handle:
            raw = handle.read(read_limit)

        summary: dict[str, Any] = {"sampled_bytes": len(raw)}
        if fmt == "json" and file_size <= 512 * 1024:
            try:
                parsed = json.loads(raw.decode("utf-8-sig"))
                minified_len = len(
                    json.dumps(parsed, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
                )
                summary["exact_minified_bytes"] = minified_len
                summary["whitespace_overhead_bytes"] = max(0, file_size - minified_len)
            except (json.JSONDecodeError, UnicodeDecodeError):
                summary["json_parse_error"] = True
        elif fmt in {"xml", "svg"} and file_size <= 512 * 1024:
            try:
                text = raw.decode("utf-8-sig")
                compact = re.sub(r">\s+<", "><", text.strip())
                summary["compact_tag_bytes_est"] = len(compact.encode("utf-8"))
                summary["whitespace_overhead_bytes"] = max(
                    0, file_size - summary["compact_tag_bytes_est"]
                )
            except UnicodeDecodeError:
                pass
        return summary

    @staticmethod
    def _is_already_compressed(
        fmt: str,
        entropy: float | None,
        structure_summary: dict[str, Any],
    ) -> bool:
        if fmt in {"gz", "bz2", "xz", "zst", "7z", "rar", "mp3", "aac", "mp4", "mov", "heic"}:
            return True
        if fmt in {"zip", "docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"}:
            stored = int(structure_summary.get("stored_bytes", 0))
            return stored == 0 and (entropy is not None and entropy >= 7.6)
        return entropy is not None and entropy >= 7.7

    @staticmethod
    def _compute_risk_level(
        detected: DetectedFile,
        support_status: SupportStatus,
        blockers: list[str],
    ) -> RiskLevel:
        if blockers:
            return RiskLevel.BLOCKED
        if detected.extension_mismatch or detected.detected_format == "xlsm":
            return RiskLevel.MEDIUM
        if support_status == SupportStatus.PARTIAL_OPTIONAL_PLUGIN:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW
