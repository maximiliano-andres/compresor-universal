"""Pruebas unitarias e integración para formatos avanzados (Fase 8)."""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from app.core.enums import SupportStatus
from app.integrity.pipeline import DocumentPipeline


def _create_synthetic_glb(path: Path) -> Path:
    """Genera un archivo GLB v2 válido con JSON indentado y chunk BIN binario."""
    gltf_json = json.dumps(
        {
            "asset": {"version": "2.0", "generator": "synthetic-test"},
            "scenes": [{"nodes": [0]}],
            "nodes": [{"name": "Estructura_Edificio", "mesh": 0}],
            "buffers": [{"byteLength": 16}],
        },
        indent=4,
    ).encode("utf-8")
    pad = (4 - (len(gltf_json) % 4)) % 4
    json_chunk = gltf_json + (b" " * pad)
    bin_payload = b"\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b\x0c\x0d\x0e\x0f\x10"

    total_len = 12 + 8 + len(json_chunk) + 8 + len(bin_payload)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    json_hdr = struct.pack("<II", len(json_chunk), 0x4E4F534A)
    bin_hdr = struct.pack("<II", len(bin_payload), 0x004E4942)
    path.write_bytes(header + json_hdr + json_chunk + bin_hdr + bin_payload)
    return path


@pytest.mark.unit
def test_open_cad_bim_and_3d_pipeline_lossless_validation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    # 1. GLB v2
    glb = _create_synthetic_glb(pipeline.storage.originals_dir / "modelo.glb")
    out_glb = pipeline.process_file(glb)
    assert out_glb.status == "published"
    assert out_glb.validation is not None and out_glb.validation.passed is True
    assert out_glb.published_path is not None
    assert out_glb.published_path.stat().st_size < glb.stat().st_size

    # 2. GLTF JSON
    gltf = pipeline.storage.originals_dir / "escena.gltf"
    gltf.write_text(
        json.dumps({"asset": {"version": "2.0"}, "scenes": [{"nodes": [0]}]}, indent=4),
        encoding="utf-8",
    )
    out_gltf = pipeline.process_file(gltf)
    assert out_gltf.status == "published"
    assert out_gltf.validation is not None and out_gltf.validation.passed is True

    # 3. DXF ASCII con espacios al final y CRLF
    dxf = pipeline.storage.originals_dir / "plano_arq.dxf"
    dxf.write_bytes(
        b"0   \r\nSECTION   \r\n2   \r\nHEADER   \r\n0   \r\nENDSEC   \r\n0   \r\nEOF   \r\n"
    )
    out_dxf = pipeline.process_file(dxf)
    assert out_dxf.status == "published"
    assert out_dxf.validation is not None and out_dxf.validation.passed is True

    # 4. IFC BIM con líneas vacías y espacios redundantes
    ifc = pipeline.storage.originals_dir / "torre.ifc"
    ifc.write_text(
        "ISO-10303-21;   \n\n  HEADER;  \n  FILE_SCHEMA(('IFC4'));  \n\n  ENDSEC;  \n"
        "END-ISO-10303-21;   \n",
        encoding="utf-8",
    )
    out_ifc = pipeline.process_file(ifc)
    assert out_ifc.status == "published"
    assert out_ifc.validation is not None and out_ifc.validation.passed is True


@pytest.mark.unit
def test_proprietary_cad_email_and_crypto_are_explicitly_blocked(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    dwg = pipeline.storage.originals_dir / "plano.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 32)
    res_dwg = pipeline.process_file(dwg)
    assert res_dwg.status == "blocked"
    assert res_dwg.analysis.support_status == SupportStatus.PROPRIETARY_READONLY

    pst = pipeline.storage.originals_dir / "buzon.pst"
    pst.write_bytes(b"!BDN" + b"\x00" * 64)
    res_pst = pipeline.process_file(pst)
    assert res_pst.status == "blocked"
    assert res_pst.analysis.support_status == SupportStatus.PROPRIETARY_READONLY

    pfx = pipeline.storage.originals_dir / "certificado.pfx"
    pfx.write_bytes(
        b"\x30\x82\x01\x00\x02\x01\x03\x30\x82\x00\x50"
        b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"
        + b"\x00" * 16
    )
    res_pfx = pipeline.process_file(pfx)
    assert res_pfx.status == "blocked"
    assert res_pfx.analysis.support_status == SupportStatus.CRYPTO_PROTECTED


@pytest.mark.unit
def test_audio_degrades_gracefully_without_ffmpeg_and_wav_is_passthrough(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    flac = pipeline.storage.originals_dir / "grabacion.flac"
    flac.write_bytes(b"fLaC" + b"\x00" * 128)
    res_flac = pipeline.process_file(flac)
    assert res_flac.status == "failed"
    assert res_flac.error is not None and "ffmpeg" in res_flac.error.lower()

    wav = pipeline.storage.originals_dir / "voz.wav"
    wav.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32)
    res_wav = pipeline.process_file(wav)
    assert res_wav.status == "skipped_already_optimal"


@pytest.mark.unit
def test_formats_api_exposes_complete_compatibility_matrix(tmp_path: Path) -> None:
    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    res = client.get("/api/formats")
    assert res.status_code == 200
    payload = res.json()
    assert payload["total_formats"] >= 50
    by_id = {item["format_id"]: item for item in payload["formats"]}
    assert by_id["pdf"]["adapter_registered"] is True
    assert by_id["glb"]["adapter_registered"] is True
    assert by_id["dwg"]["support_status"] == "proprietary_readonly"
    assert by_id["pfx"]["support_status"] == "crypto_protected"
