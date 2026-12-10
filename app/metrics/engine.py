"""Motor de métricas por operación y estadísticas agregadas del Dashboard."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import psutil
from sqlalchemy import case, func, select

from app.storage.database import DatabaseManager
from app.storage.orm import AuditLogORM, DocumentORM, JobORM, MetricsRecordORM, ProcessingResultORM


@dataclass(frozen=True, slots=True)
class HostTelemetry:
    """Telemetría viva de CPU y memoria RAM del equipo local."""

    cpu_percent: float
    ram_percent: float
    ram_used_mb: float
    ram_total_mb: float
    process_rss_mb: float


class MetricsEngine:
    """Registra métricas de procesamiento y genera resúmenes acumulados."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db
        self._process = psutil.Process(os.getpid())

    def sample_host_telemetry(self) -> HostTelemetry:
        """Obtiene uso actual de CPU y RAM del sistema y del proceso actual."""
        vm = psutil.virtual_memory()
        rss_bytes = self._process.memory_info().rss
        return HostTelemetry(
            cpu_percent=round(float(psutil.cpu_percent(interval=None)), 1),
            ram_percent=round(float(vm.percent), 1),
            ram_used_mb=round(vm.used / (1024 * 1024), 1),
            ram_total_mb=round(vm.total / (1024 * 1024), 1),
            process_rss_mb=round(rss_bytes / (1024 * 1024), 1),
        )

    def record_job_metrics(
        self,
        *,
        job_id: str,
        duration_ms: float,
        original_size_bytes: int,
        algorithm: str,
        detected_format: str,
        cpu_percent_avg: float | None = None,
        ram_peak_mb: float | None = None,
    ) -> MetricsRecordORM:
        """Persiste las métricas de rendimiento de una operación completada."""
        telemetry = self.sample_host_telemetry()
        eff_cpu = telemetry.cpu_percent if cpu_percent_avg is None else cpu_percent_avg
        eff_ram = telemetry.process_rss_mb if ram_peak_mb is None else ram_peak_mb
        throughput = (
            round((original_size_bytes / (1024 * 1024)) / (duration_ms / 1000.0), 2)
            if duration_ms > 0
            else 0.0
        )

        record = MetricsRecordORM(
            job_id=job_id,
            duration_ms=round(duration_ms, 2),
            cpu_percent_avg=round(eff_cpu, 2),
            ram_peak_mb=round(eff_ram, 2),
            throughput_mb_s=throughput,
            algorithm=algorithm,
            detected_format=detected_format,
        )
        with self._db.session_scope() as session:
            session.add(record)
        return record

    def get_dashboard_summary(self, *, recent_limit: int = 10) -> dict[str, Any]:
        """Calcula las métricas acumuladas reales para el Dashboard principal."""
        telemetry = self.sample_host_telemetry()

        with self._db.session_scope() as session:
            total_docs = session.execute(select(func.count(DocumentORM.id))).scalar_one()
            job_counts = session.execute(
                select(
                    func.count(JobORM.id),
                    func.coalesce(
                        func.sum(case((JobORM.status.in_(["completed", "skipped"]), 1), else_=0)),
                        0,
                    ),
                    func.coalesce(
                        func.sum(case((JobORM.status == "failed", 1), else_=0)),
                        0,
                    ),
                )
            ).one()
            total_jobs = int(job_counts[0] or 0)
            successful_jobs = int(job_counts[1] or 0)
            failed_jobs = int(job_counts[2] or 0)

            # Totales reales de bytes originales vs finales en resultados procesados
            totals_row = session.execute(
                select(
                    func.coalesce(func.sum(DocumentORM.original_size), 0),
                    func.coalesce(func.sum(ProcessingResultORM.final_size), 0),
                    func.coalesce(func.sum(ProcessingResultORM.saved_bytes), 0),
                )
                .select_from(ProcessingResultORM)
                .join(JobORM, ProcessingResultORM.job_id == JobORM.id)
                .join(DocumentORM, JobORM.document_id == DocumentORM.id)
            ).one()

            orig_bytes = int(totals_row[0] or 0)
            final_bytes = int(totals_row[1] or 0)
            saved_bytes = int(totals_row[2] or 0)
            avg_reduction_pct = (
                round((saved_bytes / orig_bytes) * 100.0, 2) if orig_bytes > 0 else 0.0
            )

            # Actividad reciente de auditoría
            recent_logs = (
                session.execute(
                    select(AuditLogORM)
                    .order_by(AuditLogORM.timestamp_utc.desc())
                    .limit(recent_limit)
                )
                .scalars()
                .all()
            )
            recent_activity = [
                {
                    "operation_id": log.operation_id,
                    "timestamp_utc": log.timestamp_utc.isoformat(),
                    "actor": log.actor,
                    "file_path": log.file_path,
                    "detected_format": log.detected_format,
                    "action": log.action,
                    "technique": log.technique,
                    "outcome": log.outcome,
                }
                for log in recent_logs
            ]

        bytes_per_gb = 1024 * 1024 * 1024
        return {
            "total_documents_registered": total_docs,
            "total_processed_jobs": total_jobs,
            "successful_operations": successful_jobs,
            "failed_operations": failed_jobs,
            "original_bytes": orig_bytes,
            "final_bytes": final_bytes,
            "saved_bytes": saved_bytes,
            "original_gb": round(orig_bytes / bytes_per_gb, 4),
            "final_gb": round(final_bytes / bytes_per_gb, 4),
            "saved_gb": round(saved_bytes / bytes_per_gb, 4),
            "average_reduction_pct": avg_reduction_pct,
            "telemetry": {
                "cpu_percent": telemetry.cpu_percent,
                "ram_percent": telemetry.ram_percent,
                "ram_used_mb": telemetry.ram_used_mb,
                "ram_total_mb": telemetry.ram_total_mb,
                "process_rss_mb": telemetry.process_rss_mb,
            },
            "recent_activity": recent_activity,
        }
