"""Exportación de informes de auditoría y métricas en CSV y JSON."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

_AUDIT_CSV_FIELDS = (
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
    """Serializa registros de auditoría en JSON estructurado."""
    return json.dumps(records, indent=2, ensure_ascii=False)
