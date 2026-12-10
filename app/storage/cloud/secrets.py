"""Almacén cifrado en reposo (AES-256-GCM) para tokens OAuth/cloud con permisos 0o600."""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import threading
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core import json_fast
from app.core.logging import get_logger

logger = get_logger(__name__)

_ENVELOPE_ALG = "AES-256-GCM"
_AAD = b"compresor-pro:cloud-credentials:v1"


class CloudSecretStore:
    """Guarda tokens OAuth cifrados con AES-256-GCM en un archivo privado ``0o600``.

    - Cumple ISO/IEC 27001 A.8.24 (cifrado autenticado en reposo + permisos restrictivos).
    - Migra automáticamente archivos JSON heredados en texto plano al leerlos.
    - Nunca escribe secretos, claves ni tokens en logs ni en la base de datos SQL.
    """

    def __init__(self, db_dir: Path, *, master_secret: str | None = None) -> None:
        base_dir = db_dir.parent if db_dir.suffix == ".json" else db_dir
        self._path = (
            db_dir.resolve()
            if db_dir.suffix == ".json"
            else (base_dir / ".cloud_credentials.json").resolve()
        )
        self._key_file = (base_dir / ".session_secret").resolve()
        self._aes_key = self._derive_key(master_secret)
        self._lock = threading.Lock()
        self._cache_stat: tuple[int, int] | None = None
        self._cache_data: dict[str, Any] | None = None

    def _derive_key(self, master_secret: str | None) -> bytes:
        if master_secret:
            raw_master = master_secret.encode("utf-8")
        elif self._key_file.is_file() and len(self._key_file.read_bytes().strip()) >= 32:
            raw_master = self._key_file.read_bytes().strip()
        else:
            self._key_file.parent.mkdir(parents=True, exist_ok=True)
            raw_master = secrets.token_hex(32).encode("ascii")
            tmp = self._key_file.with_suffix(".tmp")
            tmp.write_bytes(raw_master)
            if os.name != "nt":
                os.chmod(tmp, 0o600)
            os.replace(tmp, self._key_file)
        return hashlib.sha256(b"compresor-cloud-secrets-v1:" + raw_master).digest()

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
                encrypted_at_rest=True,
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
            self._cache_stat = None
            self._cache_data = None
            return {}
        try:
            st = self._path.stat()
            sig = (st.st_mtime_ns, st.st_size)
            if self._cache_stat == sig and self._cache_data is not None:
                return dict(self._cache_data)

            raw = self._path.read_bytes()
            parsed = json_fast.loads(raw)
            if not isinstance(parsed, dict):
                return {}
            if parsed.get("alg") == _ENVELOPE_ALG and "nonce" in parsed and "ciphertext" in parsed:
                nonce = base64.b64decode(str(parsed["nonce"]))
                ciphertext = base64.b64decode(str(parsed["ciphertext"]))
                plaintext = AESGCM(self._aes_key).decrypt(nonce, ciphertext, _AAD)
                decrypted = json_fast.loads(plaintext)
                result = decrypted if isinstance(decrypted, dict) else {}
                self._cache_stat = sig
                self._cache_data = dict(result)
                return result

            # Migración transparente: cifrar inmediatamente archivos heredados en texto plano
            if parsed:
                self._write_all(parsed)
                logger.info(
                    "cloud_credentials_migrated_to_aes256gcm",
                    module_folder="app/storage/cloud",
                )
            return parsed
        except Exception as exc:
            logger.error(
                "cloud_credentials_read_failed",
                module_folder="app/storage/cloud",
                error=str(exc),
            )
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        plaintext = json_fast.dumps_bytes(data)
        nonce = os.urandom(12)
        ciphertext = AESGCM(self._aes_key).encrypt(nonce, plaintext, _AAD)
        envelope = {
            "v": 1,
            "alg": _ENVELOPE_ALG,
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        }
        tmp = self._path.with_suffix(".tmp")
        tmp.write_bytes(json_fast.dumps_bytes(envelope, indent=True))
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, self._path)
        st = self._path.stat()
        self._cache_stat = (st.st_mtime_ns, st.st_size)
        self._cache_data = dict(data)
