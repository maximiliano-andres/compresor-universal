"""Motor principal de detección real de formatos (File Detection Engine)."""

from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.core.enums import FileCategory
from app.core.logging import get_logger
from app.core.models import DetectedFile
from app.detection.inspectors import (
    InspectionOutcome,
    inspect_ole2_container,
    inspect_pdf_structure,
    inspect_pkcs12,
    inspect_riff_or_bmff,
    inspect_text_format,
    inspect_zip_container,
)
from app.detection.signatures import (
    DIRECT_MAGIC_SIGNATURES,
    EXECUTABLE_SIGNATURES,
    FORMAT_CATALOG,
    OLE2_MAGIC,
    ZIP_MAGIC_PREFIXES,
    FormatSpec,
)
from app.security.guard import SecurityGuard

_HEAD_READ_BYTES = 65_536
_TAIL_READ_BYTES = 65_536
_OLE2_READ_BYTES = 262_144
_SMALL_FILE_THRESHOLD = 524_288

logger = get_logger(__name__)


class FileDetectionEngine:
    """Identifica el formato real de archivos mediante Magic Bytes y análisis estructural.

    La extensión declarada nunca se utiliza como prueba suficiente del formato real.
    """

    def __init__(self, settings: Settings, guard: SecurityGuard | None = None) -> None:
        self._settings = settings
        self._guard = guard or SecurityGuard(settings)

    def detect(self, path: Path, *, allowed_root: Path | None = None) -> DetectedFile:
        """Detecta el formato real, MIME, cifrado, firma digital y corrupción básica."""
        resolved = self._guard.validate_input_file(path, allowed_root=allowed_root)
        file_size = resolved.stat().st_size
        declared_ext = resolved.suffix.lower()

        if file_size == 0:
            logger.warning(
                "detection_empty_file",
                module_folder="app/detection",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
            )
            return DetectedFile(
                path=resolved,
                file_size=0,
                declared_extension=declared_ext,
                detected_format="unknown",
                category=FileCategory.UNKNOWN,
                mime_type="application/octet-stream",
                magic_signature_hex="",
                extension_mismatch=bool(declared_ext),
                is_corrupted=True,
                warnings=("Archivo vacío (0 bytes).",),
            )

        head, tail = self._read_head_and_tail(resolved, file_size)
        magic_hex = head[:16].hex()
        extra_warnings: list[str] = []

        # Detección de binarios ejecutables (alerta crítica si usan extensión documental)
        exec_match = self._match_executable(head)
        if exec_match is not None:
            extra_warnings.append(
                f"Alerta de seguridad: cabecera de ejecutable detectada ({exec_match})."
            )
            logger.warning(
                "detection_executable_blocked",
                module_folder="app/detection",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
                declared_ext=declared_ext,
                signature=exec_match,
            )
            return DetectedFile(
                path=resolved,
                file_size=file_size,
                declared_extension=declared_ext,
                detected_format="unknown",
                category=FileCategory.UNKNOWN,
                mime_type="application/octet-stream",
                magic_signature_hex=magic_hex,
                extension_mismatch=bool(declared_ext),
                is_corrupted=False,
                warnings=tuple(extra_warnings),
            )

        outcome = self._identify_structure(resolved, file_size, head, tail, declared_ext)
        spec = FORMAT_CATALOG.get(outcome.format_id, FORMAT_CATALOG["unknown"])

        extension_mismatch = self._check_extension_mismatch(declared_ext, spec)
        warnings = list(outcome.warnings)
        if extension_mismatch:
            warnings.append(
                f"Extensión declarada '{declared_ext}' no coincide con el formato real "
                f"detectado '{spec.format_id}'."
            )

        if outcome.is_corrupted or extension_mismatch or outcome.is_encrypted or outcome.is_signed:
            logger.warning(
                "detection_flagged_document",
                module_folder="app/detection",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
                detected_format=spec.format_id,
                declared_ext=declared_ext,
                extension_mismatch=extension_mismatch,
                is_encrypted=outcome.is_encrypted,
                is_signed=outcome.is_signed,
                is_corrupted=outcome.is_corrupted,
                warnings=warnings,
            )
        else:
            logger.info(
                "detection_completed",
                module_folder="app/detection",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
                detected_format=spec.format_id,
                file_size=file_size,
            )

        return DetectedFile(
            path=resolved,
            file_size=file_size,
            declared_extension=declared_ext,
            detected_format=spec.format_id,
            category=spec.category,
            mime_type=spec.mime_type,
            magic_signature_hex=magic_hex,
            extension_mismatch=extension_mismatch,
            is_encrypted=outcome.is_encrypted,
            is_signed=outcome.is_signed,
            is_corrupted=outcome.is_corrupted,
            is_container=outcome.is_container,
            container_entries_count=outcome.container_entries_count,
            warnings=tuple(warnings),
        )

    def _identify_structure(
        self,
        path: Path,
        file_size: int,
        head: bytes,
        tail: bytes,
        declared_ext: str,
    ) -> InspectionOutcome:
        # 1. Contenedores ZIP (ZIP, DOCX, XLSX, XLSM, PPTX, ODT, ODS, ODP)
        if any(head.startswith(prefix) for prefix in ZIP_MAGIC_PREFIXES):
            return inspect_zip_container(path, self._guard)

        # 2. Contenedores OLE2 / CFBF (DOC, XLS, PPT, MSG, RVT, Office cifrado)
        if head.startswith(OLE2_MAGIC):
            ole_sample = self._read_prefix(path, min(file_size, _OLE2_READ_BYTES))
            return inspect_ole2_container(ole_sample, declared_ext)

        # 3. RIFF (WAV, AVI, WEBP) y cajas ISO BMFF (MP4, MOV, HEIC, AAC)
        riff_bmff = inspect_riff_or_bmff(head)
        if riff_bmff is not None:
            return riff_bmff

        # 4. Firmas binarias directas (Magic Bytes)
        for sig in DIRECT_MAGIC_SIGNATURES:
            end = sig.offset + len(sig.magic)
            if len(head) >= end and head[sig.offset : end] == sig.magic:
                if sig.format_id == "pdf":
                    return inspect_pdf_structure(head, tail, file_size)
                if sig.format_id == "png":
                    is_corrupted = file_size < 24 or (b"IEND" not in tail)
                    warnings = ("Imagen PNG truncada o sin bloque IEND.",) if is_corrupted else ()
                    return InspectionOutcome(
                        format_id="png",
                        is_corrupted=is_corrupted,
                        warnings=warnings,
                    )
                if sig.format_id == "jpeg":
                    is_corrupted = file_size < 16 or (b"\xff\xd9" not in tail[-64:])
                    warnings = (
                        ("Imagen JPEG posiblemente truncada: falta marcador EOI (FFD9).",)
                        if is_corrupted
                        else ()
                    )
                    return InspectionOutcome(
                        format_id="jpeg",
                        is_corrupted=is_corrupted,
                        warnings=warnings,
                    )
                is_container = sig.format_id in {"7z", "rar", "tar", "gz", "bz2", "xz", "zst"}
                return InspectionOutcome(format_id=sig.format_id, is_container=is_container)

        # 5. Contenedores criptográficos PKCS#12 (PFX / P12)
        pkcs12 = inspect_pkcs12(head)
        if pkcs12 is not None:
            return pkcs12

        # 6. Formatos textuales y estructurados (JSON, XML, SVG, CSV, RTF, DXF, IFC, STEP, EML, TXT)
        full_if_small = (
            head
            if file_size <= _HEAD_READ_BYTES
            else (
                self._read_prefix(path, file_size) if file_size <= _SMALL_FILE_THRESHOLD else None
            )
        )
        text_outcome = inspect_text_format(head, full_if_small)
        if text_outcome is not None:
            return text_outcome

        return InspectionOutcome(
            format_id="unknown",
            warnings=("No se reconoció una firma binaria o estructura textual conocida.",),
        )

    @staticmethod
    def _read_head_and_tail(path: Path, file_size: int) -> tuple[bytes, bytes]:
        with path.open("rb") as handle:
            head = handle.read(min(file_size, _HEAD_READ_BYTES))
            if file_size <= _TAIL_READ_BYTES:
                tail = head
            else:
                handle.seek(max(0, file_size - _TAIL_READ_BYTES))
                tail = handle.read(_TAIL_READ_BYTES)
        return head, tail

    @staticmethod
    def _read_prefix(path: Path, size: int) -> bytes:
        with path.open("rb") as handle:
            return handle.read(size)

    @staticmethod
    def _match_executable(head: bytes) -> str | None:
        for label, magic in EXECUTABLE_SIGNATURES:
            if head.startswith(magic):
                return label
        return None

    @staticmethod
    def _check_extension_mismatch(declared_ext: str, spec: FormatSpec) -> bool:
        if not declared_ext or not spec.extensions:
            return False
        return declared_ext not in spec.extensions
