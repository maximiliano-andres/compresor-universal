"""Registro persistente de subidas a la nube para antiduplicados por SHA-256 e historial."""

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import json_fast
from app.core.logging import get_logger
from app.storage.cloud.base import CloudUploadResult

logger = get_logger(__name__)


class CloudUploadRegistry:
    """Almacena metadatos de archivos subidos por ``(provider_id, actor, sha256)`` y ``job_id``."""

    def __init__(self, db_dir: Path) -> None:
        self._path = (db_dir / ".cloud_uploads.json").resolve()
        self._lock = threading.Lock()

    @staticmethod
    def _clean_actor(actor: str) -> str:
        return actor.strip().lower() or "local_user"

    @classmethod
    def _dedup_key(cls, provider_id: str, actor: str, sha256_hex: str) -> str:
        return f"{provider_id}::{cls._clean_actor(actor)}::{sha256_hex.lower()}"

    def find_by_sha256(
        self, provider_id: str, actor: str, sha256_hex: str
    ) -> CloudUploadResult | None:
        if not sha256_hex:
            return None
        key = self._dedup_key(provider_id, actor, sha256_hex)
        with self._lock:
            data = self._read_all()
            entry = data.get("by_hash", {}).get(key)
            if not isinstance(entry, dict):
                return None
            return CloudUploadResult(
                provider_id=str(entry.get("provider_id") or provider_id),
                remote_id=str(entry.get("remote_id") or "unknown"),
                remote_path=str(entry.get("remote_path") or ""),
                filename=str(entry.get("filename") or ""),
                uploaded_bytes=int(entry.get("uploaded_bytes") or 0),
                sha256_local=sha256_hex,
                duration_ms=0.0,
                web_url=str(entry["web_url"]) if entry.get("web_url") else None,
                deduplicated=True,
            )

    def record(
        self,
        result: CloudUploadResult,
        *,
        actor: str = "local_user",
        job_id: str | None = None,
    ) -> None:
        clean_actor = self._clean_actor(actor)
        entry = {
            "provider_id": result.provider_id,
            "actor": clean_actor,
            "job_id": job_id,
            "remote_id": result.remote_id,
            "remote_path": result.remote_path,
            "filename": result.filename,
            "uploaded_bytes": result.uploaded_bytes,
            "sha256_local": result.sha256_local,
            "web_url": result.web_url,
            "uploaded_at": datetime.now(UTC).isoformat(),
        }
        with self._lock:
            data = self._read_all()
            by_hash = data.setdefault("by_hash", {})
            if result.sha256_local:
                by_hash[self._dedup_key(result.provider_id, clean_actor, result.sha256_local)] = (
                    entry
                )
            if job_id:
                by_job = data.setdefault("by_job", {})
                job_map = by_job.setdefault(job_id, {})
                job_map[f"{clean_actor}::{result.provider_id}"] = entry
            self._write_all(data)

    def list_by_job_for_actor(
        self, *, actor: str = "local_user"
    ) -> dict[str, list[dict[str, Any]]]:
        """Devuelve un mapa ``{job_id: [subidas_del_usuario]}`` para badges en Resultados."""
        clean_actor = self._clean_actor(actor)
        prefix = f"{clean_actor}::"
        result: dict[str, list[dict[str, Any]]] = {}
        with self._lock:
            by_job = self._read_all().get("by_job", {})
            if not isinstance(by_job, dict):
                return result
            for job_id, entries in by_job.items():
                if not isinstance(entries, dict):
                    continue
                matched = [
                    dict(val)
                    for key, val in entries.items()
                    if isinstance(key, str) and key.startswith(prefix) and isinstance(val, dict)
                ]
                if matched:
                    result[str(job_id)] = matched
        return result

    def _read_all(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            parsed = json_fast.loads(self._path.read_bytes())
            return parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            logger.warning(
                "cloud_upload_registry_read_failed",
                module_folder="app/storage/cloud",
                error=str(exc),
            )
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_bytes(json_fast.dumps_bytes(data, indent=True))
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)
