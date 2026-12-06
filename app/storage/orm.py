"""Modelos ORM SQLAlchemy 2.0 compatibles con SQLite (WAL) y PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    """Base declarativa compartida para todas las tablas."""


class BatchORM(Base):
    """Lote de procesamiento masivo de documentos."""

    __tablename__ = "batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="local_user")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    jobs: Mapped[list[JobORM]] = relationship(back_populates="batch", cascade="all, delete-orphan")


class DocumentORM(Base):
    """Registro de cada documento original ingresado al sistema."""

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    original_path: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    original_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_original: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    declared_ext: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    detected_format: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    support_status: Mapped[str] = mapped_column(String(64), nullable=False, default="unsupported")
    is_encrypted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_corrupted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    analyses: Mapped[list[AnalysisORM]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    estimates: Mapped[list[EstimateORM]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[JobORM]] = relationship(back_populates="document")
    audit_logs: Mapped[list[AuditLogORM]] = relationship(back_populates="document")


class AnalysisORM(Base):
    """Resultado del análisis estructural de un documento."""

    __tablename__ = "analyses"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    entropy_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    lossless_supported: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, default="medium")
    structure_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    blockers_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    document: Mapped[DocumentORM] = relationship(back_populates="analyses")


class EstimateORM(Base):
    """Estimación rápida o simulación real previa a la compresión."""

    __tablename__ = "estimates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    mode: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    saved_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reduction_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_duration_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    technique: Mapped[str] = mapped_column(String(128), nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    document: Mapped[DocumentORM] = relationship(back_populates="estimates")


class JobORM(Base):
    """Unidad de trabajo ejecutable dentro de la cola de procesamiento."""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    batch_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("batches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    technique: Mapped[str] = mapped_column(String(128), nullable=False, default="auto")
    allow_lossy: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    queued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    batch: Mapped[BatchORM | None] = relationship(back_populates="jobs")
    document: Mapped[DocumentORM] = relationship(back_populates="jobs")
    result: Mapped[ProcessingResultORM | None] = relationship(
        back_populates="job", uselist=False, cascade="all, delete-orphan"
    )
    metrics: Mapped[MetricsRecordORM | None] = relationship(
        back_populates="job", uselist=False, cascade="all, delete-orphan"
    )


class ProcessingResultORM(Base):
    """Resultado definitivo y validación de integridad de un job."""

    __tablename__ = "processing_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    saved_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    reduction_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    sha256_output: Mapped[str | None] = mapped_column(String(64), nullable=True)
    validation_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    validation_report_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    completed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    job: Mapped[JobORM] = relationship(back_populates="result")


class MetricsRecordORM(Base):
    """Telemetría de rendimiento y consumo de recursos por job."""

    __tablename__ = "metrics_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    cpu_percent_avg: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    ram_peak_mb: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    throughput_mb_s: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    algorithm: Mapped[str] = mapped_column(String(128), nullable=False)
    detected_format: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )

    job: Mapped[JobORM] = relationship(back_populates="metrics")


class AuditLogORM(Base):
    """Registro inmutable (append-only) de auditoría de todas las operaciones."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_timestamp_action", "timestamp_utc", "action"),
        Index("ix_audit_actor_outcome", "actor", "outcome"),
    )

    operation_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    timestamp_utc: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow, index=True
    )
    actor: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True, index=True
    )
    job_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_format: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    technique: Mapped[str | None] = mapped_column(String(128), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    hash_before: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hash_after: Mapped[str | None] = mapped_column(String(64), nullable=True)
    warnings_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    errors_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    document: Mapped[DocumentORM | None] = relationship(back_populates="audit_logs")
