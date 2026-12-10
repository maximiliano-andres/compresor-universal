"""Pruebas unitarias de CompressionEngine y adaptadores Lossless (Fase 4)."""

from __future__ import annotations

import gzip
import os
import zipfile
from pathlib import Path

import pytest
import zstandard as zstd
from PIL import Image

from app.analysis.engine import FileAnalysisEngine
from app.compression.engine import CompressionEngine
from app.core.config import Settings
from app.core.enums import CompressionMode, ConfidenceLevel
from app.detection.engine import FileDetectionEngine
from app.estimation.estimator import CompressionEstimator
from app.storage.manager import StorageManager
from tests.fixtures.generator import (
    create_admin_json,
    create_admin_pptx,
    create_admin_zip_stored,
    create_architecture_tiff,
    create_finance_pdf,
    create_finance_xlsx,
    create_hr_docx,
    create_unoptimized_png,
)


def _setup_pipeline(
    tmp_path: Path,
) -> tuple[StorageManager, FileDetectionEngine, FileAnalysisEngine, CompressionEngine]:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()
    detector = FileDetectionEngine(settings)
    analyzer = FileAnalysisEngine(settings, storage)
    compressor = CompressionEngine(settings, storage)
    return storage, detector, analyzer, compressor


@pytest.mark.unit
def test_pdf_lossless_compression_reduces_size_and_preserves_original(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)
    pdf_path = create_finance_pdf(tmp_path / "factura_finanzas.pdf")
    analysis = analyzer.analyze(pdf_path, detector.detect(pdf_path))

    with storage.staging_workspace("pdf-test") as ws:
        out_path = ws / "factura_finanzas.pdf"
        result = compressor.compress(analysis=analysis, output_path=out_path)

        assert result.success is True
        assert result.compression_mode == CompressionMode.LOSSLESS
        assert result.output_path is not None and result.output_path.is_file()
        assert result.final_size < result.original_size
        assert result.saved_bytes > 0
        assert storage.compute_sha256(pdf_path) == analysis.sha256_original


@pytest.mark.unit
def test_office_docx_xlsx_pptx_lossless_compression(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    docx_path = create_hr_docx(tmp_path / "contrato_rrhh.docx", tmp_path)
    xlsx_path = create_finance_xlsx(tmp_path / "balance_finanzas.xlsx")
    pptx_path = create_admin_pptx(tmp_path / "informe_admin.pptx", tmp_path)

    for doc_path in (docx_path, xlsx_path, pptx_path):
        analysis = analyzer.analyze(doc_path, detector.detect(doc_path))
        with storage.staging_workspace(doc_path.stem) as ws:
            out_path = ws / doc_path.name
            result = compressor.compress(analysis=analysis, output_path=out_path)

            assert result.success is True
            assert result.compression_mode in {
                CompressionMode.LOSSLESS,
                CompressionMode.PASSTHROUGH,
            }
            assert storage.compute_sha256(doc_path) == analysis.sha256_original
            # DOCX y PPTX contienen PNG sin optimizar -> deben reducirse notablemente
            if doc_path.suffix in {".docx", ".pptx"}:
                assert result.saved_bytes > 0
                assert result.output_path is not None


@pytest.mark.unit
def test_png_and_tiff_lossless_preserve_exact_pixels(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    png_path = create_unoptimized_png(tmp_path / "plano_arq.png")
    tiff_path = create_architecture_tiff(tmp_path / "planos_multi.tiff")

    for img_path in (png_path, tiff_path):
        analysis = analyzer.analyze(img_path, detector.detect(img_path))
        with storage.staging_workspace(img_path.stem) as ws:
            out_path = ws / img_path.name
            result = compressor.compress(analysis=analysis, output_path=out_path)

            assert result.success is True
            assert result.compression_mode == CompressionMode.LOSSLESS
            assert result.output_path is not None
            assert result.saved_bytes > 0

            # Verificación exacta píxel a píxel (en el espacio de color original)
            with Image.open(img_path) as orig_img, Image.open(result.output_path) as opt_img:
                assert orig_img.size == opt_img.size
                assert orig_img.tobytes() == opt_img.convert(orig_img.mode).tobytes()


@pytest.mark.unit
def test_jpeg_lossless_mozjpeg_and_explicit_lossy_opt_in(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    jpg_path = tmp_path / "foto.jpg"
    img = Image.new("RGB", (300, 300))
    px = img.load()
    assert px is not None
    for y in range(300):
        for x in range(300):
            px[x, y] = (x % 256, y % 256, (x + y) % 256)
    img.save(jpg_path, format="JPEG", quality=95)

    analysis = analyzer.analyze(jpg_path, detector.detect(jpg_path))
    with storage.staging_workspace("jpg-lossless") as ws:
        out_ll = ws / "out_lossless.jpg"
        res_default = compressor.compress(analysis=analysis, output_path=out_ll)
        assert res_default.success is True
        assert res_default.compression_mode == CompressionMode.LOSSLESS
        assert res_default.algorithm == "jpeg_mozjpeg_lossless_huffman"
        assert res_default.output_path is not None
        assert res_default.saved_bytes > 0
        # 100% idéntico píxel a píxel
        with Image.open(jpg_path) as orig_i, Image.open(res_default.output_path) as opt_i:
            assert orig_i.tobytes() == opt_i.tobytes()

    with storage.staging_workspace("jpg-lossy") as ws:
        res_lossy = compressor.compress(
            analysis=analysis, output_path=ws / "out_lossy.jpg", allow_lossy=True
        )
        assert res_lossy.success is True
        assert res_lossy.compression_mode == CompressionMode.LOSSY
        assert res_lossy.saved_bytes > 0


@pytest.mark.unit
def test_webp_lossy_passthrough_in_lossless_mode_and_optimizes_when_lossy_authorized(
    tmp_path: Path,
) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    webp_path = tmp_path / "foto_web.webp"
    img = Image.new("RGB", (300, 300))
    px = img.load()
    assert px is not None
    for y in range(300):
        for x in range(300):
            px[x, y] = ((x * 3) % 256, (y * 5) % 256, (x ^ y) % 256)
    img.save(webp_path, format="WEBP", lossless=False, quality=98)

    analysis = analyzer.analyze(webp_path, detector.detect(webp_path))
    with storage.staging_workspace("webp-ll") as ws:
        res_ll = compressor.compress(analysis=analysis, output_path=ws / "out.webp")
        assert res_ll.success is True
        assert res_ll.compression_mode == CompressionMode.PASSTHROUGH
        assert res_ll.saved_bytes == 0
        assert any("lossy" in w.lower() for w in res_ll.warnings)

    with storage.staging_workspace("webp-lossy") as ws:
        res_lossy = compressor.compress(
            analysis=analysis, output_path=ws / "out_lossy.webp", allow_lossy=True
        )
        assert res_lossy.success is True
        assert res_lossy.compression_mode == CompressionMode.LOSSY
        assert res_lossy.saved_bytes > 0


@pytest.mark.unit
def test_archives_and_structured_json_xml_lossless(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    zip_path = create_admin_zip_stored(tmp_path / "admin.zip")
    json_path = create_admin_json(tmp_path / "admin.json")

    gz_path = tmp_path / "fast.gz"
    gz_path.write_bytes(gzip.compress(b"registro repetido empresarial\n" * 2000, compresslevel=1))

    zst_path = tmp_path / "fast.zst"
    zst_path.write_bytes(
        zstd.ZstdCompressor(level=1).compress(b"registro repetido empresarial\n" * 2000)
    )

    for file_path in (zip_path, json_path, gz_path, zst_path):
        analysis = analyzer.analyze(file_path, detector.detect(file_path))
        with storage.staging_workspace(file_path.stem) as ws:
            out_path = ws / file_path.name
            result = compressor.compress(analysis=analysis, output_path=out_path)
            assert result.success is True
            assert result.saved_bytes > 0
            assert storage.compute_sha256(file_path) == analysis.sha256_original


@pytest.mark.unit
def test_anti_inflation_discards_larger_output_and_reports_zero_savings(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)

    zpath = tmp_path / "random_already_optimal.zip"
    with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("rnd.bin", os.urandom(16_384))

    analysis = analyzer.analyze(zpath, detector.detect(zpath))
    with storage.staging_workspace("no-inflate") as ws:
        out_path = ws / "out.zip"
        result = compressor.compress(analysis=analysis, output_path=out_path)
        assert result.success is True
        assert result.compression_mode == CompressionMode.PASSTHROUGH
        assert result.output_path is None
        assert result.saved_bytes == 0
        assert not out_path.exists()


@pytest.mark.unit
def test_estimator_mode2_integrates_with_compression_engine_for_pdf(tmp_path: Path) -> None:
    storage, detector, analyzer, compressor = _setup_pipeline(tmp_path)
    estimator = CompressionEstimator(Settings(data_dir=tmp_path), storage)

    pdf_path = create_finance_pdf(tmp_path / "sim_finanzas.pdf")
    analysis = analyzer.analyze(pdf_path, detector.detect(pdf_path))
    estimate = estimator.estimate_simulation(
        analysis, simulator_fn=compressor.make_simulator_callback
    )

    assert estimate.confidence == ConfidenceLevel.HIGH
    assert estimate.estimated_saved_bytes is not None and estimate.estimated_saved_bytes > 0
    assert storage.compute_sha256(pdf_path) == analysis.sha256_original
