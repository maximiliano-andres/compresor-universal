"""Módulo de validación estricta de integridad binaria, estructural y semántica."""

from __future__ import annotations

import bz2
import gzip
import hashlib
import lzma
import struct
import zipfile
from pathlib import Path

import docx
import pikepdf
import zstandard as zstd
from defusedxml import ElementTree as DefusedET
from PIL import Image, ImageChops
from pptx import Presentation
from pypdf import PdfReader
from python_calamine import CalamineWorkbook

from app.core import json_fast
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.core.logging import get_logger
from app.core.models import CheckDetail, FileAnalysis, ValidationResult
from app.storage.manager import StorageManager

logger = get_logger(__name__)


class IntegrityValidator:
    """Valida integridad binaria, estructural y semántica antes de publicar resultados.

    Diferencia explícitamente:
    - **Integridad binaria del original:** el SHA-256 del original nunca puede cambiar.
    - **Integridad binaria de flujo:** para archivos comprimidos (GZ/BZ2/XZ/ZST/ZIP),
      el contenido descomprimido debe ser idéntico bit a bit.
    - **Integridad estructural y semántica:** el archivo optimizado puede tener un SHA-256
      distinto, pero debe abrirse con motores independientes y conservar su contenido.
    """

    def __init__(self, settings: Settings, storage: StorageManager | None = None) -> None:
        self._settings = settings
        self._storage = storage or StorageManager(settings)
        self._chunk_bytes = settings.streaming_chunk_bytes

    def validate(
        self,
        *,
        original_path: Path,
        processed_path: Path,
        analysis: FileAnalysis,
        compression_mode: CompressionMode = CompressionMode.LOSSLESS,
    ) -> ValidationResult:
        """Ejecuta todas las comprobaciones aplicables al formato y consolida el veredicto."""
        binary_checks: list[CheckDetail] = []
        structural_checks: list[CheckDetail] = []
        semantic_checks: list[CheckDetail] = []
        failures: list[str] = []

        sha_before = analysis.sha256_original
        sha_after = self._storage.compute_sha256(original_path)
        original_intact = sha_before == sha_after
        binary_checks.append(
            CheckDetail(
                name="original_sha256_intact",
                passed=original_intact,
                message="Original intacto"
                if original_intact
                else "El archivo original cambió durante el procesamiento.",
            )
        )
        if not original_intact:
            failures.append("El SHA-256 del archivo original fue alterado.")

        if not processed_path.is_file():
            failures.append(f"El archivo procesado no existe: {processed_path}")
            return ValidationResult(
                passed=False,
                original_intact=original_intact,
                sha256_original_before=sha_before,
                sha256_original_after=sha_after,
                sha256_output=None,
                binary_checks=tuple(binary_checks),
                structural_checks=tuple(structural_checks),
                semantic_checks=tuple(semantic_checks),
                failure_reasons=tuple(failures),
            )

        out_size = processed_path.stat().st_size
        non_empty = out_size > 0
        binary_checks.append(
            CheckDetail(
                name="output_non_empty",
                passed=non_empty,
                message=f"Tamaño de salida: {out_size} bytes",
            )
        )
        if not non_empty:
            failures.append("El archivo resultante está vacío (posible truncamiento).")
            return ValidationResult(
                passed=False,
                original_intact=original_intact,
                sha256_original_before=sha_before,
                sha256_original_after=sha_after,
                sha256_output=None,
                binary_checks=tuple(binary_checks),
                structural_checks=tuple(structural_checks),
                semantic_checks=tuple(semantic_checks),
                failure_reasons=tuple(failures),
            )

        sha_output = self._storage.compute_sha256(processed_path)
        fmt = analysis.detected_file.detected_format

        if fmt == "pdf":
            self._validate_pdf(
                original_path, processed_path, structural_checks, semantic_checks, failures
            )
        elif fmt in {"docx", "xlsx", "xlsm", "pptx", "odt", "ods", "odp"}:
            self._validate_office(
                fmt, original_path, processed_path, structural_checks, semantic_checks, failures
            )
        elif fmt == "zip":
            self._validate_zip(
                original_path, processed_path, binary_checks, structural_checks, failures
            )
        elif fmt in {"gz", "bz2", "xz", "zst"}:
            self._validate_compressed_stream(
                fmt, original_path, processed_path, binary_checks, failures
            )
        elif fmt in {"png", "tiff", "gif", "webp", "jpeg"}:
            self._validate_image(
                original_path,
                processed_path,
                compression_mode,
                structural_checks,
                semantic_checks,
                failures,
            )
        elif fmt in {"json", "gltf"}:
            self._validate_json(
                original_path, processed_path, structural_checks, semantic_checks, failures
            )
        elif fmt == "glb":
            self._validate_glb(
                original_path,
                processed_path,
                binary_checks,
                structural_checks,
                semantic_checks,
                failures,
            )
        elif fmt in {"dxf", "ifc", "step"}:
            self._validate_open_cad_ascii(
                fmt, original_path, processed_path, structural_checks, semantic_checks, failures
            )
        elif fmt in {"xml", "svg"}:
            self._validate_xml(
                original_path, processed_path, structural_checks, semantic_checks, failures
            )

        all_checks = [*binary_checks, *structural_checks, *semantic_checks]
        passed = original_intact and not failures and all(c.passed for c in all_checks)

        if not passed:
            logger.error(
                "integrity_validation_failed",
                module_folder="app/integrity",
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=fmt,
                original_intact=original_intact,
                failure_reasons=failures,
            )
        else:
            logger.info(
                "integrity_validation_passed",
                module_folder="app/integrity",
                file_path=str(original_path),
                parent_dir=str(original_path.parent),
                detected_format=fmt,
                checks_count=len(all_checks),
            )

        return ValidationResult(
            passed=passed,
            original_intact=original_intact,
            sha256_original_before=sha_before,
            sha256_original_after=sha_after,
            sha256_output=sha_output,
            binary_checks=tuple(binary_checks),
            structural_checks=tuple(structural_checks),
            semantic_checks=tuple(semantic_checks),
            failure_reasons=tuple(failures),
        )

    @staticmethod
    def _validate_pdf(
        original: Path,
        processed: Path,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            with pikepdf.open(original) as orig_pike, pikepdf.open(processed) as proc_pike:
                pike_pages_ok = len(orig_pike.pages) == len(proc_pike.pages)
                structural.append(
                    CheckDetail(
                        name="pdf_pikepdf_open_and_pages",
                        passed=pike_pages_ok,
                        message=(
                            f"Páginas pikepdf: {len(orig_pike.pages)} -> {len(proc_pike.pages)}"
                        ),
                    )
                )
                if not pike_pages_ok:
                    failures.append("Discrepancia en número de páginas PDF (pikepdf).")
        except Exception as exc:
            structural.append(CheckDetail(name="pdf_pikepdf_open", passed=False, message=str(exc)))
            failures.append(f"Error abriendo PDF optimizado con pikepdf: {exc}")
            return

        # Validación cruzada independiente con pypdf + comparación semántica de texto
        try:
            orig_reader = PdfReader(str(original))
            proc_reader = PdfReader(str(processed))
            pages_match = len(orig_reader.pages) == len(proc_reader.pages)
            structural.append(
                CheckDetail(
                    name="pdf_pypdf_cross_check",
                    passed=pages_match,
                    message=f"Páginas pypdf: {len(orig_reader.pages)} -> {len(proc_reader.pages)}",
                )
            )
            if not pages_match:
                failures.append("Discrepancia en número de páginas PDF (pypdf).")
                return

            orig_texts = [(p.extract_text() or "").strip() for p in orig_reader.pages]
            proc_texts = [(p.extract_text() or "").strip() for p in proc_reader.pages]
            text_match = orig_texts == proc_texts
            semantic.append(
                CheckDetail(
                    name="pdf_extracted_text_preserved",
                    passed=text_match,
                    message="Texto extraído idéntico" if text_match else "Texto extraído difiere",
                )
            )
            if not text_match:
                failures.append("El texto extraíble del PDF cambió tras la optimización.")
        except Exception as exc:
            structural.append(
                CheckDetail(name="pdf_pypdf_cross_check", passed=False, message=str(exc))
            )
            failures.append(f"Error validando PDF con pypdf: {exc}")

    @staticmethod
    def _validate_office(
        fmt: str,
        original: Path,
        processed: Path,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        # 1. Integridad estructural ZIP + CRC32 + reglas ODF/XLSM
        try:
            with zipfile.ZipFile(original, "r") as zorig, zipfile.ZipFile(processed, "r") as zproc:
                bad_member = zproc.testzip()
                crc_ok = bad_member is None
                structural.append(
                    CheckDetail(
                        name="office_zip_crc32",
                        passed=crc_ok,
                        message="CRC32 OK" if crc_ok else f"Miembro corrupto: {bad_member}",
                    )
                )
                if not crc_ok:
                    failures.append(f"Error CRC32 en contenedor {fmt}: {bad_member}")
                    return

                orig_names = {i.filename for i in zorig.infolist() if not i.is_dir()}
                proc_names = {i.filename for i in zproc.infolist() if not i.is_dir()}
                names_ok = orig_names == proc_names
                structural.append(
                    CheckDetail(
                        name="office_entries_preserved",
                        passed=names_ok,
                        message=f"Entradas: {len(orig_names)} -> {len(proc_names)}",
                    )
                )
                if not names_ok:
                    failures.append(f"Lista de partes internas alterada en {fmt}.")

                if fmt in {"odt", "ods", "odp"}:
                    first_info = zproc.infolist()[0]
                    odf_ok = (
                        first_info.filename == "mimetype"
                        and first_info.compress_type == zipfile.ZIP_STORED
                    )
                    structural.append(
                        CheckDetail(
                            name="odf_mimetype_first_stored",
                            passed=odf_ok,
                            message="Regla ODF mimetype válida"
                            if odf_ok
                            else "mimetype debe ser la primera entrada sin compresión",
                        )
                    )
                    if not odf_ok:
                        failures.append("Violación de estándar ODF en entrada 'mimetype'.")

                if fmt == "xlsm":
                    for name in orig_names:
                        if name.lower().endswith("vbaproject.bin"):
                            vba_ok = zorig.read(name) == zproc.read(name)
                            structural.append(
                                CheckDetail(
                                    name="xlsm_vba_exact_match",
                                    passed=vba_ok,
                                    message="vbaProject.bin intacto"
                                    if vba_ok
                                    else "vbaProject.bin fue alterado",
                                )
                            )
                            if not vba_ok:
                                failures.append("Macros VBA alteradas en XLSM.")
        except Exception as exc:
            structural.append(CheckDetail(name="office_zip_open", passed=False, message=str(exc)))
            failures.append(f"Contenedor {fmt} inválido: {exc}")
            return

        # 2. Validación semántica específica con librerías de Office
        try:
            if fmt == "docx":
                d_orig = docx.Document(str(original))
                d_proc = docx.Document(str(processed))
                orig_paras = [p.text for p in d_orig.paragraphs]
                proc_paras = [p.text for p in d_proc.paragraphs]
                sem_ok = orig_paras == proc_paras and len(d_orig.tables) == len(d_proc.tables)
                semantic.append(
                    CheckDetail(
                        name="docx_semantic_content",
                        passed=sem_ok,
                        message=f"Párrafos: {len(orig_paras)}, Tablas: {len(d_orig.tables)}",
                    )
                )
                if not sem_ok:
                    failures.append("Contenido semántico de DOCX difiere tras optimización.")
            elif fmt in {"xlsx", "xlsm"}:
                # Validación semántica ultrarrápida usando python-calamine (motor Rust)
                wb_orig = CalamineWorkbook.from_path(str(original))
                wb_proc = CalamineWorkbook.from_path(str(processed))
                sheets_ok = wb_orig.sheet_names == wb_proc.sheet_names
                cells_ok = sheets_ok
                if sheets_ok:
                    for name in wb_orig.sheet_names:
                        rows_o = wb_orig.get_sheet_by_name(name).to_python()
                        rows_p = wb_proc.get_sheet_by_name(name).to_python()
                        if rows_o != rows_p:
                            cells_ok = False
                            break

                semantic.append(
                    CheckDetail(
                        name="xlsx_semantic_sheets_and_cells",
                        passed=cells_ok,
                        message="Hojas y celdas idénticas (calamine Rust)"
                        if cells_ok
                        else "Discrepancia en hojas o celdas",
                    )
                )
                if not cells_ok:
                    failures.append(f"Contenido de hojas/celdas difiere en {fmt}.")
            elif fmt == "pptx":
                p_orig = Presentation(str(original))
                p_proc = Presentation(str(processed))
                slides_ok = len(p_orig.slides) == len(p_proc.slides)
                texts_o = [
                    [str(getattr(s, "text", "")) for s in slide.shapes if s.has_text_frame]
                    for slide in p_orig.slides
                ]
                texts_p = [
                    [str(getattr(s, "text", "")) for s in slide.shapes if s.has_text_frame]
                    for slide in p_proc.slides
                ]
                sem_ok = slides_ok and texts_o == texts_p
                semantic.append(
                    CheckDetail(
                        name="pptx_semantic_slides",
                        passed=sem_ok,
                        message=f"Diapositivas: {len(p_orig.slides)} -> {len(p_proc.slides)}",
                    )
                )
                if not sem_ok:
                    failures.append("Contenido de diapositivas PPTX difiere tras optimización.")
        except Exception as exc:
            semantic.append(
                CheckDetail(name=f"{fmt}_semantic_open", passed=False, message=str(exc))
            )
            failures.append(f"Error en lectura semántica de {fmt}: {exc}")

    @staticmethod
    def _validate_zip(
        original: Path,
        processed: Path,
        binary: list[CheckDetail],
        structural: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            with zipfile.ZipFile(original, "r") as zorig, zipfile.ZipFile(processed, "r") as zproc:
                bad = zproc.testzip()
                structural.append(
                    CheckDetail(
                        name="zip_testzip_crc32",
                        passed=bad is None,
                        message="CRC32 íntegro" if bad is None else f"Entrada corrupta: {bad}",
                    )
                )
                if bad is not None:
                    failures.append(f"ZIP corrupto en entrada: {bad}")
                    return

                orig_map = {
                    i.filename: (i.file_size, i.CRC) for i in zorig.infolist() if not i.is_dir()
                }
                proc_map = {
                    i.filename: (i.file_size, i.CRC) for i in zproc.infolist() if not i.is_dir()
                }
                exact = orig_map == proc_map
                binary.append(
                    CheckDetail(
                        name="zip_members_exact_crc_and_size",
                        passed=exact,
                        message="Todas las entradas coinciden en tamaño y CRC32"
                        if exact
                        else "Diferencia en entradas o CRC32",
                    )
                )
                if not exact:
                    failures.append("El contenido descomprimido del ZIP difiere del original.")
        except Exception as exc:
            structural.append(CheckDetail(name="zip_open", passed=False, message=str(exc)))
            failures.append(f"Error validando ZIP: {exc}")

    def _validate_compressed_stream(
        self,
        fmt: str,
        original: Path,
        processed: Path,
        binary: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            orig_hash = self._decompressed_stream_sha256(fmt, original)
            proc_hash = self._decompressed_stream_sha256(fmt, processed)
            exact = orig_hash == proc_hash
            binary.append(
                CheckDetail(
                    name=f"{fmt}_decompressed_sha256_match",
                    passed=exact,
                    message="Flujo descomprimido idéntico bit a bit"
                    if exact
                    else "Flujo descomprimido difiere",
                )
            )
            if not exact:
                failures.append(f"El flujo descomprimido de {fmt} no coincide con el original.")
        except Exception as exc:
            binary.append(
                CheckDetail(name=f"{fmt}_decompress_verify", passed=False, message=str(exc))
            )
            failures.append(f"Error descomprimiendo {fmt} para verificación: {exc}")

    def _decompressed_stream_sha256(self, fmt: str, path: Path) -> str:
        hasher = hashlib.sha256()
        if fmt == "gz":
            with gzip.open(path, "rb") as stream:
                while chunk := stream.read(self._chunk_bytes):
                    hasher.update(chunk)
        elif fmt == "bz2":
            with bz2.open(path, "rb") as stream:
                while chunk := stream.read(self._chunk_bytes):
                    hasher.update(chunk)
        elif fmt == "xz":
            with lzma.open(path, "rb") as stream:
                while chunk := stream.read(self._chunk_bytes):
                    hasher.update(chunk)
        elif fmt == "zst":
            decompressor = zstd.ZstdDecompressor()
            with path.open("rb") as raw, decompressor.stream_reader(raw) as stream:
                while chunk := stream.read(self._chunk_bytes):
                    hasher.update(chunk)
        return hasher.hexdigest()

    @staticmethod
    def _validate_image(
        original: Path,
        processed: Path,
        mode: CompressionMode,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        chops_modes = {"L", "LA", "RGB", "RGBA", "CMYK"}
        try:
            with Image.open(original) as orig_img, Image.open(processed) as proc_img:
                orig_n = int(getattr(orig_img, "n_frames", 1))
                proc_n = int(getattr(proc_img, "n_frames", 1))
                frames_ok = orig_n == proc_n
                dims_ok = frames_ok
                pixels_ok = True

                if frames_ok:
                    for frame_idx in range(orig_n):
                        if orig_n > 1:
                            orig_img.seek(frame_idx)
                            proc_img.seek(frame_idx)
                        if orig_img.size != proc_img.size:
                            dims_ok = False
                            break
                        if mode == CompressionMode.LOSSLESS and pixels_ok:
                            proc_cmp = (
                                proc_img
                                if proc_img.mode == orig_img.mode
                                else proc_img.convert(orig_img.mode)
                            )
                            if orig_img.mode in chops_modes:
                                diff = ImageChops.difference(orig_img, proc_cmp)
                                if diff.getbbox() is not None:
                                    pixels_ok = False
                            elif orig_img.tobytes() != proc_cmp.tobytes():
                                pixels_ok = False

                structural.append(
                    CheckDetail(
                        name="image_decode_and_dimensions",
                        passed=dims_ok,
                        message=f"Frames: {orig_n}, Dimensión: {orig_img.size}",
                    )
                )
                if not dims_ok:
                    failures.append("Discrepancia en frames o dimensiones de la imagen.")
                    return

                if mode == CompressionMode.LOSSLESS:
                    semantic.append(
                        CheckDetail(
                            name="image_lossless_pixel_exact",
                            passed=pixels_ok,
                            message="Píxeles 100% idénticos"
                            if pixels_ok
                            else "Diferencia de píxeles detectada en modo Lossless",
                        )
                    )
                    if not pixels_ok:
                        failures.append(
                            "Violación Lossless: los píxeles de la imagen optimizada difieren."
                        )
        except Exception as exc:
            structural.append(CheckDetail(name="image_decode", passed=False, message=str(exc)))
            failures.append(f"Error decodificando imagen optimizada: {exc}")

    @staticmethod
    def _validate_json(
        original: Path,
        processed: Path,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            orig_obj = json_fast.loads(original.read_bytes())
            proc_obj = json_fast.loads(processed.read_bytes())
            structural.append(
                CheckDetail(name="json_valid_parse", passed=True, message="JSON OK (orjson)")
            )
            sem_ok = orig_obj == proc_obj
            semantic.append(
                CheckDetail(
                    name="json_semantic_equality",
                    passed=sem_ok,
                    message="Estructura JSON idéntica" if sem_ok else "Datos JSON difieren",
                )
            )
            if not sem_ok:
                failures.append("El contenido semántico del JSON difiere tras minificar.")
        except Exception as exc:
            structural.append(CheckDetail(name="json_valid_parse", passed=False, message=str(exc)))
            failures.append(f"JSON resultante inválido: {exc}")

    @staticmethod
    def _validate_xml(
        original: Path,
        processed: Path,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            orig_root = DefusedET.fromstring(original.read_bytes())
            proc_root = DefusedET.fromstring(processed.read_bytes())
            structural.append(
                CheckDetail(name="xml_defused_parse", passed=True, message="XML bien formado")
            )
            orig_tags = [el.tag for el in orig_root.iter()]
            proc_tags = [el.tag for el in proc_root.iter()]
            sem_ok = orig_tags == proc_tags
            semantic.append(
                CheckDetail(
                    name="xml_element_tree_preserved",
                    passed=sem_ok,
                    message=f"Elementos: {len(orig_tags)} -> {len(proc_tags)}",
                )
            )
            if not sem_ok:
                failures.append("El árbol de elementos XML/SVG difiere tras la optimización.")
        except Exception as exc:
            structural.append(CheckDetail(name="xml_defused_parse", passed=False, message=str(exc)))
            failures.append(f"XML/SVG resultante inválido: {exc}")

    @staticmethod
    def _validate_glb(
        original: Path,
        processed: Path,
        binary: list[CheckDetail],
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            raw_o = original.read_bytes()
            raw_p = processed.read_bytes()
            o_ver, _o_tot = struct.unpack_from("<II", raw_o, 4)
            p_ver, p_tot = struct.unpack_from("<II", raw_p, 4)
            hdr_ok = raw_p[:4] == b"glTF" and p_ver == o_ver == 2 and p_tot == len(raw_p)
            structural.append(
                CheckDetail(
                    name="glb_header_and_length",
                    passed=hdr_ok,
                    message="Cabecera GLB v2 válida" if hdr_ok else "Cabecera GLB inválida",
                )
            )
            if not hdr_ok:
                failures.append("Cabecera o longitud GLB inválida.")
                return

            o_jlen, _ = struct.unpack_from("<II", raw_o, 12)
            p_jlen, _ = struct.unpack_from("<II", raw_p, 12)
            o_json = json_fast.loads(raw_o[20 : 20 + o_jlen])
            p_json = json_fast.loads(raw_p[20 : 20 + p_jlen])
            json_ok = o_json == p_json
            semantic.append(
                CheckDetail(
                    name="glb_json_chunk_semantic_equal",
                    passed=json_ok,
                    message="Chunk JSON semánticamente idéntico"
                    if json_ok
                    else "Chunk JSON difiere",
                )
            )
            bin_ok = raw_o[20 + o_jlen :] == raw_p[20 + p_jlen :]
            binary.append(
                CheckDetail(
                    name="glb_bin_chunk_exact_match",
                    passed=bin_ok,
                    message="Chunk BIN idéntico bit a bit" if bin_ok else "Chunk BIN alterado",
                )
            )
            if not json_ok or not bin_ok:
                failures.append("El contenido JSON o BIN del modelo GLB difiere del original.")
        except Exception as exc:
            structural.append(CheckDetail(name="glb_parse", passed=False, message=str(exc)))
            failures.append(f"Error validando GLB: {exc}")

    @staticmethod
    def _validate_open_cad_ascii(
        fmt: str,
        original: Path,
        processed: Path,
        structural: list[CheckDetail],
        semantic: list[CheckDetail],
        failures: list[str],
    ) -> None:
        try:
            orig_lines = [
                ln.strip()
                for ln in original.read_text(encoding="utf-8-sig").splitlines()
                if ln.strip()
            ]
            proc_lines = [
                ln.strip()
                for ln in processed.read_text(encoding="utf-8-sig").splitlines()
                if ln.strip()
            ]
            if fmt == "dxf":
                ok = (
                    len(proc_lines) >= 4
                    and proc_lines[0] == "0"
                    and proc_lines[1].upper() == "SECTION"
                    and proc_lines[-1].upper() == "EOF"
                    and orig_lines == proc_lines
                )
            else:
                ok = (
                    bool(proc_lines)
                    and proc_lines[0].startswith("ISO-10303-21;")
                    and orig_lines == proc_lines
                )
            structural.append(
                CheckDetail(name=f"{fmt}_structure_preserved", passed=ok, message="Estructura OK")
            )
            semantic.append(
                CheckDetail(
                    name=f"{fmt}_tokens_preserved",
                    passed=ok,
                    message=f"Líneas significativas: {len(orig_lines)} -> {len(proc_lines)}",
                )
            )
            if not ok:
                failures.append(f"Contenido {fmt.upper()} alterado tras normalización.")
        except Exception as exc:
            structural.append(CheckDetail(name=f"{fmt}_parse", passed=False, message=str(exc)))
            failures.append(f"Error validando {fmt.upper()}: {exc}")
