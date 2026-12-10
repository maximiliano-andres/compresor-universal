"""Exportación de informes de auditoría y métricas en CSV y JSON."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.core import json_fast

_AUDIT_CSV_FIELDS: tuple[str, ...] = (
    "operation_id",
    "timestamp_utc",
    "actor",
    "document_id",
    "job_id",
    "file_path",
    "detected_format",
    "action",
    "technique",
    "outcome",
    "hash_before",
    "hash_after",
    "warnings",
    "errors",
)


def export_audit_to_csv(records: list[dict[str, Any]]) -> str:
    """Serializa registros de auditoría en formato CSV estándar UTF-8."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_AUDIT_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for row in records:
        flat = dict(row)
        flat["warnings"] = " | ".join(row.get("warnings", []))
        flat["errors"] = " | ".join(row.get("errors", []))
        writer.writerow(flat)
    return buf.getvalue()


def export_audit_to_json(records: list[dict[str, Any]]) -> str:
    """Serializa registros de auditoría en JSON estructurado usando orjson (Rust)."""
    return json_fast.dumps_str(records, indent=True)
