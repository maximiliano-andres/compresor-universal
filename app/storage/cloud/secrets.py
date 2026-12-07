"""Almacén seguro de credenciales/tokens cloud con permisos 0o600 y cero secretos en logs."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from app.core import json_fast
from app.core.logging import get_logger

logger = get_logger(__name__)


class CloudSecretStore:
    """Guarda tokens OAuth/credenciales por proveedor en un archivo privado ``0o600``.

    Nunca escribe secretos en logs ni en la base de datos SQL.
    """

    def __init__(self, db_dir: Path) -> None:
        self._path = (db_dir / ".cloud_credentials.json").resolve()
        self._lock = threading.Lock()

    @staticmethod
    def _make_key(provider_id: str, actor: str) -> str:
        clean_actor = actor.strip().lower() or "local_user"
        return f"{provider_id}::{clean_actor}"

    def get(self, provider_id: str, *, actor: str = "local_user") -> dict[str, Any] | None:
        key = self._make_key(provider_id, actor)
        with self._lock:
            data = self._read_all()
            entry = data.get(key)
            if entry is None and (actor.strip().lower() or "local_user") == "local_user":
                entry = data.get(provider_id)
            return dict(entry) if isinstance(entry, dict) else None

    def set(
        self, provider_id: str, payload: dict[str, Any], *, actor: str = "local_user"
    ) -> None:
        key = self._make_key(provider_id, actor)
        with self._lock:
            data = self._read_all()
            data[key] = payload
            self._write_all(data)
            logger.info(
                "cloud_credentials_saved",
                module_folder="app/storage/cloud",
                provider=provider_id,
                actor=actor,
            )

    def delete(self, provider_id: str, *, actor: str = "local_user") -> bool:
        key = self._make_key(provider_id, actor)
        with self._lock:
            data = self._read_all()
            existed = False
            if key in data:
                del data[key]
                existed = True
            if (actor.strip().lower() or "local_user") == "local_user" and provider_id in data:
                del data[provider_id]
                existed = True
            if existed:
                self._write_all(data)
                logger.info(
                    "cloud_credentials_deleted",
                    module_folder="app/storage/cloud",
                    provider=provider_id,
                    actor=actor,
                )
            return existed

    def _read_all(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            raw = self._path.read_bytes()
            parsed = json_fast.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            logger.error(
                "cloud_credentials_read_failed",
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
