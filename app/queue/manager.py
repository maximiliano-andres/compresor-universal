"""Cola asíncrona de procesamiento masivo con concurrencia controlada y recuperación."""

from __future__ import annotations

import asyncio
import multiprocessing
from collections.abc import Awaitable
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select

from app.audit.engine import AuditEngine
from app.core.config import Settings
from app.core.enums import AuditAction, BatchStatus, JobStatus
from app.core.logging import get_logger
from app.metrics.engine import MetricsEngine
from app.queue.worker import WorkerResult, WorkerTask, execute_worker_task
from app.storage.database import DatabaseManager
from app.storage.manager import StorageManager
from app.storage.orm import BatchORM, DocumentORM, JobORM, ProcessingResultORM

logger = get_logger(__name__)


class ProcessingQueue:
    """Gestiona lotes masivos con multiprocessing (spawn), límites, cancelación y recuperación."""

    def __init__(
        self,
        settings: Settings,
        db: DatabaseManager,
        storage: StorageManager,
        metrics: MetricsEngine | None = None,
        audit: AuditEngine | None = None,
        *,
        use_multiprocessing: bool = True,
    ) -> None:
        self._settings = settings
        self._db = db
        self._storage = storage
        self._metrics = metrics or MetricsEngine(db)
        self._audit = audit or AuditEngine(db)
        self._use_multiprocessing = use_multiprocessing

        self._cancel_events: dict[str, asyncio.Event] = {}
        self._active_tasks: dict[str, asyncio.Task[dict[str, Any]]] = {}
        self._executor: ProcessPoolExecutor | None = None

    def _get_or_create_executor(self) -> ProcessPoolExecutor | None:
        if not self._use_multiprocessing:
            return None
        if self._executor is None:
            mp_ctx = multiprocessing.get_context("spawn")
            self._executor = ProcessPoolExecutor(
                max_workers=self._settings.max_workers,
                mp_context=mp_ctx,
                max_tasks_per_child=50,
            )
        return self._executor

    def shutdown(self) -> None:
        """Cierra ordenadamente el pool persistente de workers."""
        if self._executor is not None:
            self._executor.shutdown(wait=True, cancel_futures=False)
            self._executor = None

    def recover_interrupted_jobs(self) -> int:
        """Recupera trabajos huérfanos tras una interrupción inesperada del proceso.

        Limpia directorios temporales huérfanos y devuelve los jobs atascados en
        ``running``/``validating`` al estado ``pending`` incrementando ``retry_count``.
        """
        self._storage.cleanup_orphaned_staging()
        recovered = 0
        with self._db.session_scope() as session:
            stuck_jobs = (
                session.execute(
                    select(JobORM).where(
                        JobORM.status.in_([str(JobStatus.RUNNING), str(JobStatus.VALIDATING)])
                    )
                )
                .scalars()
                .all()
            )
            for job in stuck_jobs:
                job.status = str(JobStatus.PENDING)
                job.retry_count += 1
                job.started_at = None
                job.error_message = "Recuperado automáticamente tras interrupción."
                recovered += 1

        if recovered:
            logger.info("interrupted_jobs_recovered", count=recovered)
        return recovered

    def create_batch(
        self,
        document_ids: list[str],
        *,
        actor: str = "local_user",
        allow_lossy: bool = False,
        preserve_metadata: bool = True,
        batch_name: str | None = None,
    ) -> dict[str, Any]:
        """Crea un lote en DB previniendo trabajos duplicados por SHA-256 + perfil."""
        profile = f"lossy={int(allow_lossy)}:meta={int(preserve_metadata)}"
        created_jobs: list[str] = []
        skipped_duplicates: list[str] = []

        with self._db.session_scope() as session:
            batch = BatchORM(
                name=batch_name or f"Lote Masivo {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')}",
                created_by=actor,
                status=str(BatchStatus.PENDING),
                total_files=0,
            )
            session.add(batch)
            session.flush()
            batch_id = batch.id

            seen_keys: set[str] = set()
            for doc_id in document_ids:
                doc = session.get(DocumentORM, doc_id)
                if doc is None:
                    raise KeyError(f"Documento no encontrado: {doc_id}")

                idem_key = f"{batch_id}:{doc.sha256_original}:{profile}"
                if idem_key in seen_keys:
                    skipped_duplicates.append(doc_id)
                    continue
                seen_keys.add(idem_key)

                job = JobORM(
                    batch_id=batch_id,
                    document_id=doc_id,
                    idempotency_key=idem_key,
                    status=str(JobStatus.PENDING),
                    allow_lossy=allow_lossy,
                )
                session.add(job)
                session.flush()
                created_jobs.append(job.id)

            batch.total_files = len(created_jobs)

        return {
            "batch_id": batch_id,
            "queued_jobs": len(created_jobs),
            "skipped_duplicates": len(skipped_duplicates),
            "job_ids": created_jobs,
        }

    def start_batch_background(
        self,
        batch_id: str,
        *,
        actor: str = "local_user",
        preserve_metadata: bool = True,
    ) -> asyncio.Task[dict[str, Any]]:
        """Lanza la ejecución asíncrona de un lote en segundo plano."""
        task = asyncio.create_task(
            self.run_batch(batch_id, actor=actor, preserve_metadata=preserve_metadata)
        )
        self._active_tasks[batch_id] = task
        task.add_done_callback(lambda _t: self._active_tasks.pop(batch_id, None))
        return task

    def cancel_batch(self, batch_id: str, *, actor: str = "local_user") -> bool:
        """Solicita cancelación segura del lote: detiene pendientes sin corromper originales."""
        event = self._cancel_events.setdefault(batch_id, asyncio.Event())
        event.set()

        cancelled_count = 0
        with self._db.session_scope() as session:
            batch = session.get(BatchORM, batch_id)
            if batch is None:
                return False

            pending_jobs = (
                session.execute(
                    select(JobORM).where(
                        JobORM.batch_id == batch_id,
                        JobORM.status == str(JobStatus.PENDING),
                    )
                )
                .scalars()
                .all()
            )
            now = datetime.now(UTC)
            for job in pending_jobs:
                job.status = str(JobStatus.CANCELLED)
                job.finished_at = now
                job.error_message = "Cancelado por el usuario."
                cancelled_count += 1

            batch.status = str(BatchStatus.CANCELLED)

        self._audit.log(
            action=AuditAction.CANCEL,
            outcome="cancelled",
            actor=actor,
            metadata={"batch_id": batch_id, "cancelled_pending_jobs": cancelled_count},
        )
        return True

    async def run_batch(
        self,
        batch_id: str,
        *,
        actor: str = "local_user",
        preserve_metadata: bool = True,
    ) -> dict[str, Any]:
        """Ejecuta los jobs pendientes de un lote con concurrencia acotada por ``max_workers``."""
        cancel_event = self._cancel_events.setdefault(batch_id, asyncio.Event())

        with self._db.session_scope() as session:
            batch = session.get(BatchORM, batch_id)
            if batch is None:
                raise KeyError(f"Lote no encontrado: {batch_id}")
            if cancel_event.is_set():
                batch.status = str(BatchStatus.CANCELLED)
                return self.get_batch_progress(batch_id)

            batch.status = str(BatchStatus.RUNNING)
            pending_rows = (
                session.execute(
                    select(JobORM, DocumentORM)
                    .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                    .where(
                        JobORM.batch_id == batch_id,
                        JobORM.status == str(JobStatus.PENDING),
                    )
                )
                .all()
            )
            tasks_to_run = [
                WorkerTask(
                    job_id=job.id,
                    document_id=doc.id,
                    file_path=doc.original_path,
                    settings_dump=self._settings.model_dump(mode="json"),
                    allow_lossy=job.allow_lossy,
                    preserve_metadata=preserve_metadata,
                )
                for job, doc in pending_rows
            ]

        if not tasks_to_run:
            self._finalize_batch_status(batch_id, cancel_event.is_set())
            return self.get_batch_progress(batch_id)

        semaphore = asyncio.Semaphore(self._settings.max_workers)
        loop = asyncio.get_running_loop()
        executor = self._get_or_create_executor()

        async def _run_one(wtask: WorkerTask) -> None:
            async with semaphore:
                if cancel_event.is_set():
                    self._mark_job_cancelled(wtask.job_id)
                    return

                self._mark_job_running(wtask.job_id)
                try:
                    awaitable: Awaitable[WorkerResult]
                    if executor is not None:
                        awaitable = loop.run_in_executor(executor, execute_worker_task, wtask)
                    else:
                        awaitable = asyncio.to_thread(execute_worker_task, wtask)

                    wresult = await asyncio.wait_for(
                        awaitable, timeout=float(self._settings.job_timeout_seconds)
                    )
                    self._persist_worker_result(wresult, actor=actor)
                except TimeoutError:
                    self._mark_job_failed(
                        wtask.job_id,
                        wtask.document_id,
                        wtask.file_path,
                        f"Timeout de procesamiento ({self._settings.job_timeout_seconds}s).",
                        actor=actor,
                    )
                except Exception as exc:
                    self._mark_job_failed(
                        wtask.job_id,
                        wtask.document_id,
                        wtask.file_path,
                        f"Error inesperado en worker: {exc}",
                        actor=actor,
                    )

        await asyncio.gather(*(_run_one(t) for t in tasks_to_run))

        self._finalize_batch_status(batch_id, cancel_event.is_set())
        return self.get_batch_progress(batch_id)

    def get_batch_progress(self, batch_id: str) -> dict[str, Any]:
        """Devuelve el estado agregado y detalle por job de un lote."""
        with self._db.session_scope() as session:
            batch = session.get(BatchORM, batch_id)
            if batch is None:
                raise KeyError(f"Lote no encontrado: {batch_id}")

            rows = (
                session.execute(
                    select(JobORM, DocumentORM)
                    .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                    .where(JobORM.batch_id == batch_id)
                )
                .all()
            )
            counts: dict[str, int] = {
                "pending": 0,
                "running": 0,
                "completed": 0,
                "skipped": 0,
                "failed": 0,
                "cancelled": 0,
            }
            jobs_detail: list[dict[str, Any]] = []
            for job, doc in rows:
                counts[job.status] = counts.get(job.status, 0) + 1
                job_warnings: list[str] = []
                if job.result is not None and isinstance(job.result.validation_report_json, dict):
                    raw_w = job.result.validation_report_json.get("warnings", [])
                    if isinstance(raw_w, list):
                        job_warnings = [str(w) for w in raw_w]
                jobs_detail.append(
                    {
                        "job_id": job.id,
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "status": job.status,
                        "technique": job.technique,
                        "retry_count": job.retry_count,
                        "warnings": job_warnings,
                        "error": job.error_message,
                    }
                )

            total = len(rows)
            finished = (
                counts["completed"] + counts["skipped"] + counts["failed"] + counts["cancelled"]
            )
            progress_pct = round((finished / total) * 100.0, 1) if total > 0 else 100.0

            return {
                "batch_id": batch.id,
                "name": batch.name,
                "status": batch.status,
                "total_files": total,
                "finished_files": finished,
                "progress_pct": progress_pct,
                "counts": counts,
                "jobs": jobs_detail,
            }

    def _mark_job_running(self, job_id: str) -> None:
        with self._db.session_scope() as session:
            job = session.get(JobORM, job_id)
            if job is not None:
                job.status = str(JobStatus.RUNNING)
                job.started_at = datetime.now(UTC)

    def _mark_job_cancelled(self, job_id: str) -> None:
        with self._db.session_scope() as session:
            job = session.get(JobORM, job_id)
            if job is not None and job.status == str(JobStatus.PENDING):
                job.status = str(JobStatus.CANCELLED)
                job.finished_at = datetime.now(UTC)
                job.error_message = "Cancelado antes de iniciar."

    def _mark_job_failed(
        self,
        job_id: str,
        document_id: str,
        file_path: str,
        error_msg: str,
        *,
        actor: str,
    ) -> None:
        with self._db.session_scope() as session:
            job = session.get(JobORM, job_id)
            if job is not None:
                job.status = str(JobStatus.FAILED)
                job.finished_at = datetime.now(UTC)
                job.error_message = error_msg
        self._audit.log(
            action=AuditAction.ERROR,
            outcome="failed",
            actor=actor,
            document_id=document_id,
            job_id=job_id,
            file_path=file_path,
            errors=(error_msg,),
        )
        logger.error(
            "queue_job_failed",
            module_folder="app/queue",
            job_id=job_id,
            document_id=document_id,
            file_path=file_path,
            error=error_msg,
        )

    def _persist_worker_result(self, res: WorkerResult, *, actor: str) -> None:
        if res.status == "published":
            job_status = JobStatus.COMPLETED
            audit_action = AuditAction.PUBLISH
        elif res.status == "skipped_already_optimal":
            job_status = JobStatus.SKIPPED
            audit_action = AuditAction.SKIP
        elif res.status == "rejected_validation":
            job_status = JobStatus.FAILED
            audit_action = AuditAction.REJECT
        else:
            job_status = JobStatus.FAILED
            audit_action = AuditAction.ERROR

        with self._db.session_scope() as session:
            job = session.get(JobORM, res.job_id)
            if job is not None:
                job.status = str(job_status)
                job.technique = res.algorithm
                job.finished_at = datetime.now(UTC)
                job.error_message = res.error

            session.add(
                ProcessingResultORM(
                    job_id=res.job_id,
                    output_path=res.published_path,
                    final_size=res.final_size,
                    saved_bytes=res.saved_bytes,
                    reduction_pct=res.reduction_pct,
                    sha256_output=res.sha256_output,
                    validation_passed=res.validation_passed,
                    validation_report_json=res.validation_report,
                )
            )

        self._metrics.record_job_metrics(
            job_id=res.job_id,
            duration_ms=res.duration_ms,
            original_size_bytes=res.original_size,
            algorithm=res.algorithm,
            detected_format=res.detected_format,
            cpu_percent_avg=res.cpu_percent,
            ram_peak_mb=res.ram_peak_mb,
        )
        self._audit.log(
            action=audit_action,
            outcome=res.status,
            actor=actor,
            document_id=res.document_id,
            job_id=res.job_id,
            detected_format=res.detected_format,
            technique=res.algorithm,
            hash_before=res.sha256_original,
            hash_after=res.sha256_output,
            warnings=res.warnings,
            errors=(res.error,) if res.error else (),
        )

    def _finalize_batch_status(self, batch_id: str, was_cancelled: bool) -> None:
        with self._db.session_scope() as session:
            batch = session.get(BatchORM, batch_id)
            if batch is None:
                return
            jobs = (
                session.execute(select(JobORM).where(JobORM.batch_id == batch_id)).scalars().all()
            )
            completed = sum(
                1 for j in jobs if j.status in {str(JobStatus.COMPLETED), str(JobStatus.SKIPPED)}
            )
            failed = sum(1 for j in jobs if j.status == str(JobStatus.FAILED))
            batch.completed_files = completed
            batch.failed_files = failed

            if was_cancelled:
                batch.status = str(BatchStatus.CANCELLED)
            elif failed == 0:
                batch.status = str(BatchStatus.COMPLETED)
            elif completed > 0:
                batch.status = str(BatchStatus.COMPLETED_WITH_ERRORS)
            else:
                batch.status = str(BatchStatus.FAILED)
