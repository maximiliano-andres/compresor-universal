"""Pruebas de integración del IntegrityValidator y DocumentPipeline (Fase 5)."""

from __future__ import annotations

import gzip
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from app.compression.base import BaseCompressorAdapter
from app.compression.engine import CompressionEngine
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.core.models import CompressionRequest, CompressionResult
from app.integrity.pipeline import DocumentPipeline
from app.integrity.validator import IntegrityValidator
from app.storage.manager import StorageManager
from tests.fixtures.generator import (
    create_admin_json,
    create_admin_pptx,
    create_admin_zip_stored,
    create_architecture_tiff,
    create_finance_pdf,
    create_hr_docx,
    create_unoptimized_png,
)


class _CorruptingPdfAdapter(BaseCompressorAdapter):
    """Adaptador defectuoso simulado que produce un PDF truncado más pequeño."""

    @property
    def name(self) -> str:
        return "corrupting_pdf_mock"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"pdf"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        request.output_path.write_bytes(b"%PDF-1.7\nCORRUPTED_TRUNCATED")
        return CompressionResult(
            success=True,
            output_path=request.output_path,
            algorithm="corrupting_mock",
            compression_mode=CompressionMode.LOSSLESS,
            original_size=request.analysis.detected_file.file_size,
            final_size=request.output_path.stat().st_size,
            duration_ms=1.0,
        )


@pytest.mark.integration
def test_pipeline_end_to_end_publishes_validated_enterprise_documents(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    docs = [
        create_finance_pdf(pipeline.storage.originals_dir / "finanzas.pdf"),
        create_hr_docx(pipeline.storage.originals_dir / "rrhh.docx", tmp_path),
        create_admin_pptx(pipeline.storage.originals_dir / "admin.pptx", tmp_path),
        create_unoptimized_png(pipeline.storage.originals_dir / "plano.png"),
        create_architecture_tiff(pipeline.storage.originals_dir / "planos.tiff"),
        create_admin_zip_stored(pipeline.storage.originals_dir / "lote.zip"),
        create_admin_json(pipeline.storage.originals_dir / "config.json"),
    ]
    gz_doc = pipeline.storage.originals_dir / "log.gz"
    gz_doc.write_bytes(gzip.compress(b"evento financiero\n" * 1000, compresslevel=1))
    docs.append(gz_doc)

    for doc in docs:
        original_hash = pipeline.storage.compute_sha256(doc)
        outcome = pipeline.process_file(doc)

        assert outcome.status == "published", f"Falló {doc.name}: {outcome.error}"
        assert outcome.validation is not None and outcome.validation.passed is True
        assert outcome.validation.original_intact is True
        assert outcome.published_path is not None and outcome.published_path.is_file()
        assert outcome.published_path.stat().st_size < doc.stat().st_size
        # Original intacto y staging limpio
        assert pipeline.storage.compute_sha256(doc) == original_hash

    assert list(pipeline.storage.staging_dir.iterdir()) == []


@pytest.mark.integration
def test_pipeline_never_publishes_when_validation_fails(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()
    corrupt_engine = CompressionEngine(settings, storage, adapters=[_CorruptingPdfAdapter()])
    pipeline = DocumentPipeline(settings, storage=storage, compressor=corrupt_engine)

    pdf = create_finance_pdf(storage.originals_dir / "critico.pdf")
    original_hash = storage.compute_sha256(pdf)

    outcome = pipeline.process_file(pdf)

    assert outcome.status == "rejected_validation"
    assert outcome.published_path is None
    assert outcome.validation is not None and outcome.validation.passed is False
    assert list(storage.processed_dir.iterdir()) == []
    assert list(storage.staging_dir.iterdir()) == []
    assert storage.compute_sha256(pdf) == original_hash


@pytest.mark.integration
def test_validator_rejects_pixel_change_in_lossless_png(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)
    validator = IntegrityValidator(settings, pipeline.storage)

    orig_png = create_unoptimized_png(tmp_path / "orig.png", width=64, height=64)
    altered_png = tmp_path / "altered.png"
    with Image.open(orig_png) as img:
        altered = img.copy()
        altered.putpixel((0, 0), (255, 0, 0))
        altered.save(altered_png, format="PNG")

    analysis = pipeline.analyzer.analyze(orig_png, pipeline.detector.detect(orig_png))
    res = validator.validate(
        original_path=orig_png,
        processed_path=altered_png,
        analysis=analysis,
        compression_mode=CompressionMode.LOSSLESS,
    )
    assert res.passed is False
    assert any("píxeles" in r.lower() for r in res.failure_reasons)


@pytest.mark.integration
def test_validator_rejects_semantic_json_and_zip_and_xlsm_vba_tampering(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)
    validator = IntegrityValidator(settings, pipeline.storage)

    # 1. JSON con valor alterado
    orig_json = tmp_path / "orig.json"
    orig_json.write_text('{"saldo": 1000}', encoding="utf-8")
    bad_json = tmp_path / "bad.json"
    bad_json.write_text('{"saldo": 9999}', encoding="utf-8")
    a_json = pipeline.analyzer.analyze(orig_json, pipeline.detector.detect(orig_json))
    r_json = validator.validate(original_path=orig_json, processed_path=bad_json, analysis=a_json)
    assert r_json.passed is False

    # 2. ZIP con contenido alterado
    orig_zip = tmp_path / "orig.zip"
    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(orig_zip, "w") as zf:
        zf.writestr("a.txt", b"original")
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("a.txt", b"alterado")
    a_zip = pipeline.analyzer.analyze(orig_zip, pipeline.detector.detect(orig_zip))
    r_zip = validator.validate(original_path=orig_zip, processed_path=bad_zip, analysis=a_zip)
    assert r_zip.passed is False

    # 3. XLSM con vbaProject.bin alterado
    orig_xlsm = tmp_path / "orig.xlsm"
    bad_xlsm = tmp_path / "bad.xlsm"
    with zipfile.ZipFile(orig_xlsm, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("xl/workbook.xml", b"<workbook/>")
        zf.writestr("xl/vbaProject.bin", b"VBA-ORIGINAL")
    with zipfile.ZipFile(bad_xlsm, "w") as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("xl/workbook.xml", b"<workbook/>")
        zf.writestr("xl/vbaProject.bin", b"VBA-MODIFICADO")
    a_xlsm = pipeline.analyzer.analyze(orig_xlsm, pipeline.detector.detect(orig_xlsm))
    r_xlsm = validator.validate(original_path=orig_xlsm, processed_path=bad_xlsm, analysis=a_xlsm)
    assert r_xlsm.passed is False
    assert any("vba" in r.lower() for r in r_xlsm.failure_reasons)
