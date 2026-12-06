"""Pruebas de integración de ProcessingQueue (concurrencia, duplicados y recuperación)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.api.service import CompressorService
from app.core.config import Settings
from app.core.enums import BatchStatus, JobStatus
from app.storage.orm import JobORM
from tests.fixtures.generator import (
    create_admin_json,
    create_admin_zip_stored,
    create_finance_pdf,
    create_unoptimized_png,
)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_queue_processes_concurrent_batch_with_spawn_multiprocessing(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, max_workers=2)
    service = CompressorService(settings)

    files = [
        create_finance_pdf(service.storage.originals_dir / "lote_finanzas.pdf"),
        create_unoptimized_png(service.storage.originals_dir / "lote_plano.png"),
        create_admin_zip_stored(service.storage.originals_dir / "lote_admin.zip"),
        create_admin_json(service.storage.originals_dir / "lote_datos.json"),
    ]
    hashes_before = {f: service.storage.compute_sha256(f) for f in files}
    doc_ids = [service.register_file(f)["document_id"] for f in files]

    created = service.queue.create_batch(doc_ids, actor="operador_lote")
    assert created["queued_jobs"] == 4
    assert created["skipped_duplicates"] == 0

    progress = await service.queue.run_batch(created["batch_id"], actor="operador_lote")
    assert progress["status"] == str(BatchStatus.COMPLETED)
    assert progress["progress_pct"] == 100.0
    assert progress["counts"]["completed"] == 4
    assert progress["counts"]["failed"] == 0

    for f, expected_hash in hashes_before.items():
        assert service.storage.compute_sha256(f) == expected_hash
    assert list(service.storage.staging_dir.iterdir()) == []


@pytest.mark.integration
def test_queue_prevents_duplicate_jobs_within_batch(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    service = CompressorService(settings)

    f1 = create_admin_json(service.storage.originals_dir / "doc_a.json")
    f2 = service.storage.originals_dir / "doc_a_copia.json"
    shutil.copy2(f1, f2)

    id1 = service.register_file(f1)["document_id"]
    id2 = service.register_file(f2)["document_id"]

    created = service.queue.create_batch([id1, id2])
    assert created["queued_jobs"] == 1
    assert created["skipped_duplicates"] == 1


@pytest.mark.integration
@pytest.mark.asyncio
async def test_queue_safe_cancellation_stops_pending_jobs(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    service = CompressorService(settings)

    f1 = create_finance_pdf(service.storage.originals_dir / "cancel_1.pdf")
    f2 = create_admin_json(service.storage.originals_dir / "cancel_2.json")
    doc_ids = [service.register_file(f)["document_id"] for f in (f1, f2)]

    created = service.queue.create_batch(doc_ids)
    batch_id = created["batch_id"]

    assert service.queue.cancel_batch(batch_id, actor="supervisor") is True
    progress = await service.queue.run_batch(batch_id, actor="supervisor")

    assert progress["status"] == str(BatchStatus.CANCELLED)
    assert progress["counts"]["cancelled"] == 2
    assert list(service.storage.processed_dir.iterdir()) == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_queue_recovers_interrupted_jobs_and_resumes_cleanly(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, max_workers=1)
    service = CompressorService(settings)

    pdf = create_finance_pdf(service.storage.originals_dir / "interrumpido.pdf")
    doc_id = service.register_file(pdf)["document_id"]
    created = service.queue.create_batch([doc_id])
    batch_id = created["batch_id"]
    job_id = created["job_ids"][0]

    # Simula un crash: job atascado en RUNNING + carpeta temporal huérfana
    orphan = service.storage.staging_dir / "job_crashed_999"
    orphan.mkdir()
    (orphan / "parcial.tmp").write_bytes(b"incompleto")
    with service.db.session_scope() as session:
        job = session.get(JobORM, job_id)
        assert job is not None
        job.status = str(JobStatus.RUNNING)

    recovered = service.queue.recover_interrupted_jobs()
    assert recovered == 1
    assert not orphan.exists()

    progress = await service.queue.run_batch(batch_id)
    assert progress["status"] == str(BatchStatus.COMPLETED)
    assert progress["counts"]["completed"] == 1
    assert progress["jobs"][0]["retry_count"] == 1
