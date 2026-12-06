"""Motor de auditoría inmutable (append-only) y consulta filtrada."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select

from app.core.enums import AuditAction
from app.storage.database import DatabaseManager
from app.storage.orm import AuditLogORM


class AuditEngine:
    """Registra y consulta la trazabilidad completa de todas las operaciones."""

    def __init__(self, db: DatabaseManager) -> None:
        self._db = db

    def log(
        self,
        *,
        action: AuditAction | str,
        outcome: str,
        actor: str = "local_user",
        document_id: str | None = None,
        job_id: str | None = None,
        file_path: str | None = None,
        detected_format: str | None = None,
        technique: str | None = None,
        hash_before: str | None = None,
        hash_after: str | None = None,
        warnings: list[str] | tuple[str, ...] = (),
        errors: list[str] | tuple[str, ...] = (),
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """Inserta un evento inmutable en ``audit_logs`` y devuelve su ``operation_id``."""
        entry = AuditLogORM(
            actor=actor,
            document_id=document_id,
            job_id=job_id,
            file_path=file_path,
            detected_format=detected_format,
            action=str(action),
            technique=technique,
            outcome=outcome,
            hash_before=hash_before,
            hash_after=hash_after,
            warnings_json=list(warnings),
            errors_json=list(errors),
            metadata_json=metadata or {},
        )
        with self._db.session_scope() as session:
            session.add(entry)
            session.flush()
            return entry.operation_id

    def query(
        self,
        *,
        actor: str | None = None,
        detected_format: str | None = None,
        outcome: str | None = None,
        action: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Consulta el historial de auditoría con filtros opcionales."""
        stmt = select(AuditLogORM).order_by(AuditLogORM.timestamp_utc.desc())

        if actor:
            stmt = stmt.where(AuditLogORM.actor == actor)
        if detected_format:
            stmt = stmt.where(AuditLogORM.detected_format == detected_format.lower())
        if outcome:
            stmt = stmt.where(AuditLogORM.outcome == outcome)
        if action:
            stmt = stmt.where(AuditLogORM.action == action)
        if date_from:
            stmt = stmt.where(AuditLogORM.timestamp_utc >= date_from)
        if date_to:
            stmt = stmt.where(AuditLogORM.timestamp_utc <= date_to)

        stmt = stmt.limit(max(1, min(limit, 5000)))

        with self._db.session_scope() as session:
            rows = session.execute(stmt).scalars().all()
            return [
                {
                    "operation_id": r.operation_id,
                    "timestamp_utc": r.timestamp_utc.isoformat(),
                    "actor": r.actor,
                    "document_id": r.document_id,
                    "job_id": r.job_id,
                    "file_path": r.file_path,
                    "detected_format": r.detected_format,
                    "action": r.action,
                    "technique": r.technique,
                    "outcome": r.outcome,
                    "hash_before": r.hash_before,
                    "hash_after": r.hash_after,
                    "warnings": r.warnings_json,
                    "errors": r.errors_json,
                    "metadata": r.metadata_json,
                }
                for r in rows
            ]
