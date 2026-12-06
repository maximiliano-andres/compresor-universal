"""Pruebas unitarias para FileDetectionEngine (Magic Bytes, contenedores y formatos)."""

from __future__ import annotations

import bz2
import gzip
import io
import lzma
import struct
import tarfile
import zipfile
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.enums import FileCategory
from app.detection.engine import FileDetectionEngine


def _make_engine(tmp_path: Path) -> FileDetectionEngine:
    return FileDetectionEngine(Settings(data_dir=tmp_path))


def _write_zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return path


@pytest.mark.unit
def test_detect_pdf_valid_encrypted_signed_and_truncated(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    valid_pdf = tmp_path / "factura.pdf"
    valid_pdf.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
    res_valid = engine.detect(valid_pdf)
    assert res_valid.detected_format == "pdf"
    assert res_valid.mime_type == "application/pdf"
    assert res_valid.category == FileCategory.DOCUMENT
    assert res_valid.is_corrupted is False
    assert res_valid.is_encrypted is False
    assert res_valid.is_signed is False
    assert res_valid.extension_mismatch is False

    enc_pdf = tmp_path / "confidencial.pdf"
    enc_pdf.write_bytes(b"%PDF-1.7\n1 0 obj << /Encrypt 2 0 R >> endobj\n%%EOF\n")
    res_enc = engine.detect(enc_pdf)
    assert res_enc.detected_format == "pdf"
    assert res_enc.is_encrypted is True

    signed_pdf = tmp_path / "contrato_firmado.pdf"
    signed_pdf.write_bytes(
        b"%PDF-1.7\n1 0 obj << /Type /Sig /ByteRange [0 10 20 30] >> endobj\n%%EOF\n"
    )
    res_signed = engine.detect(signed_pdf)
    assert res_signed.detected_format == "pdf"
    assert res_signed.is_signed is True

    trunc_pdf = tmp_path / "danado.pdf"
    trunc_pdf.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>")
    res_trunc = engine.detect(trunc_pdf)
    assert res_trunc.detected_format == "pdf"
    assert res_trunc.is_corrupted is True


@pytest.mark.unit
def test_detect_ooxml_odf_and_generic_zip(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    docx = _write_zip(
        tmp_path / "contrato.docx",
        {"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<w:document/>"},
    )
    assert engine.detect(docx).detected_format == "docx"

    xlsx = _write_zip(
        tmp_path / "balance.xlsx",
        {"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<workbook/>"},
    )
    assert engine.detect(xlsx).detected_format == "xlsx"

    xlsm = _write_zip(
        tmp_path / "macros.xlsm",
        {
            "[Content_Types].xml": b"<Types/>",
            "xl/workbook.xml": b"<workbook/>",
            "xl/vbaProject.bin": b"VBA",
        },
    )
    res_xlsm = engine.detect(xlsm)
    assert res_xlsm.detected_format == "xlsm"
    assert any("macros" in w.lower() for w in res_xlsm.warnings)

    pptx = _write_zip(
        tmp_path / "deck.pptx",
        {"[Content_Types].xml": b"<Types/>", "ppt/presentation.xml": b"<p:presentation/>"},
    )
    assert engine.detect(pptx).detected_format == "pptx"

    odt = _write_zip(
        tmp_path / "memo.odt",
        {"mimetype": b"application/vnd.oasis.opendocument.text", "content.xml": b"<doc/>"},
    )
    assert engine.detect(odt).detected_format == "odt"

    generic_zip = _write_zip(tmp_path / "lote.zip", {"notas.txt": b"hola mundo"})
    res_zip = engine.detect(generic_zip)
    assert res_zip.detected_format == "zip"
    assert res_zip.is_container is True
    assert res_zip.container_entries_count == 1


@pytest.mark.unit
def test_detect_images_and_archives(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    png = tmp_path / "logo.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20 + b"IEND\xaeB`\x82")
    res_png = engine.detect(png)
    assert res_png.detected_format == "png"
    assert res_png.is_corrupted is False

    jpg = tmp_path / "foto.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 20 + b"\xff\xd9")
    res_jpg = engine.detect(jpg)
    assert res_jpg.detected_format == "jpeg"
    assert res_jpg.is_corrupted is False

    webp = tmp_path / "banner.webp"
    webp.write_bytes(b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 16)
    assert engine.detect(webp).detected_format == "webp"

    gz = tmp_path / "backup.gz"
    gz.write_bytes(gzip.compress(b"datos contables" * 10))
    assert engine.detect(gz).detected_format == "gz"

    bz = tmp_path / "backup.bz2"
    bz.write_bytes(bz2.compress(b"datos contables" * 10))
    assert engine.detect(bz).detected_format == "bz2"

    xz = tmp_path / "backup.xz"
    xz.write_bytes(lzma.compress(b"datos contables" * 10))
    assert engine.detect(xz).detected_format == "xz"

    tar_path = tmp_path / "paquete.tar"
    with tarfile.open(tar_path, "w") as tf:
        info = tarfile.TarInfo("a.txt")
        data = b"hola"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))
    assert engine.detect(tar_path).detected_format == "tar"

    rar = tmp_path / "legacy.rar"
    rar.write_bytes(b"Rar!\x1a\x07\x01\x00" + b"\x00" * 16)
    assert engine.detect(rar).detected_format == "rar"


@pytest.mark.unit
def test_detect_structured_text_cad_3d_email_and_crypto(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    js = tmp_path / "config.json"
    js.write_text('{"empresa": "ACME", "total": 1200}', encoding="utf-8")
    assert engine.detect(js).detected_format == "json"

    xml_file = tmp_path / "factura.xml"
    xml_file.write_text('<?xml version="1.0"?><factura><id>1</id></factura>', encoding="utf-8")
    assert engine.detect(xml_file).detected_format == "xml"

    svg = tmp_path / "plano.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><rect width="10"/></svg>',
        encoding="utf-8",
    )
    assert engine.detect(svg).detected_format == "svg"

    csv_file = tmp_path / "nomina.csv"
    csv_file.write_text("id,nombre,salario\n1,Ana,3500\n2,Luis,4100\n", encoding="utf-8")
    assert engine.detect(csv_file).detected_format == "csv"

    dwg = tmp_path / "planta.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 32)
    assert engine.detect(dwg).detected_format == "dwg"

    dxf = tmp_path / "planta.dxf"
    dxf.write_text("0\nSECTION\n2\nHEADER\n0\nENDSEC\n0\nEOF\n", encoding="utf-8")
    assert engine.detect(dxf).detected_format == "dxf"

    ifc = tmp_path / "edificio.ifc"
    ifc.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nEND-ISO-10303-21;\n",
        encoding="utf-8",
    )
    assert engine.detect(ifc).detected_format == "ifc"

    step = tmp_path / "pieza.step"
    step.write_text(
        "ISO-10303-21;\nHEADER;\nFILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\n",
        encoding="utf-8",
    )
    assert engine.detect(step).detected_format == "step"

    eml = tmp_path / "correo.eml"
    eml.write_text(
        "From: finanzas@empresa.com\nTo: rrhh@empresa.com\nSubject: Cierre\n\nAdjunto.\n",
        encoding="utf-8",
    )
    assert engine.detect(eml).detected_format == "eml"

    pfx = tmp_path / "cert.pfx"
    pfx_payload = (
        b"\x30\x82\x01\x00\x02\x01\x03\x30\x82\x00\x50"
        b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"
        + b"\x00" * 16
    )
    pfx.write_bytes(pfx_payload)
    res_pfx = engine.detect(pfx)
    assert res_pfx.detected_format == "pfx"
    assert res_pfx.category == FileCategory.CRYPTO
    assert res_pfx.is_encrypted is True


@pytest.mark.unit
def test_detect_ole2_subtypes_and_bmff_containers(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    ole_doc = tmp_path / "legacy.doc"
    ole_doc.write_bytes(
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64 + "WordDocument".encode("utf-16le")
    )
    assert engine.detect(ole_doc).detected_format == "doc"

    ole_enc = tmp_path / "protegido.docx"
    ole_enc.write_bytes(
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64 + "EncryptedPackage".encode("utf-16le")
    )
    res_enc = engine.detect(ole_enc)
    assert res_enc.is_encrypted is True

    mp4 = tmp_path / "video.mp4"
    mp4.write_bytes(struct.pack(">I", 20) + b"ftypisom\x00\x00\x02\x00isom")
    assert engine.detect(mp4).detected_format == "mp4"


@pytest.mark.unit
def test_detect_empty_corrupted_zip_and_unknown_binary(tmp_path: Path) -> None:
    engine = _make_engine(tmp_path)

    empty = tmp_path / "vacio.pdf"
    empty.write_bytes(b"")
    res_empty = engine.detect(empty)
    assert res_empty.is_corrupted is True
    assert res_empty.detected_format == "unknown"

    bad_zip = tmp_path / "corrupto.zip"
    bad_zip.write_bytes(b"PK\x03\x04" + b"\xff" * 20)
    res_bad_zip = engine.detect(bad_zip)
    assert res_bad_zip.detected_format == "zip"
    assert res_bad_zip.is_corrupted is True

    unknown = tmp_path / "misterio.bin"
    unknown.write_bytes(bytes(range(256)))
    res_unknown = engine.detect(unknown)
    assert res_unknown.detected_format == "unknown"
    assert res_unknown.category == FileCategory.UNKNOWN
