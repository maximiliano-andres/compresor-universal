"""Pruebas unitarias de persistencia SQLAlchemy (SQLite WAL, relaciones y auditoría)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.storage.database import DatabaseManager
from app.storage.orm import (
    AnalysisORM,
    AuditLogORM,
    BatchORM,
    DocumentORM,
    EstimateORM,
    JobORM,
    MetricsRecordORM,
    ProcessingResultORM,
)


@pytest.mark.unit
def test_sqlite_wal_and_foreign_keys_enabled(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    db = DatabaseManager(settings)
    db.create_all()

    with db.session_scope() as session:
        journal_mode = session.execute(text("PRAGMA journal_mode;")).scalar_one()
        foreign_keys = session.execute(text("PRAGMA foreign_keys;")).scalar_one()
        assert str(journal_mode).lower() == "wal"
        assert foreign_keys == 1

    db.dispose()


@pytest.mark.unit
def test_full_orm_relational_roundtrip(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    db = DatabaseManager(settings)
    db.create_all()

    with db.session_scope() as session:
        batch = BatchORM(name="Lote Finanzas Q4", created_by="auditor", total_files=1)
        doc = DocumentORM(
            original_path="/tmp/balance.xlsx",
            filename="balance.xlsx",
            original_size=102400,
            sha256_original="a" * 64,
            declared_ext=".xlsx",
            detected_format="xlsx",
            mime_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            support_status="supported_lossless",
        )
        session.add_all([batch, doc])
        session.flush()

        analysis = AnalysisORM(
            document_id=doc.id,
            entropy_score=4.2,
            lossless_supported=True,
            risk_level="low",
            structure_json={"sheets": 3},
            blockers_json=[],
        )
        estimate = EstimateORM(
            document_id=doc.id,
            mode="fast",
            estimated_size=80000,
            saved_bytes=22400,
            reduction_pct=21.88,
            technique="ooxml_recompress",
            risk_level="low",
            confidence="medium",
        )
        job = JobORM(
            batch_id=batch.id,
            document_id=doc.id,
            idempotency_key=f"{batch.id}:{'a' * 64}:lossless",
            status="completed",
            technique="ooxml_recompress",
        )
        session.add_all([analysis, estimate, job])
        session.flush()

        result = ProcessingResultORM(
            job_id=job.id,
            output_path="/tmp/processed/balance.xlsx",
            final_size=81000,
            saved_bytes=21400,
            reduction_pct=20.9,
            sha256_output="b" * 64,
            validation_passed=True,
            validation_report_json={"crc32": "ok"},
        )
        metrics = MetricsRecordORM(
            job_id=job.id,
            duration_ms=45.2,
            cpu_percent_avg=18.5,
            ram_peak_mb=42.1,
            throughput_mb_s=2.2,
            algorithm="deflate-9",
            detected_format="xlsx",
        )
        audit = AuditLogORM(
            actor="auditor",
            document_id=doc.id,
            job_id=job.id,
            file_path="/tmp/balance.xlsx",
            detected_format="xlsx",
            action="publish",
            technique="ooxml_recompress",
            outcome="success",
            hash_before="a" * 64,
            hash_after="b" * 64,
        )
        session.add_all([result, metrics, audit])

    with db.session_scope() as session:
        stored_job = session.execute(select(JobORM)).scalar_one()
        assert stored_job.result is not None
        assert stored_job.result.validation_passed is True
        assert stored_job.metrics is not None
        assert stored_job.metrics.detected_format == "xlsx"
        logs = session.execute(select(AuditLogORM)).scalars().all()
        assert len(logs) == 1
        assert logs[0].action == "publish"

    db.dispose()


@pytest.mark.unit
def test_duplicate_idempotency_key_is_rejected(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    db = DatabaseManager(settings)
    db.create_all()

    with db.session_scope() as session:
        doc = DocumentORM(
            original_path="/tmp/a.pdf",
            filename="a.pdf",
            original_size=100,
            sha256_original="c" * 64,
            declared_ext=".pdf",
            detected_format="pdf",
            mime_type="application/pdf",
        )
        session.add(doc)
        session.flush()
        doc_id = doc.id
        session.add(JobORM(document_id=doc_id, idempotency_key="dup-key-1"))

    with pytest.raises(IntegrityError), db.session_scope() as session:
        session.add(JobORM(document_id=doc_id, idempotency_key="dup-key-1"))

    db.dispose()
