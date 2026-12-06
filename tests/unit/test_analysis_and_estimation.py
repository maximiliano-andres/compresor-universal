"""Pruebas unitarias de FileAnalysisEngine y CompressionEstimator (Modos 1, 2 y 3)."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import pytest

from app.analysis.engine import FileAnalysisEngine
from app.analysis.entropy import compute_sampled_entropy
from app.core.config import Settings
from app.core.enums import (
    CompressionMode,
    ConfidenceLevel,
    EstimationMode,
    RiskLevel,
)
from app.core.models import CompressionResult
from app.detection.engine import FileDetectionEngine
from app.estimation.estimator import CompressionEstimator
from app.storage.manager import StorageManager


@pytest.mark.unit
def test_sampled_entropy_distinguishes_repetitive_vs_random(tmp_path: Path) -> None:
    low_file = tmp_path / "repetitivo.txt"
    low_file.write_bytes(b"A" * 50_000)
    high_file = tmp_path / "aleatorio.bin"
    high_file.write_bytes(os.urandom(50_000))

    low_entropy = compute_sampled_entropy(low_file, low_file.stat().st_size)
    high_entropy = compute_sampled_entropy(high_file, high_file.stat().st_size)

    assert low_entropy is not None and low_entropy < 0.1
    assert high_entropy is not None and high_entropy > 7.8


@pytest.mark.unit
def test_analysis_identifies_zip_stored_media_metadata_and_duplicates(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings)

    docx = tmp_path / "contrato.docx"
    duplicate_xml = b"<p>Clausula repetida empresarial</p>" * 400
    with zipfile.ZipFile(docx, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("word/document.xml", duplicate_xml)
        zf.writestr("word/backup_copy.xml", duplicate_xml)
        zf.writestr("word/media/logo.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 4000 + b"IEND")
        zf.writestr("docProps/core.xml", b"<coreProperties/>")

    detected = detector.detect(docx)
    analysis = analyzer.analyze(docx, detected)

    assert analysis.lossless_supported is True
    assert analysis.risk_level == RiskLevel.LOW
    assert analysis.embedded_resources_count == 5
    assert analysis.embedded_images_bytes > 4000
    assert analysis.metadata_bytes > 0
    assert analysis.duplicate_elements_estimate == 1
    assert analysis.structure_summary["stored_bytes"] > 10_000
    assert analysis.recommended_technique == "ooxml_lossless_recompress"


@pytest.mark.unit
def test_analysis_blocks_signed_encrypted_proprietary_and_crypto(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings)

    signed_pdf = tmp_path / "firmado.pdf"
    signed_pdf.write_bytes(
        b"%PDF-1.7\n1 0 obj << /Type /Sig /ByteRange [0 10 20 30] >> endobj\n%%EOF\n"
    )
    a_signed = analyzer.analyze(signed_pdf, detector.detect(signed_pdf))
    assert a_signed.risk_level == RiskLevel.BLOCKED
    assert a_signed.lossless_supported is False
    assert any("firmado" in b.lower() for b in a_signed.blockers)

    dwg = tmp_path / "plano.dwg"
    dwg.write_bytes(b"AC1032" + b"\x00" * 64)
    a_dwg = analyzer.analyze(dwg, detector.detect(dwg))
    assert a_dwg.risk_level == RiskLevel.BLOCKED
    assert a_dwg.lossless_supported is False

    pfx = tmp_path / "llave.pfx"
    pfx.write_bytes(
        b"\x30\x82\x01\x00\x02\x01\x03\x30\x82\x00\x50"
        b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"
        + b"\x00" * 16
    )
    a_pfx = analyzer.analyze(pfx, detector.detect(pfx))
    assert a_pfx.risk_level == RiskLevel.BLOCKED
    assert a_pfx.lossless_supported is False


@pytest.mark.unit
def test_estimator_mode1_fast_honest_and_never_invents_percentages(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings)
    estimator = CompressionEstimator(settings)

    # JSON con indentación -> estimación exacta con confianza HIGH
    pretty_json = tmp_path / "datos.json"
    pretty_json.write_text(
        json.dumps({"items": [{"id": i, "valor": "empresa"} for i in range(50)]}, indent=4),
        encoding="utf-8",
    )
    est_json = estimator.estimate_fast(analyzer.analyze(pretty_json, detector.detect(pretty_json)))
    assert est_json.mode == EstimationMode.FAST
    assert est_json.confidence == ConfidenceLevel.HIGH
    assert est_json.estimated_saved_bytes is not None and est_json.estimated_saved_bytes > 0

    # PDF válido -> Modo 1 no inventa porcentajes, devuelve UNKNOWN y recomienda Modo 2
    pdf = tmp_path / "reporte.pdf"
    pdf.write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
    est_pdf = estimator.estimate_fast(analyzer.analyze(pdf, detector.detect(pdf)))
    assert est_pdf.mode == EstimationMode.FAST
    assert est_pdf.confidence == ConfidenceLevel.UNKNOWN
    assert est_pdf.estimated_size is None


@pytest.mark.unit
def test_estimator_mode2_simulation_reduces_stored_zip_and_keeps_original_intact(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings, storage)
    estimator = CompressionEstimator(settings, storage)

    zpath = tmp_path / "reportes_stored.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("balance.csv", ("cuenta,debe,haber\n100,5000,0\n" * 1000).encode("utf-8"))

    analysis = analyzer.analyze(zpath, detector.detect(zpath))
    estimate = estimator.estimate_simulation(analysis)

    assert estimate.mode == EstimationMode.SIMULATION
    assert estimate.confidence == ConfidenceLevel.HIGH
    assert estimate.estimated_size is not None
    assert estimate.estimated_size < estimate.original_size
    assert estimate.estimated_saved_bytes is not None and estimate.estimated_saved_bytes > 0
    assert estimate.estimated_reduction_pct is not None and estimate.estimated_reduction_pct > 50.0
    # Original intacto y staging limpio
    assert storage.compute_sha256(zpath) == analysis.sha256_original
    assert list(storage.staging_dir.iterdir()) == []


@pytest.mark.unit
def test_estimator_mode2_reports_zero_savings_for_incompressible_zip(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings)
    estimator = CompressionEstimator(settings)

    zpath = tmp_path / "incompresible.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("random.bin", os.urandom(32_768))

    analysis = analyzer.analyze(zpath, detector.detect(zpath))
    estimate = estimator.estimate_simulation(analysis)

    assert estimate.mode == EstimationMode.SIMULATION
    assert estimate.confidence == ConfidenceLevel.HIGH
    assert estimate.estimated_saved_bytes == 0
    assert estimate.estimated_reduction_pct == 0.0


@pytest.mark.unit
def test_estimator_mode3_actual_from_compression_result(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings)
    estimator = CompressionEstimator(settings)

    sample = tmp_path / "doc.json"
    sample.write_text('{\n    "a": 1,\n    "b": 2\n}\n', encoding="utf-8")
    analysis = analyzer.analyze(sample, detector.detect(sample))

    comp_result = CompressionResult(
        success=True,
        output_path=tmp_path / "out.json",
        algorithm="json_safe_minify",
        compression_mode=CompressionMode.LOSSLESS,
        original_size=analysis.detected_file.file_size,
        final_size=13,
        duration_ms=5.0,
    )
    actual = estimator.build_actual_estimate(analysis, comp_result)
    assert actual.mode == EstimationMode.ACTUAL
    assert actual.actual_size == 13
    assert actual.estimated_saved_bytes == comp_result.saved_bytes
    assert actual.confidence == ConfidenceLevel.HIGH
