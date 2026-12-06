"""Pruebas de seguridad del File Detection Engine (extensiones falsas, cifrado, ZIP malicioso)."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.core.config import Settings
from app.detection.engine import FileDetectionEngine


@pytest.mark.security
def test_detects_executable_disguised_as_pdf(tmp_path: Path) -> None:
    engine = FileDetectionEngine(Settings(data_dir=tmp_path))

    fake_pdf = tmp_path / "nomina_2026.pdf"
    fake_pdf.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64)

    result = engine.detect(fake_pdf)
    assert result.detected_format == "unknown"
    assert result.extension_mismatch is True
    assert any("ejecutable" in w.lower() for w in result.warnings)


@pytest.mark.security
def test_detects_extension_spoofing_between_formats(tmp_path: Path) -> None:
    engine = FileDetectionEngine(Settings(data_dir=tmp_path))

    # PNG renombrado a .jpg
    spoofed = tmp_path / "imagen_falsa.jpg"
    spoofed.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20 + b"IEND\xaeB`\x82")

    result = engine.detect(spoofed)
    assert result.detected_format == "png"
    assert result.declared_extension == ".jpg"
    assert result.extension_mismatch is True

    # Texto plano renombrado a .pdf
    txt_as_pdf = tmp_path / "documento_falso.pdf"
    txt_as_pdf.write_text("Esto no es un PDF real.", encoding="utf-8")

    result_txt = engine.detect(txt_as_pdf)
    assert result_txt.detected_format == "txt"
    assert result_txt.extension_mismatch is True


@pytest.mark.security
def test_detects_zip_with_path_traversal_member(tmp_path: Path) -> None:
    engine = FileDetectionEngine(Settings(data_dir=tmp_path))

    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../etc/passwd", b"root:x:0:0")

    result = engine.detect(evil_zip)
    assert result.detected_format == "zip"
    assert any("path traversal" in w.lower() for w in result.warnings)


@pytest.mark.security
def test_detects_zip_with_encrypted_entry_flag(tmp_path: Path) -> None:
    engine = FileDetectionEngine(Settings(data_dir=tmp_path))

    enc_zip = tmp_path / "cifrado.zip"
    with zipfile.ZipFile(enc_zip, "w") as zf:
        zf.writestr("secreto.txt", b"contenido")

    # Activa el bit 0 de general purpose bit flag en local header y central directory
    raw = bytearray(enc_zip.read_bytes())
    raw[6] |= 0x01
    cd_offset = raw.find(b"PK\x01\x02")
    assert cd_offset != -1
    raw[cd_offset + 8] |= 0x01
    enc_zip.write_bytes(bytes(raw))

    result = engine.detect(enc_zip)
    assert result.detected_format == "zip"
    assert result.is_encrypted is True


@pytest.mark.security
def test_detects_zip_bomb_ratio_warning_without_extracting(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        max_uncompressed_archive_mb=1,
        max_compression_ratio=20.0,
    )
    engine = FileDetectionEngine(settings)

    bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("zeros.bin", b"\x00" * (2 * 1024 * 1024))

    result = engine.detect(bomb)
    assert result.detected_format == "zip"
    assert any("zip bomb" in w.lower() for w in result.warnings)
