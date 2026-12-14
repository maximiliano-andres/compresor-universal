"""Servicio de aplicación que coordina pipeline, persistencia, métricas y auditoría."""

from __future__ import annotations

import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import aliased

from app.audit.engine import AuditEngine
from app.auth.service import AuthService
from app.core import json_fast
from app.core.config import Settings
from app.core.enums import AuditAction, BatchStatus, JobStatus
from app.core.models import CompressionEstimate, FileAnalysis
from app.integrity.pipeline import DocumentPipeline
from app.metrics.engine import MetricsEngine
from app.queue.manager import ProcessingQueue
from app.storage.cloud.manager import CloudStorageManager
from app.storage.database import DatabaseManager
from app.storage.manager import StorageManager
from app.storage.orm import (
    AnalysisORM,
    AuditLogORM,
    BatchORM,
    DocumentORM,
    EstimateORM,
    JobORM,
    ProcessingResultORM,
)

_SAFE_PREFIX_RE = re.compile(r"[^A-Za-z0-9._\- ]+")


def sanitize_filename_prefix(prefix: str | None) -> str:
    """Limpia un prefijo opcional de nombre de archivo evitando Path Traversal."""
    if not prefix:
        return ""
    cleaned = prefix.replace("..", "").replace("/", "").replace("\\", "").strip()
    cleaned = _SAFE_PREFIX_RE.sub("", cleaned).strip(" .")
    return cleaned[:40]


def apply_filename_prefix(filename: str, prefix: str | None) -> str:
    """Antepone un prefijo seguro al nombre base del archivo (sin alterar su extensión)."""
    safe_name = Path(filename).name
    safe_prefix = sanitize_filename_prefix(prefix)
    if not safe_prefix:
        return safe_name
    sep = "" if safe_prefix.endswith(("_", "-", " ")) else "_"
    return f"{safe_prefix}{sep}{safe_name}"


class CompressorService:
    """Fachada transaccional usada por la API REST y futuros workers."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.storage = StorageManager(settings)
        self.storage.ensure_directories()
        self.storage.cleanup_orphaned_staging()

        self.db = DatabaseManager(settings)
        self.db.create_all()

        self.pipeline = DocumentPipeline(settings, storage=self.storage)
        self.metrics = MetricsEngine(self.db)
        self.audit = AuditEngine(self.db)
        self.auth = AuthService(settings, audit=self.audit)
        self.cloud = CloudStorageManager(settings, audit=self.audit)
        self.queue = ProcessingQueue(
            settings,
            self.db,
            self.storage,
            metrics=self.metrics,
            audit=self.audit,
        )
        self.queue.recover_interrupted_jobs()
        self._storage_stats_cache: tuple[float, dict[str, Any]] | None = None

    def register_file(self, file_path: Path, *, actor: str = "local_user") -> dict[str, Any]:
        """Detecta, analiza y calcula estimación rápida (Modo 1) registrando en DB y auditoría."""
        detected = self.pipeline.detector.detect(file_path)
        analysis = self.pipeline.analyzer.analyze(detected.path, detected)
        fast_estimate = self.pipeline.estimator.estimate_fast(analysis)

        with self.db.session_scope() as session:
            doc_orm = DocumentORM(
                original_path=str(detected.path),
                filename=detected.path.name,
                original_size=detected.file_size,
                sha256_original=analysis.sha256_original,
                declared_ext=detected.declared_extension,
                detected_format=detected.detected_format,
                mime_type=detected.mime_type,
                support_status=str(analysis.support_status),
                is_encrypted=detected.is_encrypted,
                is_corrupted=detected.is_corrupted,
            )
            session.add(doc_orm)
            session.flush()

            analysis_orm = AnalysisORM(
                document_id=doc_orm.id,
                entropy_score=analysis.entropy_score,
                lossless_supported=analysis.lossless_supported,
                risk_level=str(analysis.risk_level),
                structure_json=analysis.structure_summary,
                blockers_json=list(analysis.blockers),
            )
            estimate_orm = EstimateORM(
                document_id=doc_orm.id,
                mode=str(fast_estimate.mode),
                estimated_size=fast_estimate.estimated_size,
                saved_bytes=fast_estimate.estimated_saved_bytes,
                reduction_pct=fast_estimate.estimated_reduction_pct,
                estimated_duration_sec=fast_estimate.estimated_duration_sec,
                technique=fast_estimate.recommended_technique,
                risk_level=str(fast_estimate.risk_level),
                confidence=str(fast_estimate.confidence),
            )
            session.add_all([analysis_orm, estimate_orm])
            doc_id = doc_orm.id

        self.audit.log(
            action=AuditAction.ANALYZE,
            outcome="blocked" if analysis.blockers else "ready",
            actor=actor,
            document_id=doc_id,
            file_path=str(detected.path),
            detected_format=detected.detected_format,
            technique=fast_estimate.recommended_technique,
            hash_before=analysis.sha256_original,
            warnings=analysis.warnings,
            errors=analysis.blockers,
        )

        return self._serialize_document(doc_id, analysis, fast_estimate)

    def simulate_document(self, document_id: str, *, actor: str = "local_user") -> dict[str, Any]:
        """Ejecuta Modo 2 (Simulación real en staging temporal) para un documento registrado."""
        doc_path = self._get_document_path(document_id)
        detected = self.pipeline.detector.detect(doc_path)
        analysis = self.pipeline.analyzer.analyze(detected.path, detected)
        sim_estimate = self.pipeline.estimator.estimate_simulation(
            analysis, simulator_fn=self.pipeline.compressor.make_simulator_callback
        )

        with self.db.session_scope() as session:
            session.add(
                EstimateORM(
                    document_id=document_id,
                    mode=str(sim_estimate.mode),
                    estimated_size=sim_estimate.estimated_size,
                    saved_bytes=sim_estimate.estimated_saved_bytes,
                    reduction_pct=sim_estimate.estimated_reduction_pct,
                    estimated_duration_sec=sim_estimate.estimated_duration_sec,
                    technique=sim_estimate.recommended_technique,
                    risk_level=str(sim_estimate.risk_level),
                    confidence=str(sim_estimate.confidence),
                )
            )

        self.audit.log(
            action=AuditAction.ESTIMATE,
            outcome="simulated",
            actor=actor,
            document_id=document_id,
            file_path=str(doc_path),
            detected_format=detected.detected_format,
            technique=sim_estimate.recommended_technique,
            hash_before=analysis.sha256_original,
            metadata={"mode": "simulation", "confidence": str(sim_estimate.confidence)},
        )

        return self._serialize_document(document_id, analysis, sim_estimate)

    def process_documents(
        self,
        document_ids: list[str],
        *,
        actor: str = "local_user",
        allow_lossy: bool = False,
        preserve_metadata: bool = True,
    ) -> dict[str, Any]:
        """Ejecuta compresión + validación + publicación atómica sobre los documentos elegidos."""
        with self.db.session_scope() as session:
            batch = BatchORM(
                name=f"Lote {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')}",
                created_by=actor,
                status=str(BatchStatus.RUNNING),
                total_files=len(document_ids),
            )
            session.add(batch)
            session.flush()
            batch_id = batch.id

        items: list[dict[str, Any]] = []
        completed_count = 0
        failed_count = 0

        # Preparar rutas y jobs antes de ejecutar la compresión (paralela si hay >1 archivo)
        prepared: list[tuple[str, Path, str, datetime]] = []
        with self.db.session_scope() as session:
            for doc_id in document_ids:
                doc = session.get(DocumentORM, doc_id)
                if doc is None:
                    raise KeyError(f"Documento no encontrado: {doc_id}")
                started_at = datetime.now(UTC)
                job = JobORM(
                    batch_id=batch_id,
                    document_id=doc_id,
                    idempotency_key=f"{batch_id}:{doc_id}:{uuid4().hex[:8]}",
                    status=str(JobStatus.RUNNING),
                    allow_lossy=allow_lossy,
                    started_at=started_at,
                )
                session.add(job)
                session.flush()
                prepared.append((doc_id, Path(doc.original_path), job.id, started_at))

        def _run_one(
            entry: tuple[str, Path, str, datetime],
        ) -> tuple[str, Path, str, datetime, Any]:
            d_id, d_path, j_id, s_at = entry
            out = self.pipeline.process_file(
                d_path,
                job_id=j_id,
                allow_lossy=allow_lossy,
                preserve_metadata=preserve_metadata,
            )
            return d_id, d_path, j_id, s_at, out

        max_workers = max(1, min(self.settings.max_workers, len(prepared)))
        if max_workers > 1:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                executed = list(pool.map(_run_one, prepared))
        else:
            executed = [_run_one(entry) for entry in prepared]

        for doc_id, doc_path, job_id, started_at, outcome in executed:
            finished_at = datetime.now(UTC)
            orig_size = outcome.detected.file_size
            final_size = (
                outcome.published_path.stat().st_size
                if outcome.published_path is not None and outcome.published_path.is_file()
                else orig_size
            )
            saved_bytes = max(0, orig_size - final_size)
            reduction_pct = (
                round((saved_bytes / orig_size) * 100.0, 2)
                if orig_size > 0 and saved_bytes
                else 0.0
            )
            duration_ms = (
                outcome.compression.duration_ms
                if outcome.compression is not None
                else round((finished_at - started_at).total_seconds() * 1000.0, 2)
            )
            algorithm = outcome.compression.algorithm if outcome.compression is not None else "none"
            validation_passed = (
                outcome.validation.passed
                if outcome.validation is not None
                else outcome.status == "skipped_already_optimal"
            )

            if outcome.status == "published":
                job_status = JobStatus.COMPLETED
                audit_action = AuditAction.PUBLISH
                completed_count += 1
            elif outcome.status == "skipped_already_optimal":
                job_status = JobStatus.SKIPPED
                audit_action = AuditAction.SKIP
                completed_count += 1
            elif outcome.status == "rejected_validation":
                job_status = JobStatus.FAILED
                audit_action = AuditAction.REJECT
                failed_count += 1
            else:
                job_status = JobStatus.FAILED
                audit_action = AuditAction.ERROR
                failed_count += 1

            with self.db.session_scope() as session:
                db_job = session.get(JobORM, job_id)
                if db_job is None:
                    raise RuntimeError(f"Job no encontrado al persistir resultado: {job_id}")
                db_job.status = str(job_status)
                db_job.technique = algorithm
                db_job.finished_at = finished_at
                db_job.error_message = outcome.error

                val_report: dict[str, Any] = (
                    outcome.validation.model_dump(mode="json")
                    if outcome.validation is not None
                    else {"status": outcome.status}
                )
                val_report["warnings"] = (
                    list(outcome.compression.warnings) if outcome.compression is not None else []
                )
                session.add(
                    ProcessingResultORM(
                        job_id=job_id,
                        output_path=str(outcome.published_path) if outcome.published_path else None,
                        final_size=final_size,
                        saved_bytes=saved_bytes,
                        reduction_pct=reduction_pct,
                        sha256_output=(
                            outcome.validation.sha256_output if outcome.validation else None
                        ),
                        validation_passed=validation_passed,
                        validation_report_json=val_report,
                    )
                )

            self.metrics.record_job_metrics(
                job_id=job_id,
                duration_ms=duration_ms,
                original_size_bytes=orig_size,
                algorithm=algorithm,
                detected_format=outcome.detected.detected_format,
            )

            self.audit.log(
                action=audit_action,
                outcome=outcome.status,
                actor=actor,
                document_id=doc_id,
                job_id=job_id,
                file_path=str(doc_path),
                detected_format=outcome.detected.detected_format,
                technique=algorithm,
                hash_before=outcome.analysis.sha256_original,
                hash_after=outcome.validation.sha256_output if outcome.validation else None,
                warnings=outcome.compression.warnings if outcome.compression else (),
                errors=(outcome.error,) if outcome.error else (),
            )

            items.append(
                {
                    "job_id": job_id,
                    "document_id": doc_id,
                    "filename": outcome.detected.path.name,
                    "detected_format": outcome.detected.detected_format,
                    "status": outcome.status,
                    "original_size": orig_size,
                    "final_size": final_size,
                    "saved_bytes": saved_bytes,
                    "reduction_pct": reduction_pct,
                    "algorithm": algorithm,
                    "duration_ms": duration_ms,
                    "validation_passed": validation_passed,
                    "sha256_original": outcome.analysis.sha256_original,
                    "sha256_output": (
                        outcome.validation.sha256_output if outcome.validation else None
                    ),
                    "downloadable": outcome.published_path is not None,
                    "error": outcome.error,
                }
            )

        final_batch_status = (
            BatchStatus.COMPLETED
            if failed_count == 0
            else (BatchStatus.COMPLETED_WITH_ERRORS if completed_count > 0 else BatchStatus.FAILED)
        )
        with self.db.session_scope() as session:
            db_batch = session.get(BatchORM, batch_id)
            if db_batch is not None:
                db_batch.status = str(final_batch_status)
                db_batch.completed_files = completed_count
                db_batch.failed_files = failed_count

        return {
            "batch_id": batch_id,
            "status": str(final_batch_status),
            "total_files": len(document_ids),
            "completed_files": completed_count,
            "failed_files": failed_count,
            "results": items,
        }

    def list_documents(self, *, limit: int = 200) -> list[dict[str, Any]]:
        """Lista los documentos registrados con su última estimación y análisis en 1 sola query."""
        with self.db.session_scope() as session:
            est_ranked = select(
                EstimateORM.id.label("est_id"),
                EstimateORM.document_id.label("est_doc_id"),
                func.row_number()
                .over(
                    partition_by=EstimateORM.document_id,
                    order_by=(EstimateORM.created_at.desc(), EstimateORM.id.desc()),
                )
                .label("rn"),
            ).subquery()
            ana_ranked = select(
                AnalysisORM.id.label("ana_id"),
                AnalysisORM.document_id.label("ana_doc_id"),
                func.row_number()
                .over(
                    partition_by=AnalysisORM.document_id,
                    order_by=(AnalysisORM.analyzed_at.desc(), AnalysisORM.id.desc()),
                )
                .label("rn"),
            ).subquery()
            latest_est_alias = aliased(EstimateORM)
            latest_ana_alias = aliased(AnalysisORM)

            rows = session.execute(
                select(DocumentORM, latest_est_alias, latest_ana_alias)
                .outerjoin(
                    est_ranked,
                    (est_ranked.c.est_doc_id == DocumentORM.id) & (est_ranked.c.rn == 1),
                )
                .outerjoin(latest_est_alias, latest_est_alias.id == est_ranked.c.est_id)
                .outerjoin(
                    ana_ranked,
                    (ana_ranked.c.ana_doc_id == DocumentORM.id) & (ana_ranked.c.rn == 1),
                )
                .outerjoin(latest_ana_alias, latest_ana_alias.id == ana_ranked.c.ana_id)
                .order_by(DocumentORM.registered_at.desc())
                .limit(limit)
            ).all()

            output: list[dict[str, Any]] = []
            for doc, latest_est, latest_ana in rows:
                output.append(
                    {
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "original_size": doc.original_size,
                        "registered_at": doc.registered_at.isoformat(),
                        "declared_ext": doc.declared_ext,
                        "detected_format": doc.detected_format,
                        "mime_type": doc.mime_type,
                        "support_status": doc.support_status,
                        "is_encrypted": doc.is_encrypted,
                        "is_corrupted": doc.is_corrupted,
                        "sha256_original": doc.sha256_original,
                        "lossless_supported": (
                            latest_ana.lossless_supported if latest_ana else False
                        ),
                        "risk_level": latest_ana.risk_level if latest_ana else "blocked",
                        "blockers": latest_ana.blockers_json if latest_ana else [],
                        "estimate": (
                            {
                                "mode": latest_est.mode,
                                "estimated_size": latest_est.estimated_size,
                                "saved_bytes": latest_est.saved_bytes,
                                "reduction_pct": latest_est.reduction_pct,
                                "technique": latest_est.technique,
                                "risk_level": latest_est.risk_level,
                                "confidence": latest_est.confidence,
                            }
                            if latest_est
                            else None
                        ),
                    }
                )
            return output

    def delete_documents(
        self, document_ids: list[str], *, actor: str = "local_user"
    ) -> dict[str, Any]:
        """Elimina registros de documentos del historial a petición explícita del usuario.

        Preserva intactos los registros inmutables de ``AuditLogORM`` (desvinculando
        ``document_id``) y deja los archivos originales en disco sin tocar.
        """
        unique_ids = list(dict.fromkeys(did.strip() for did in document_ids if did.strip()))
        if not unique_ids:
            return {"deleted_count": 0, "deleted_document_ids": []}

        deleted_ids: list[str] = []
        with self.db.session_scope() as session:
            # Preservar auditoría inmutable desvinculando la clave foránea antes de borrar
            session.execute(
                update(AuditLogORM)
                .where(AuditLogORM.document_id.in_(unique_ids))
                .values(document_id=None)
            )
            jobs = (
                session.execute(select(JobORM).where(JobORM.document_id.in_(unique_ids)))
                .scalars()
                .all()
            )
            for job in jobs:
                session.delete(job)

            docs = (
                session.execute(select(DocumentORM).where(DocumentORM.id.in_(unique_ids)))
                .scalars()
                .all()
            )
            for doc in docs:
                deleted_ids.append(doc.id)
                session.delete(doc)

        if deleted_ids:
            self.audit.log(
                action=AuditAction.SKIP,
                outcome="documents_deleted",
                actor=actor,
                technique="manual_document_delete",
                metadata={
                    "deleted_count": len(deleted_ids),
                    "document_ids": deleted_ids[:50],
                },
            )

        return {"deleted_count": len(deleted_ids), "deleted_document_ids": deleted_ids}

    def list_results(self, *, limit: int = 200) -> list[dict[str, Any]]:
        """Lista los resultados procesados ordenados del más reciente al más antiguo."""
        with self.db.session_scope() as session:
            rows = session.execute(
                select(ProcessingResultORM, JobORM, DocumentORM)
                .join(JobORM, ProcessingResultORM.job_id == JobORM.id)
                .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                .order_by(ProcessingResultORM.completed_at.desc())
                .limit(limit)
            ).all()
            results: list[dict[str, Any]] = []
            for res, job, doc in rows:
                raw_warnings = (
                    res.validation_report_json.get("warnings", [])
                    if isinstance(res.validation_report_json, dict)
                    else []
                )
                results.append(
                    {
                        "job_id": job.id,
                        "document_id": doc.id,
                        "filename": doc.filename,
                        "detected_format": doc.detected_format,
                        "status": job.status,
                        "original_size": doc.original_size,
                        "final_size": res.final_size,
                        "saved_bytes": res.saved_bytes,
                        "reduction_pct": res.reduction_pct,
                        "sha256_original": doc.sha256_original,
                        "sha256_output": res.sha256_output,
                        "validation_passed": res.validation_passed,
                        "technique": job.technique,
                        "downloadable": bool(res.output_path and Path(res.output_path).is_file()),
                        "completed_at": res.completed_at.isoformat(),
                        "warnings": list(raw_warnings),
                        "error": job.error_message,
                    }
                )
            return results

    def clear_results(self, job_ids: list[str], *, actor: str = "local_user") -> dict[str, Any]:
        """Limpia registros de resultados ya entregados (descargados o subidos a la nube).

        Elimina el registro de ``ProcessingResultORM`` y su archivo procesado asociado para
        liberar espacio y despejar la lista del frontend, manteniendo intacta la tabla
        inmutable ``AuditLogORM`` para trazabilidad ISO.
        """
        unique_ids = list(dict.fromkeys(jid.strip() for jid in job_ids if jid.strip()))
        if not unique_ids:
            return {"cleared_count": 0, "freed_bytes": 0, "cleared_job_ids": []}

        cleared_ids: list[str] = []
        freed_bytes = 0

        with self.db.session_scope() as session:
            rows = (
                session.execute(
                    select(ProcessingResultORM).where(ProcessingResultORM.job_id.in_(unique_ids))
                )
                .scalars()
                .all()
            )
            for res in rows:
                if res.output_path:
                    candidate = Path(res.output_path).resolve()
                    if candidate.is_relative_to(self.storage.processed_dir) and candidate.is_file():
                        try:
                            freed_bytes += candidate.stat().st_size
                            candidate.unlink(missing_ok=True)
                        except OSError:
                            pass
                cleared_ids.append(res.job_id)
                session.delete(res)

        self._storage_stats_cache = None

        if cleared_ids:
            self.audit.log(
                action=AuditAction.SKIP,
                outcome="results_cleared",
                actor=actor,
                technique="manual_result_clear",
                metadata={
                    "cleared_count": len(cleared_ids),
                    "freed_bytes": freed_bytes,
                    "job_ids": cleared_ids[:50],
                },
            )

        return {
            "cleared_count": len(cleared_ids),
            "freed_bytes": freed_bytes,
            "cleared_job_ids": cleared_ids,
        }

    def get_download_path(self, job_id: str) -> Path | None:
        """Devuelve la ruta segura de descarga dentro de ``processed_dir`` si existe."""
        with self.db.session_scope() as session:
            res = (
                session.execute(
                    select(ProcessingResultORM).where(ProcessingResultORM.job_id == job_id)
                )
                .scalars()
                .first()
            )
            if res is None or not res.output_path or not res.validation_passed:
                return None
            candidate = Path(res.output_path).resolve()
            if not candidate.is_relative_to(self.storage.processed_dir) or not candidate.is_file():
                return None
            return candidate

    def get_batch_downloadable_job_ids(self, batch_id: str) -> list[str]:
        """Devuelve los ``job_id`` validados y descargables pertenecientes a un lote."""
        with self.db.session_scope() as session:
            rows = session.execute(
                select(JobORM.id, ProcessingResultORM.output_path)
                .join(ProcessingResultORM, ProcessingResultORM.job_id == JobORM.id)
                .where(
                    JobORM.batch_id == batch_id,
                    ProcessingResultORM.validation_passed.is_(True),
                    ProcessingResultORM.output_path.is_not(None),
                )
            ).all()
            return [job_id for job_id, out_path in rows if out_path and Path(out_path).is_file()]

    def create_results_zip(
        self,
        job_ids: list[str],
        *,
        target_zip: Path,
        filename_prefix: str | None = None,
    ) -> int:
        """Empaqueta resultados validados en un ZIP junto con ``manifest_integridad.json``.

        Devuelve la cantidad de documentos incluidos. Solo incluye archivos aprobados
        dentro de ``processed_dir``.
        """
        manifest_items: list[dict[str, Any]] = []
        used_names: set[str] = set()

        with self.db.session_scope() as session:
            rows = session.execute(
                select(ProcessingResultORM, JobORM, DocumentORM)
                .join(JobORM, ProcessingResultORM.job_id == JobORM.id)
                .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                .where(
                    JobORM.id.in_(job_ids),
                    ProcessingResultORM.validation_passed.is_(True),
                    ProcessingResultORM.output_path.is_not(None),
                )
            ).all()

            with zipfile.ZipFile(
                target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as zf:
                for res, job, doc in rows:
                    if not res.output_path:
                        continue
                    candidate = Path(res.output_path).resolve()
                    if (
                        not candidate.is_relative_to(self.storage.processed_dir)
                        or not candidate.is_file()
                    ):
                        continue

                    arc_name = apply_filename_prefix(candidate.name, filename_prefix)
                    if arc_name in used_names:
                        arc_path = Path(arc_name)
                        arc_name = f"{arc_path.stem}_{job.id[:6]}{arc_path.suffix}"
                    used_names.add(arc_name)

                    zf.write(candidate, arcname=arc_name)
                    manifest_items.append(
                        {
                            "archive_entry": arc_name,
                            "job_id": job.id,
                            "original_filename": doc.filename,
                            "detected_format": doc.detected_format,
                            "original_size": doc.original_size,
                            "final_size": res.final_size,
                            "saved_bytes": res.saved_bytes,
                            "reduction_pct": res.reduction_pct,
                            "sha256_original": doc.sha256_original,
                            "sha256_output": res.sha256_output,
                            "technique": job.technique,
                            "validation_passed": res.validation_passed,
                        }
                    )

                if manifest_items:
                    manifest_payload = {
                        "generated_at_utc": datetime.now(UTC).isoformat(),
                        "total_files": len(manifest_items),
                        "total_original_bytes": sum(i["original_size"] for i in manifest_items),
                        "total_final_bytes": sum(i["final_size"] for i in manifest_items),
                        "total_saved_bytes": sum(i["saved_bytes"] for i in manifest_items),
                        "files": manifest_items,
                    }
                    zf.writestr(
                        "manifest_integridad.json",
                        json_fast.dumps_bytes(manifest_payload, indent=True),
                    )

        return len(manifest_items)

    def get_preview_image_path(self, job_id: str, *, version: str) -> tuple[Path, str] | None:
        """Devuelve ruta y MIME para vista previa Antes/Después de imágenes validadas."""
        previewable = {
            "png": "image/png",
            "jpeg": "image/jpeg",
            "webp": "image/webp",
            "gif": "image/gif",
        }
        with self.db.session_scope() as session:
            row = session.execute(
                select(ProcessingResultORM, JobORM, DocumentORM)
                .join(JobORM, ProcessingResultORM.job_id == JobORM.id)
                .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                .where(JobORM.id == job_id)
            ).first()
            if row is None:
                return None
            res, _job, doc = row
            mime = previewable.get(doc.detected_format)
            if mime is None:
                return None

            if version == "original":
                candidate = Path(doc.original_path).resolve()
                if (
                    not candidate.is_relative_to(self.storage.originals_dir)
                    or not candidate.is_file()
                ):
                    return None
                return candidate, mime

            if not res.output_path or not res.validation_passed:
                return None
            candidate = Path(res.output_path).resolve()
            if not candidate.is_relative_to(self.storage.processed_dir) or not candidate.is_file():
                return None
            return candidate, mime

    def get_preview_pdf_path(self, job_id: str) -> Path | None:
        """Devuelve la ruta segura de un PDF validado dentro de ``processed_dir``."""
        with self.db.session_scope() as session:
            row = session.execute(
                select(ProcessingResultORM, JobORM, DocumentORM)
                .join(JobORM, ProcessingResultORM.job_id == JobORM.id)
                .join(DocumentORM, JobORM.document_id == DocumentORM.id)
                .where(JobORM.id == job_id)
            ).first()
            if row is None:
                return None
            res, _job, doc = row
            if doc.detected_format != "pdf" or not res.output_path or not res.validation_passed:
                return None
            candidate = Path(res.output_path).resolve()
            if (
                not candidate.is_relative_to(self.storage.processed_dir)
                or not candidate.is_file()
            ):
                return None
            return candidate

    def get_storage_stats(self, *, force_refresh: bool = False) -> dict[str, Any]:
        """Calcula el espacio ocupado y conteo de archivos usando ``os.scandir`` y caché TTL 5s."""
        now = time.monotonic()
        if (
            not force_refresh
            and self._storage_stats_cache is not None
            and (now - self._storage_stats_cache[0]) < 5.0
        ):
            return self._storage_stats_cache[1]

        def _dir_stats(directory: Path) -> dict[str, int]:
            if not directory.is_dir():
                return {"files": 0, "bytes": 0}
            files = 0
            total_bytes = 0
            stack = [str(directory)]
            while stack:
                current = stack.pop()
                try:
                    with os.scandir(current) as it:
                        for entry in it:
                            if entry.is_dir(follow_symlinks=False):
                                stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                files += 1
                                total_bytes += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
            return {"files": files, "bytes": total_bytes}

        originals = _dir_stats(self.storage.originals_dir)
        processed = _dir_stats(self.storage.processed_dir)
        staging = _dir_stats(self.storage.staging_dir)
        logs = _dir_stats(self.storage.logs_dir)
        stats = {
            "originals": originals,
            "processed": processed,
            "staging_temp": staging,
            "logs": logs,
            "total_bytes": (
                originals["bytes"] + processed["bytes"] + staging["bytes"] + logs["bytes"]
            ),
        }
        self._storage_stats_cache = (now, stats)
        return stats

    def cleanup_storage(self, *, target: str, actor: str = "local_user") -> dict[str, Any]:
        """Limpieza manual explícita y auditada de temporales o archivos procesados."""
        removed_files = 0
        freed_bytes = 0

        if target in {"staging", "all_safe"}:
            removed_files += self.storage.cleanup_orphaned_staging()
            for entry in list(self.storage.staging_dir.iterdir()):
                if entry.is_file():
                    freed_bytes += entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    removed_files += 1

        if target in {"processed", "all_safe"}:
            for entry in list(self.storage.processed_dir.rglob("*")):
                if entry.is_file():
                    freed_bytes += entry.stat().st_size
                    entry.unlink(missing_ok=True)
                    removed_files += 1

        self.audit.log(
            action=AuditAction.SKIP,
            outcome="cleaned",
            actor=actor,
            technique=f"manual_cleanup_{target}",
            metadata={"target": target, "removed_files": removed_files, "freed_bytes": freed_bytes},
        )
        self._storage_stats_cache = None
        return {
            "target": target,
            "removed_files": removed_files,
            "freed_bytes": freed_bytes,
            "stats": self.get_storage_stats(force_refresh=True),
        }

    def _get_document_path(self, document_id: str) -> Path:
        with self.db.session_scope() as session:
            doc = session.get(DocumentORM, document_id)
            if doc is None:
                raise KeyError(f"Documento no encontrado: {document_id}")
            return Path(doc.original_path)

    @staticmethod
    def _serialize_document(
        doc_id: str, analysis: FileAnalysis, estimate: CompressionEstimate
    ) -> dict[str, Any]:
        det = analysis.detected_file
        return {
            "document_id": doc_id,
            "filename": det.path.name,
            "original_size": det.file_size,
            "registered_at": datetime.now(UTC).isoformat(),
            "declared_ext": det.declared_extension,
            "detected_format": det.detected_format,
            "mime_type": det.mime_type,
            "support_status": str(analysis.support_status),
            "is_encrypted": det.is_encrypted,
            "is_corrupted": det.is_corrupted,
            "sha256_original": analysis.sha256_original,
            "lossless_supported": analysis.lossless_supported,
            "risk_level": str(analysis.risk_level),
            "blockers": list(analysis.blockers),
            "warnings": list(analysis.warnings),
            "estimate": {
                "mode": str(estimate.mode),
                "estimated_size": estimate.estimated_size,
                "saved_bytes": estimate.estimated_saved_bytes,
                "reduction_pct": estimate.estimated_reduction_pct,
                "estimated_duration_sec": estimate.estimated_duration_sec,
                "technique": estimate.recommended_technique,
                "risk_level": str(estimate.risk_level),
                "confidence": str(estimate.confidence),
                "notes": list(estimate.notes),
            },
        }
