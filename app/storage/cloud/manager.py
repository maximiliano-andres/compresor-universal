"""Orquestador independiente de proveedores de almacenamiento en la nube."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from app.audit.engine import AuditEngine
from app.core.config import Settings
from app.core.enums import AuditAction
from app.core.logging import get_logger
from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudBrowseResult,
    CloudNotConfiguredError,
    CloudProviderStatus,
    CloudQuotaInfo,
    CloudStorageError,
    CloudStorageProvider,
    CloudUploadResult,
)
from app.storage.cloud.gdrive.provider import GoogleDriveProvider
from app.storage.cloud.onedrive.provider import OneDriveProvider
from app.storage.cloud.registry import CloudUploadRegistry
from app.storage.cloud.s3.provider import S3StorageProvider
from app.storage.cloud.secrets import CloudSecretStore

logger = get_logger(__name__)

_STATE_TTL_SECONDS = 600.0


_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CloudStorageManager:
    """Gestiona los 3 proveedores independientes (Google Drive, OneDrive, S3) con auditoría."""

    def __init__(
        self,
        settings: Settings,
        audit: AuditEngine | None = None,
        providers: dict[str, CloudStorageProvider] | None = None,
    ) -> None:
        self._settings = settings
        self._audit = audit
        self._secrets = CloudSecretStore(
            settings.resolved_db_dir, master_secret=settings.auth_session_secret
        )
        self._registry = CloudUploadRegistry(settings.resolved_db_dir)
        # state -> (provider_id, actor, expires_at) para soportar múltiples usuarios simultáneos
        self._pending_states: dict[str, tuple[str, str, float]] = {}

        if providers is not None:
            self._providers = dict(providers)
        else:
            self._providers = {
                "gdrive": GoogleDriveProvider(settings, self._secrets),
                "onedrive": OneDriveProvider(settings, self._secrets),
                "s3": S3StorageProvider(settings),
            }

    def list_statuses(self, *, actor: str = "local_user") -> list[CloudProviderStatus]:
        return [provider.get_status(actor=actor) for provider in self._providers.values()]

    def list_quotas(self, *, actor: str = "local_user") -> list[CloudQuotaInfo]:
        return [provider.get_quota(actor=actor) for provider in self._providers.values()]

    def list_uploads_by_job(self, *, actor: str = "local_user") -> dict[str, list[dict[str, Any]]]:
        return self._registry.list_by_job_for_actor(actor=actor)

    def browse_provider(
        self,
        provider_id: str,
        *,
        folder_id: str | None = None,
        search: str | None = None,
        actor: str = "local_user",
    ) -> CloudBrowseResult:
        provider = self.get_provider(provider_id)
        return provider.list_items(folder_id=folder_id, search=search, actor=actor)

    def download_from_provider(
        self,
        provider_id: str,
        *,
        remote_id: str,
        dest_path: Path,
        actor: str = "local_user",
    ) -> tuple[Path, str]:
        provider = self.get_provider(provider_id)
        return provider.download_file(remote_id=remote_id, dest_path=dest_path, actor=actor)

    def get_provider(self, provider_id: str) -> CloudStorageProvider:
        provider = self._providers.get(provider_id)
        if provider is None:
            raise CloudNotConfiguredError(
                f"Proveedor de nube desconocido: '{provider_id}'.",
                provider=provider_id,
                code="unknown_provider",
            )
        return provider

    def start_oauth(
        self,
        provider_id: str,
        *,
        login_hint: str | None = None,
        actor: str = "local_user",
    ) -> str:
        clean_hint = login_hint.strip() if login_hint else None
        if clean_hint and not _EMAIL_RE.match(clean_hint):
            logger.warning(
                "cloud_invalid_login_hint",
                module_folder="app/storage/cloud",
                provider=provider_id,
                actor=actor,
            )
            raise CloudAuthenticationError(
                "Ingresa un correo electrónico válido para iniciar la conexión.",
                provider=provider_id,
                code="invalid_email",
            )
        provider = self.get_provider(provider_id)
        auth_url, state = provider.build_auth_url(login_hint=clean_hint)
        self._prune_expired_states()
        self._pending_states[state] = (provider_id, actor, time.monotonic() + _STATE_TTL_SECONDS)
        return auth_url

    def _prune_expired_states(self) -> None:
        now = time.monotonic()
        expired = [k for k, (_, _, exp) in self._pending_states.items() if now > exp]
        for k in expired:
            self._pending_states.pop(k, None)

    def complete_oauth(
        self,
        provider_id: str,
        *,
        code: str,
        state: str,
        actor: str | None = None,
    ) -> CloudProviderStatus:
        provider = self.get_provider(provider_id)
        stored = self._pending_states.pop(state, None)
        if stored is None or time.monotonic() > stored[2] or stored[0] != provider_id:
            logger.error(
                "cloud_oauth_state_expired",
                module_folder="app/storage/cloud",
                provider=provider_id,
                error="Estado OAuth inexistente, expirado o de otro proveedor.",
            )
            raise CloudAuthenticationError(
                "La sesión de autorización OAuth expiró o no existe. Inicia la conexión de nuevo.",
                provider=provider_id,
                code="expired_csrf_state",
            )
        resolved_actor = actor or stored[1]
        status = provider.handle_oauth_callback(
            code=code, state=state, expected_state=state, actor=resolved_actor
        )
        if self._audit is not None:
            self._audit.log(
                action=AuditAction.REGISTER,
                outcome="cloud_connected",
                actor=resolved_actor,
                technique=f"cloud_oauth_{provider_id}",
                metadata={"provider": provider_id, "account": status.account_label},
            )
        return status

    def disconnect(self, provider_id: str, *, actor: str = "local_user") -> CloudProviderStatus:
        provider = self.get_provider(provider_id)
        provider.disconnect(actor=actor)
        if self._audit is not None:
            self._audit.log(
                action=AuditAction.SKIP,
                outcome="cloud_disconnected",
                actor=actor,
                technique=f"cloud_disconnect_{provider_id}",
                metadata={"provider": provider_id},
            )
        return provider.get_status(actor=actor)

    def upload_validated_file(
        self,
        provider_id: str,
        *,
        local_path: Path,
        sha256_hex: str,
        remote_name: str | None = None,
        actor: str = "local_user",
        job_id: str | None = None,
        allow_duplicate: bool = False,
    ) -> CloudUploadResult:
        provider = self.get_provider(provider_id)

        if not allow_duplicate and sha256_hex:
            existing = self._registry.find_by_sha256(provider_id, actor, sha256_hex)
            if existing is not None:
                if job_id:
                    self._registry.record(existing, actor=actor, job_id=job_id)
                logger.info(
                    "cloud_upload_deduplicated",
                    module_folder=f"app/storage/cloud/{provider_id}",
                    provider=provider_id,
                    actor=actor,
                    remote_id=existing.remote_id,
                )
                return existing

        try:
            result = provider.upload_file(
                local_path, remote_name=remote_name, sha256_hex=sha256_hex, actor=actor
            )
        except CloudStorageError as exc:
            logger.error(
                "cloud_upload_failed",
                module_folder=f"app/storage/cloud/{provider_id}",
                provider=provider_id,
                file_path=str(local_path),
                error=str(exc),
                error_code=exc.code,
                retryable=exc.retryable,
            )
            if self._audit is not None:
                self._audit.log(
                    action=AuditAction.ERROR,
                    outcome="cloud_upload_failed",
                    actor=actor,
                    job_id=job_id,
                    file_path=str(local_path),
                    technique=f"cloud_upload_{provider_id}",
                    errors=(str(exc),),
                )
            raise

        self._registry.record(result, actor=actor, job_id=job_id)

        if self._audit is not None:
            self._audit.log(
                action=AuditAction.PUBLISH,
                outcome="cloud_uploaded",
                actor=actor,
                job_id=job_id,
                file_path=str(local_path),
                technique=f"cloud_upload_{provider_id}",
                hash_after=sha256_hex or None,
                metadata={
                    "provider": provider_id,
                    "remote_id": result.remote_id,
                    "remote_path": result.remote_path,
                    "web_url": result.web_url,
                },
            )
        return result

    def record_job_upload(
        self,
        result: CloudUploadResult,
        *,
        actor: str = "local_user",
        job_id: str,
    ) -> None:
        """Asocia una subida cloud (p. ej. un lote ZIP) a un ``job_id`` específico."""
        self._registry.record(result, actor=actor, job_id=job_id)
