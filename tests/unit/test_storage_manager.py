"""Pruebas unitarias de StorageManager (aislamiento, hashing y publicación atómica)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import OriginalIntegrityError, StorageError
from app.storage.manager import StorageManager


@pytest.mark.unit
def test_storage_manager_creates_separated_directories(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()

    assert storage.originals_dir.is_dir()
    assert storage.staging_dir.is_dir()
    assert storage.processed_dir.is_dir()
    assert storage.db_dir.is_dir()
    assert storage.reports_dir.is_dir()


@pytest.mark.unit
def test_staging_workspace_cleans_up_even_on_exception(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    created_ws: Path | None = None

    with (
        pytest.raises(RuntimeError, match="simulated failure"),
        storage.staging_workspace("job-001") as ws,
    ):
        created_ws = ws
        (ws / "temp.bin").write_bytes(b"temporary data")
        assert ws.exists()
        raise RuntimeError("simulated failure")

    assert created_ws is not None
    assert not created_ws.exists()


@pytest.mark.unit
def test_cleanup_orphaned_staging_removes_leftover_job_dirs(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()

    orphan = storage.staging_dir / "job_crashed_1234"
    orphan.mkdir()
    (orphan / "partial.tmp").write_bytes(b"abc")

    removed = storage.cleanup_orphaned_staging()
    assert removed == 1
    assert not orphan.exists()


@pytest.mark.unit
def test_publish_processed_atomic_and_preserves_original(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()

    original = storage.originals_dir / "contrato.pdf"
    original.write_bytes(b"contenido original intacto" * 100)
    original_hash = storage.compute_sha256(original)

    with storage.staging_workspace("job-pub") as ws:
        staged = ws / "contrato_opt.pdf"
        staged.write_bytes(b"contenido optimizado")

        published = storage.publish_processed(
            staged_file=staged,
            original_file=original,
            original_sha256_before=original_hash,
        )

    assert published.is_file()
    assert published.parent == storage.processed_dir
    assert published.read_bytes() == b"contenido optimizado"
    assert storage.compute_sha256(original) == original_hash


@pytest.mark.unit
def test_publish_processed_fails_if_original_was_modified(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()

    original = storage.originals_dir / "factura.pdf"
    original.write_bytes(b"original-v1")
    original_hash = storage.compute_sha256(original)

    with storage.staging_workspace("job-tamper") as ws:
        staged = ws / "factura.pdf"
        staged.write_bytes(b"optimizado")

        # Simula alteración indebida del archivo original
        original.write_bytes(b"original-ALTERADO")

        with pytest.raises(OriginalIntegrityError):
            storage.publish_processed(
                staged_file=staged,
                original_file=original,
                original_sha256_before=original_hash,
            )

    assert list(storage.processed_dir.iterdir()) == []


@pytest.mark.unit
def test_publish_rejects_file_outside_staging(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    storage = StorageManager(settings)
    storage.ensure_directories()

    original = storage.originals_dir / "doc.txt"
    original.write_bytes(b"hello")
    original_hash = storage.compute_sha256(original)

    outside = tmp_path / "outside.txt"
    outside.write_bytes(b"evil")

    with pytest.raises(StorageError, match="staging_dir"):
        storage.publish_processed(
            staged_file=outside,
            original_file=original,
            original_sha256_before=original_hash,
        )
