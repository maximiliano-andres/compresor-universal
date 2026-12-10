"""Almacén seguro de estado 2FA y códigos de respaldo (solo hashes SHA-256 con sal)."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core import json_fast
from app.core.logging import get_logger
from app.core.models import FrozenModel

logger = get_logger(__name__)

_BACKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # Sin O/0/I/1 para evitar confusiones
_DEFAULT_BACKUP_COUNT = 8


class User2FAStatus(FrozenModel):
    """Estado público de doble factor de seguridad (2FA) del usuario."""

    email: str
    enabled: bool
    smtp_configured: bool
    backup_codes_remaining: int = 0
    backup_codes_total: int = _DEFAULT_BACKUP_COUNT
    enabled_at: str | None = None
    updated_at: str | None = None


def generate_backup_codes(count: int = _DEFAULT_BACKUP_COUNT) -> list[str]:
    """Genera ``count`` códigos de respaldo criptográficos formato ``XXXX-XXXX``."""
    codes: list[str] = []
    for _ in range(count):
        left = "".join(secrets.choice(_BACKUP_ALPHABET) for _ in range(4))
        right = "".join(secrets.choice(_BACKUP_ALPHABET) for _ in range(4))
        codes.append(f"{left}-{right}")
    return codes


def normalize_backup_code(code: str) -> str:
    """Normaliza entrada del usuario removiendo espacios y guiones en mayúsculas."""
    return code.strip().upper().replace("-", "").replace(" ", "")


class MFAUserStore:
    """Persiste configuración 2FA por usuario en ``data/db/.mfa_users.json`` (``0o600``).

    Los códigos de respaldo NUNCA se guardan en texto plano: únicamente sus hashes SHA-256 con sal.
    """

    def __init__(self, db_dir: Path) -> None:
        self._path = (db_dir / ".mfa_users.json").resolve()
        self._lock = threading.Lock()

    @staticmethod
    def _clean_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _hash_backup(salt: str, normalized_code: str) -> str:
        return hashlib.sha256(f"{salt}:{normalized_code}".encode()).hexdigest()

    def get_record(self, email: str) -> dict[str, Any] | None:
        key = self._clean_email(email)
        with self._lock:
            entry = self._read_all().get(key)
            return dict(entry) if isinstance(entry, dict) else None

    def is_enabled(self, email: str, *, default_enabled: bool) -> bool:
        rec = self.get_record(email)
        if rec is None:
            return default_enabled
        return bool(rec.get("enabled", default_enabled))

    def get_status(
        self,
        email: str,
        *,
        default_enabled: bool,
        smtp_configured: bool,
    ) -> User2FAStatus:
        clean = self._clean_email(email)
        rec = self.get_record(clean)
        if rec is None:
            return User2FAStatus(
                email=clean,
                enabled=default_enabled and smtp_configured,
                smtp_configured=smtp_configured,
                backup_codes_remaining=0,
                backup_codes_total=_DEFAULT_BACKUP_COUNT,
            )
        hashes = rec.get("backup_hashes") or []
        return User2FAStatus(
            email=clean,
            enabled=bool(rec.get("enabled", False)),
            smtp_configured=smtp_configured,
            backup_codes_remaining=len(hashes) if isinstance(hashes, list) else 0,
            backup_codes_total=int(rec.get("backup_total") or _DEFAULT_BACKUP_COUNT),
            enabled_at=str(rec["enabled_at"]) if rec.get("enabled_at") else None,
            updated_at=str(rec["updated_at"]) if rec.get("updated_at") else None,
        )

    def enable_and_set_backup_codes(
        self,
        email: str,
        *,
        count: int = _DEFAULT_BACKUP_COUNT,
    ) -> tuple[list[str], dict[str, Any]]:
        """Activa 2FA para el usuario y genera nuevos códigos de respaldo hasheados."""
        clean = self._clean_email(email)
        plain_codes = generate_backup_codes(count)
        salt = secrets.token_hex(16)
        hashed = [self._hash_backup(salt, normalize_backup_code(c)) for c in plain_codes]
        now_iso = datetime.now(UTC).isoformat()

        with self._lock:
            data = self._read_all()
            raw_prev = data.get(clean)
            prev: dict[str, Any] = raw_prev if isinstance(raw_prev, dict) else {}
            enabled_at = str(prev.get("enabled_at") or now_iso) if prev.get("enabled") else now_iso
            record = {
                "enabled": True,
                "salt": salt,
                "backup_hashes": hashed,
                "backup_total": len(plain_codes),
                "enabled_at": enabled_at,
                "updated_at": now_iso,
            }
            data[clean] = record
            self._write_all(data)
        return plain_codes, record

    def disable(self, email: str) -> None:
        clean = self._clean_email(email)
        now_iso = datetime.now(UTC).isoformat()
        with self._lock:
            data = self._read_all()
            data[clean] = {
                "enabled": False,
                "salt": "",
                "backup_hashes": [],
                "backup_total": _DEFAULT_BACKUP_COUNT,
                "enabled_at": None,
                "updated_at": now_iso,
            }
            self._write_all(data)

    def consume_backup_code(self, email: str, candidate: str) -> bool:
        """Verifica y consume un código de respaldo (un solo uso). Devuelve True si era válido."""
        clean = self._clean_email(email)
        normalized = normalize_backup_code(candidate)
        if len(normalized) < 8:
            return False
        with self._lock:
            data = self._read_all()
            rec = data.get(clean)
            if not isinstance(rec, dict) or not rec.get("enabled"):
                return False
            salt = str(rec.get("salt") or "")
            hashes = rec.get("backup_hashes")
            if not salt or not isinstance(hashes, list):
                return False
            candidate_hash = self._hash_backup(salt, normalized)
            matched_idx: int | None = None
            for idx, stored in enumerate(hashes):
                if isinstance(stored, str) and hmac.compare_digest(candidate_hash, stored):
                    matched_idx = idx
                    break
            if matched_idx is None:
                return False
            hashes.pop(matched_idx)
            rec["backup_hashes"] = hashes
            rec["updated_at"] = datetime.now(UTC).isoformat()
            data[clean] = rec
            self._write_all(data)
            return True

    def _read_all(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            parsed = json_fast.loads(self._path.read_bytes())
            return parsed if isinstance(parsed, dict) else {}
        except Exception as exc:
            logger.error("mfa_store_read_failed", module_folder="app/auth", error=str(exc))
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_bytes(json_fast.dumps_bytes(data, indent=True))
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)
