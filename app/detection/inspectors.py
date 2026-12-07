"""Inspectores estructurales de cabeceras y contenedores para detección real."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from defusedxml import ElementTree as DefusedET

from app.core import json_fast
from app.core.exceptions import PathTraversalError, ZipBombError
from app.security.guard import SecurityGuard

_PKCS7_DATA_OID = b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"
_PKCS12_PREFIX_OID = b"\x2a\x86\x48\x86\xf7\x0d\x01\x0c"

_MP4_BRANDS = frozenset({b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash"})
_MOV_BRANDS = frozenset({b"qt  "})
_HEIC_BRANDS = frozenset({b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"})
_AAC_BRANDS = frozenset({b"M4A ", b"M4B "})

_EMAIL_HEADER_RE = re.compile(
    r"^(From|To|Subject|Date|MIME-Version|Message-ID|Return-Path):\s+.+$",
    re.MULTILINE | re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class InspectionOutcome:
    """Resultado interno producido por un inspector de formato."""

    format_id: str
    is_encrypted: bool = False
    is_signed: bool = False
    is_corrupted: bool = False
    is_container: bool = False
    container_entries_count: int | None = None
    warnings: tuple[str, ...] = ()


def inspect_zip_container(path: Path, guard: SecurityGuard) -> InspectionOutcome:
    """Inspecciona un contenedor ZIP para distinguir OOXML, ODF o ZIP genérico."""
    warnings: list[str] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            infos = zf.infolist()
            entries_count = len(infos)
            total_compressed = sum(info.compress_size for info in infos)
            total_uncompressed = sum(info.file_size for info in infos)

            try:
                guard.check_archive_limits(
                    entries_count=entries_count,
                    compressed_bytes=total_compressed,
                    uncompressed_bytes=total_uncompressed,
                )
            except ZipBombError as exc:
                warnings.append(f"Alerta ZIP Bomb: {exc}")
                return InspectionOutcome(
                    format_id="zip",
                    is_corrupted=False,
                    is_container=True,
                    container_entries_count=entries_count,
                    warnings=tuple(warnings),
                )

            names: set[str] = set()
            is_encrypted = False
            has_traversal = False

            for info in infos:
                names.add(info.filename)
                if info.flag_bits & 0x1:
                    is_encrypted = True
                try:
                    guard.validate_archive_member_path(info.filename, Path("/__virtual_root__"))
                except PathTraversalError:
                    has_traversal = True

            if has_traversal:
                warnings.append(
                    "Contenedor ZIP contiene rutas sospechosas (posible Path Traversal)."
                )

            is_signed = any(
                n.startswith("_xmlsignatures/")
                or n.endswith("vbaProjectSignature.bin")
                or n == "META-INF/documentsignatures.xml"
                for n in names
            )
            if is_signed:
                warnings.append("El documento contenedor incluye firmas digitales.")

            # Detectar ODF leyendo la entrada 'mimetype' (si existe y no está cifrada)
            if "mimetype" in names and not is_encrypted:
                try:
                    raw_mime = zf.read("mimetype")[:128].decode("ascii", errors="ignore").strip()
                    if raw_mime == "application/vnd.oasis.opendocument.text":
                        return InspectionOutcome(
                            format_id="odt",
                            is_encrypted=is_encrypted,
                            is_signed=is_signed,
                            is_container=True,
                            container_entries_count=entries_count,
                            warnings=tuple(warnings),
                        )
                    if raw_mime == "application/vnd.oasis.opendocument.spreadsheet":
                        return InspectionOutcome(
                            format_id="ods",
                            is_encrypted=is_encrypted,
                            is_signed=is_signed,
                            is_container=True,
                            container_entries_count=entries_count,
                            warnings=tuple(warnings),
                        )
                    if raw_mime == "application/vnd.oasis.opendocument.presentation":
                        return InspectionOutcome(
                            format_id="odp",
                            is_encrypted=is_encrypted,
                            is_signed=is_signed,
                            is_container=True,
                            container_entries_count=entries_count,
                            warnings=tuple(warnings),
                        )
                except (zipfile.BadZipFile, RuntimeError):
                    warnings.append("No se pudo leer la entrada 'mimetype' del contenedor ODF.")

            # Detectar OOXML (DOCX / XLSX / XLSM / PPTX)
            if "[Content_Types].xml" in names:
                if any(n.startswith("word/") for n in names):
                    return InspectionOutcome(
                        format_id="docx",
                        is_encrypted=is_encrypted,
                        is_signed=is_signed,
                        is_container=True,
                        container_entries_count=entries_count,
                        warnings=tuple(warnings),
                    )
                if any(n.startswith("xl/") for n in names):
                    has_macros = any(n.lower().endswith("vbaproject.bin") for n in names)
                    fmt = "xlsm" if has_macros else "xlsx"
                    if has_macros:
                        warnings.append("Hoja de cálculo con macros VBA (vbaProject.bin).")
                    return InspectionOutcome(
                        format_id=fmt,
                        is_encrypted=is_encrypted,
                        is_signed=is_signed,
                        is_container=True,
                        container_entries_count=entries_count,
                        warnings=tuple(warnings),
                    )
                if any(n.startswith("ppt/") for n in names):
                    return InspectionOutcome(
                        format_id="pptx",
                        is_encrypted=is_encrypted,
                        is_signed=is_signed,
                        is_container=True,
                        container_entries_count=entries_count,
                        warnings=tuple(warnings),
                    )

            return InspectionOutcome(
                format_id="zip",
                is_encrypted=is_encrypted,
                is_signed=is_signed,
                is_container=True,
                container_entries_count=entries_count,
                warnings=tuple(warnings),
            )
    except (zipfile.BadZipFile, OSError, EOFError) as exc:
        return InspectionOutcome(
            format_id="zip",
            is_corrupted=True,
            is_container=True,
            warnings=(f"Contenedor ZIP dañado o truncado: {exc}",),
        )


def inspect_pdf_structure(head: bytes, tail: bytes, file_size: int) -> InspectionOutcome:
    """Inspecciona cabeceras y trailer PDF para detectar cifrado, firmas y truncamiento."""
    warnings: list[str] = []
    combined = head + b"\n" + tail

    is_encrypted = b"/Encrypt" in combined
    is_signed = (b"/ByteRange" in combined) and (
        b"/Sig" in combined or b"/Adobe.PPKLite" in combined or b"/adbe.pkcs7" in combined
    )
    has_eof = b"%%EOF" in tail
    is_corrupted = (file_size < 32) or (not has_eof)

    if is_encrypted:
        warnings.append("PDF cifrado detectado (/Encrypt).")
    if is_signed:
        warnings.append("PDF firmado digitalmente detectado (/ByteRange + /Sig).")
    if not has_eof:
        warnings.append("PDF posiblemente truncado o dañado: falta marcador %%EOF.")

    return InspectionOutcome(
        format_id="pdf",
        is_encrypted=is_encrypted,
        is_signed=is_signed,
        is_corrupted=is_corrupted,
        warnings=tuple(warnings),
    )


def inspect_ole2_container(sample: bytes, declared_ext: str) -> InspectionOutcome:
    """Inspecciona un contenedor OLE2/CFBF (DOC, XLS, PPT, MSG, RVT, Office cifrado)."""
    warnings: list[str] = []
    # En OLE2 los nombres de directorio suelen estar en UTF-16LE
    utf16_markers = {
        "encrypted": "EncryptedPackage".encode("utf-16le"),
        "doc": "WordDocument".encode("utf-16le"),
        "xls_wb": "Workbook".encode("utf-16le"),
        "xls_book": "Book".encode("utf-16le"),
        "ppt": "PowerPoint Document".encode("utf-16le"),
        "msg": "__substg1.0_".encode("utf-16le"),
        "revit": "BasicFileInfo".encode("utf-16le"),
    }

    if utf16_markers["encrypted"] in sample:
        warnings.append("Documento Office cifrado en contenedor OLE2 (EncryptedPackage).")
        fmt = declared_ext.lstrip(".") if declared_ext in {".docx", ".xlsx", ".pptx"} else "ole2"
        return InspectionOutcome(
            format_id=fmt,
            is_encrypted=True,
            is_container=True,
            warnings=tuple(warnings),
        )

    if utf16_markers["doc"] in sample:
        return InspectionOutcome(format_id="doc", is_container=True)
    if utf16_markers["xls_wb"] in sample or utf16_markers["xls_book"] in sample:
        return InspectionOutcome(format_id="xls", is_container=True)
    if utf16_markers["ppt"] in sample:
        return InspectionOutcome(format_id="ppt", is_container=True)
    if utf16_markers["msg"] in sample:
        return InspectionOutcome(format_id="msg", is_container=True)
    if utf16_markers["revit"] in sample:
        fmt = "rfa" if declared_ext == ".rfa" else "rvt"
        return InspectionOutcome(format_id=fmt, is_container=True)

    return InspectionOutcome(
        format_id="ole2",
        is_container=True,
        warnings=("Contenedor OLE2/CFBF genérico sin subtipo reconocido.",),
    )


def inspect_riff_or_bmff(head: bytes) -> InspectionOutcome | None:
    """Detecta contenedores RIFF (WAV, AVI, WEBP) y cajas ISO BMFF ftyp (MP4, MOV, HEIC, AAC)."""
    if len(head) >= 12 and head[:4] == b"RIFF":
        fourcc = head[8:12]
        if fourcc == b"WAVE":
            return InspectionOutcome(format_id="wav", is_container=True)
        if fourcc == b"AVI ":
            return InspectionOutcome(format_id="avi", is_container=True)
        if fourcc == b"WEBP":
            return InspectionOutcome(format_id="webp")

    if len(head) >= 12 and head[4:8] == b"ftyp":
        major_brand = head[8:12]
        if major_brand in _HEIC_BRANDS:
            return InspectionOutcome(format_id="heic", is_container=True)
        if major_brand in _MOV_BRANDS:
            return InspectionOutcome(format_id="mov", is_container=True)
        if major_brand in _AAC_BRANDS:
            return InspectionOutcome(format_id="aac", is_container=True)
        if major_brand in _MP4_BRANDS or b"mp4" in head[8:24].lower():
            return InspectionOutcome(format_id="mp4", is_container=True)

    return None


def inspect_pkcs12(head: bytes) -> InspectionOutcome | None:
    """Detecta contenedores criptográficos PKCS#12 (PFX / P12)."""
    if len(head) >= 24 and head[0] == 0x30 and (
        _PKCS7_DATA_OID in head[:256] or _PKCS12_PREFIX_OID in head[:256]
    ):
        return InspectionOutcome(
            format_id="pfx",
            is_encrypted=True,
            warnings=(
                "Contenedor criptográfico PKCS#12 (PFX/P12) protegido: no modificable.",
            ),
        )
    return None


def inspect_text_format(
    sample: bytes,
    full_file_if_small: bytes | None,
) -> InspectionOutcome | None:
    """Clasifica formatos textuales y estructurados a partir del contenido real."""
    if not sample or b"\x00" in sample:
        return None

    try:
        text = sample.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = sample.decode("latin-1")
            # Evitar falsos positivos de binarios aleatorios en latin-1
            non_printable = sum(
                1 for ch in text[:1024] if ord(ch) < 32 and ch not in "\r\n\t\f"
            )
            if non_printable > max(5, len(text[:1024]) // 20):
                return None
        except UnicodeDecodeError:
            return None

    stripped = text.lstrip()
    if not stripped:
        return InspectionOutcome(format_id="txt")

    if stripped.startswith("{\\rtf"):
        return InspectionOutcome(format_id="rtf")

    if stripped.startswith("ISO-10303-21;"):
        upper_head = stripped[:2048].upper()
        if "FILE_SCHEMA" in upper_head and "IFC" in upper_head:
            return InspectionOutcome(format_id="ifc")
        return InspectionOutcome(format_id="step")

    # DXF ASCII (empieza por grupo 0 / SECTION)
    lines = [ln.strip() for ln in stripped.splitlines()[:20]]
    if len(lines) >= 4 and lines[0] == "0" and lines[1].upper() == "SECTION":
        return InspectionOutcome(format_id="dxf")

    # STL ASCII
    if stripped.lower().startswith("solid ") and "facet normal" in stripped[:2048].lower():
        return InspectionOutcome(format_id="stl")

    # XML / SVG (usando defusedxml para seguridad)
    if stripped.startswith("<"):
        lower_head = stripped[:1024].lower()
        if "<svg" in lower_head:
            return InspectionOutcome(format_id="svg")
        if stripped.startswith("<?xml") or (
            full_file_if_small is not None and _is_valid_xml(full_file_if_small)
        ):
            return InspectionOutcome(format_id="xml")

    # JSON / glTF
    if stripped[0] in "{[":
        payload_data: bytes | str = (
            full_file_if_small if full_file_if_small is not None else stripped
        )
        try:
            parsed = json_fast.loads(payload_data)
            if (
                isinstance(parsed, dict)
                and isinstance(parsed.get("asset"), dict)
                and "version" in parsed["asset"]
                and any(k in parsed for k in ("scenes", "nodes", "meshes", "buffers"))
            ):
                return InspectionOutcome(format_id="gltf")
            return InspectionOutcome(format_id="json")
        except (json_fast.JSONDecodeError, ValueError):
            pass

    # EML (RFC 5322: al menos 2 cabeceras estándar en la parte superior)
    header_block = stripped.split("\n\n", 1)[0][:2048]
    if len(_EMAIL_HEADER_RE.findall(header_block)) >= 2:
        return InspectionOutcome(format_id="eml")

    # Wavefront OBJ
    obj_prefixes = sum(1 for ln in lines[:15] if ln.startswith(("v ", "vn ", "vt ", "f ")))
    if obj_prefixes >= 3:
        return InspectionOutcome(format_id="obj")

    # CSV (múltiples líneas con mismo número de columnas >= 2)
    if _looks_like_csv(stripped):
        return InspectionOutcome(format_id="csv")

    return InspectionOutcome(format_id="txt")


def _is_valid_xml(raw: bytes) -> bool:
    try:
        DefusedET.fromstring(raw)
        return True
    except Exception:
        return False


def _looks_like_csv(text: str) -> bool:
    sample_lines = [ln for ln in text.splitlines()[:10] if ln.strip()]
    if len(sample_lines) < 2:
        return False
    for delimiter in (",", ";", "\t"):
        if delimiter not in sample_lines[0]:
            continue
        try:
            rows = list(csv.reader(io.StringIO("\n".join(sample_lines)), delimiter=delimiter))
        except csv.Error:
            continue
        if len(rows) >= 2 and len(rows[0]) >= 2 and all(len(r) == len(rows[0]) for r in rows):
            return True
    return False
