"""Proveedor independiente de almacenamiento para Google Drive (OAuth 2.0 + Resumable Upload)."""

from __future__ import annotations

import secrets
import time
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudBrowseResult,
    CloudNotConfiguredError,
    CloudProviderStatus,
    CloudQuotaInfo,
    CloudRemoteItem,
    CloudStorageProvider,
    CloudTransferError,
    CloudUploadResult,
)
from app.storage.cloud.secrets import CloudSecretStore

logger = get_logger(__name__)

_GDRIVE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GDRIVE_TOKEN_URL = "https://oauth2.googleapis.com/token"  # nosec B105  # noqa: S105
_GDRIVE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
_GDRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
_GDRIVE_ABOUT_URL = "https://www.googleapis.com/drive/v3/about?fields=storageQuota"
_GDRIVE_UPLOAD_URL = (
    "https://www.googleapis.com/upload/drive/v3/files"
    "?uploadType=resumable&fields=id,name,webViewLink"
)
_GDRIVE_SCOPE_MIN = "https://www.googleapis.com/auth/drive.file openid email"
_GDRIVE_SCOPE_READ = (
    "https://www.googleapis.com/auth/drive.file "
    "https://www.googleapis.com/auth/drive.readonly openid email"
)


class GoogleDriveProvider(CloudStorageProvider):
    """Conector independiente para Google Drive con permiso mínimo ``drive.file``."""

    def __init__(
        self,
        settings: Settings,
        secret_store: CloudSecretStore,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._secrets = secret_store
        self._external_client = http_client
        self._folder_cache: dict[tuple[str, tuple[str, ...]], tuple[float, str]] = {}

    @property
    def provider_id(self) -> str:
        return "gdrive"

    @property
    def display_name(self) -> str:
        return "Google Drive"

    def _is_configured(self) -> bool:
        return bool(self._settings.gdrive_client_id and self._settings.gdrive_client_secret)

    def get_status(self, *, actor: str = "local_user") -> CloudProviderStatus:
        creds = self._secrets.get(self.provider_id, actor=actor)
        connected = bool(creds and (creds.get("access_token") or creds.get("refresh_token")))
        email = str(creds.get("email")) if creds and creds.get("email") else None
        return CloudProviderStatus(
            provider_id=self.provider_id,
            display_name=self.display_name,
            auth_type="oauth2",
            configured=self._is_configured(),
            connected=connected,
            account_label=email,
            target_location=f"Google Drive / {self._settings.gdrive_folder_name}",
            required_env_vars=("COMPRESOR_GDRIVE_CLIENT_ID", "COMPRESOR_GDRIVE_CLIENT_SECRET"),
            notes="Permiso mínimo drive.file: solo accede a archivos subidos por Compresor Pro.",
        )

    def _oauth_scope(self) -> str:
        return _GDRIVE_SCOPE_READ if self._settings.gdrive_read_all_files else _GDRIVE_SCOPE_MIN

    def build_auth_url(self, *, login_hint: str | None = None) -> tuple[str, str]:
        if not self._is_configured():
            logger.warning(
                "gdrive_not_configured",
                module_folder="app/storage/cloud/gdrive",
                reason="Faltan COMPRESOR_GDRIVE_CLIENT_ID o COMPRESOR_GDRIVE_CLIENT_SECRET.",
            )
            raise CloudNotConfiguredError(
                "Google Drive no está configurado. Define COMPRESOR_GDRIVE_CLIENT_ID y "
                "COMPRESOR_GDRIVE_CLIENT_SECRET.",
                provider=self.provider_id,
                code="missing_credentials",
            )

        state = secrets.token_urlsafe(32)
        query_params: dict[str, str] = {
            "client_id": self._settings.gdrive_client_id or "",
            "redirect_uri": self._settings.gdrive_redirect_uri,
            "response_type": "code",
            "scope": self._oauth_scope(),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        if login_hint:
            query_params["login_hint"] = login_hint.strip()
        params = urlencode(query_params)
        logger.info(
            "gdrive_auth_url_created",
            module_folder="app/storage/cloud/gdrive",
            has_login_hint=bool(login_hint),
        )
        return f"{_GDRIVE_AUTH_URL}?{params}", state

    def handle_oauth_callback(
        self,
        *,
        code: str,
        state: str,
        expected_state: str,
        actor: str = "local_user",
    ) -> CloudProviderStatus:
        if not expected_state or not secrets.compare_digest(state, expected_state):
            logger.error(
                "gdrive_oauth_csrf_mismatch",
                module_folder="app/storage/cloud/gdrive",
                error="Estado CSRF inválido en callback de Google Drive.",
            )
            raise CloudAuthenticationError(
                "Validación de seguridad CSRF fallida en el callback de Google Drive.",
                provider=self.provider_id,
                code="invalid_csrf_state",
            )

        if not self._is_configured():
            raise CloudNotConfiguredError(
                "Google Drive no está configurado.",
                provider=self.provider_id,
                code="missing_credentials",
            )

        with self._client() as client:
            try:
                token_res = client.post(
                    _GDRIVE_TOKEN_URL,
                    data={
                        "code": code,
                        "client_id": self._settings.gdrive_client_id or "",
                        "client_secret": self._settings.gdrive_client_secret or "",
                        "redirect_uri": self._settings.gdrive_redirect_uri,
                        "grant_type": "authorization_code",
                    },
                )
            except httpx.HTTPError as exc:
                logger.error(
                    "gdrive_token_exchange_network_error",
                    module_folder="app/storage/cloud/gdrive",
                    error=str(exc),
                )
                raise CloudTransferError(
                    f"Error de red al autenticar con Google Drive: {exc}",
                    provider=self.provider_id,
                    code="network_error",
                    retryable=True,
                ) from exc

            if token_res.status_code != 200:
                logger.error(
                    "gdrive_token_exchange_failed",
                    module_folder="app/storage/cloud/gdrive",
                    status_code=token_res.status_code,
                    error="Google rechazó el intercambio de código OAuth.",
                )
                raise CloudAuthenticationError(
                    f"Google rechazó la autorización (HTTP {token_res.status_code}).",
                    provider=self.provider_id,
                    code="oauth_exchange_failed",
                )

            token_data: dict[str, Any] = token_res.json()
            access_token = str(token_data.get("access_token") or "")
            refresh_token = str(token_data.get("refresh_token") or "")
            expires_in = int(token_data.get("expires_in") or 3600)

            email = self._fetch_user_email(client, access_token)
            effective_actor = email.strip().lower() if email else actor
            existing = self._secrets.get(self.provider_id, actor=effective_actor) or {}
            preserved_refresh = refresh_token or str(existing.get("refresh_token") or "")
            cred_payload = {
                "access_token": access_token,
                "refresh_token": preserved_refresh,
                "expires_at": time.time() + expires_in - 60,
                "email": email,
            }
            self._secrets.set(self.provider_id, cred_payload, actor=effective_actor)
            if actor != effective_actor:
                self._secrets.set(self.provider_id, cred_payload, actor=actor)
            logger.info(
                "gdrive_connected",
                module_folder="app/storage/cloud/gdrive",
                account=email or "desconocido",
                actor=effective_actor,
                has_refresh_token=bool(preserved_refresh),
            )
            return self.get_status(actor=effective_actor)

    def disconnect(self, *, actor: str = "local_user") -> None:
        self._secrets.delete(self.provider_id, actor=actor)
        clean_actor = actor.strip().lower() or "local_user"
        for key in [k for k in self._folder_cache if k[0] == clean_actor]:
            self._folder_cache.pop(key, None)
        logger.info("gdrive_disconnected", module_folder="app/storage/cloud/gdrive", actor=actor)

    def upload_file(
        self,
        local_path: Path,
        *,
        remote_name: str | None = None,
        sha256_hex: str = "",
        actor: str = "local_user",
    ) -> CloudUploadResult:
        if not local_path.is_file():
            raise CloudTransferError(
                f"Archivo local inexistente para subir a Google Drive: {local_path}",
                provider=self.provider_id,
                code="local_file_missing",
            )

        start = time.perf_counter()
        file_size = local_path.stat().st_size
        target_name = Path(remote_name or local_path.name).name
        month_folder = datetime.now(UTC).strftime("%Y-%m")

        with self._client() as client:
            token = self._ensure_valid_access_token(client, actor=actor)
            folder_path = (self._settings.gdrive_folder_name, month_folder)
            cache_key = (actor.strip().lower() or "local_user", folder_path)
            cached = self._folder_cache.get(cache_key)
            now_mono = time.monotonic()
            folder_id: str | None
            if cached is not None and (now_mono - cached[0]) < 300.0:
                folder_id = cached[1]
            else:
                folder_id = self._ensure_folder_hierarchy(client, token, list(folder_path))
                if folder_id:
                    self._folder_cache[cache_key] = (now_mono, folder_id)
            session_uri = self._init_resumable_session(
                client, token, target_name, file_size, parent_id=folder_id
            )
            remote_meta = self._upload_chunks(client, session_uri, local_path, file_size)

        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        remote_id = str(remote_meta.get("id") or "unknown")
        web_url = (
            str(remote_meta["webViewLink"])
            if remote_meta.get("webViewLink")
            else (
                f"https://drive.google.com/file/d/{remote_id}/view"
                if remote_id != "unknown"
                else None
            )
        )
        remote_path = f"{self._settings.gdrive_folder_name}/{month_folder}/{target_name}"
        logger.info(
            "gdrive_upload_succeeded",
            module_folder="app/storage/cloud/gdrive",
            file_path=str(local_path),
            filename=target_name,
            remote_id=remote_id,
            remote_path=remote_path,
            uploaded_bytes=file_size,
            duration_ms=duration_ms,
        )
        return CloudUploadResult(
            provider_id=self.provider_id,
            remote_id=remote_id,
            remote_path=remote_path,
            filename=target_name,
            uploaded_bytes=file_size,
            sha256_local=sha256_hex,
            duration_ms=duration_ms,
            web_url=web_url,
        )

    def get_quota(self, *, actor: str = "local_user") -> CloudQuotaInfo:
        if not self.get_status(actor=actor).connected:
            return CloudQuotaInfo(provider_id=self.provider_id, available=False)
        try:
            with self._client() as client:
                token = self._ensure_valid_access_token(client, actor=actor)
                res = client.get(_GDRIVE_ABOUT_URL, headers={"Authorization": f"Bearer {token}"})
            if res.status_code != 200:
                return CloudQuotaInfo(provider_id=self.provider_id, available=False)
            quota = res.json().get("storageQuota") or {}
            used = int(quota.get("usage") or 0)
            total = int(quota.get("limit") or 0)
            free = max(0, total - used) if total > 0 else 0
            used_pct = round((used / total) * 100.0, 1) if total > 0 else 0.0
            return CloudQuotaInfo(
                provider_id=self.provider_id,
                available=total > 0 or used > 0,
                used_bytes=used,
                total_bytes=total,
                free_bytes=free,
                used_pct=min(100.0, used_pct),
            )
        except Exception as exc:
            logger.warning(
                "gdrive_quota_fetch_failed",
                module_folder="app/storage/cloud/gdrive",
                actor=actor,
                error=str(exc),
            )
            return CloudQuotaInfo(provider_id=self.provider_id, available=False)

    def list_items(
        self,
        *,
        folder_id: str | None = None,
        search: str | None = None,
        actor: str = "local_user",
    ) -> CloudBrowseResult:
        scope_note = (
            "Exploración completa de tu Google Drive (solo lectura sobre tus carpetas existentes "
            "+ escritura únicamente en archivos subidos por Compresor Pro)."
            if self._settings.gdrive_read_all_files
            else (
                "Por seguridad (permiso mínimo drive.file), solo se muestran carpetas y "
                "documentos creados o respaldados por Compresor Pro en tu Google Drive."
            )
        )
        if not self._is_configured():
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                scope_note=scope_note,
                error_message=(
                    "Google Drive aún no está configurado en el servidor. Define "
                    "COMPRESOR_GDRIVE_CLIENT_ID y COMPRESOR_GDRIVE_CLIENT_SECRET en .env."
                ),
            )
        if not self.get_status(actor=actor).connected:
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                scope_note=scope_note,
                error_message=(
                    "No se puede acceder a las carpetas de Google Drive: tu cuenta no está "
                    "conectada. Conéctala primero con tu correo."
                ),
            )
        try:
            with self._client() as client:
                token = self._ensure_valid_access_token(client, actor=actor)
                headers = {"Authorization": f"Bearer {token}"}
                clean_search = (search or "").strip()
                if clean_search:
                    safe_q = clean_search.replace("'", "\\'")
                    query = f"name contains '{safe_q}' and trashed=false"
                elif folder_id:
                    query = f"'{folder_id}' in parents and trashed=false"
                elif self._settings.gdrive_read_all_files:
                    query = "'root' in parents and trashed=false"
                else:
                    query = "trashed=false"
                res = client.get(
                    _GDRIVE_FILES_URL,
                    params={
                        "q": query,
                        "fields": "files(id,name,mimeType,size,modifiedTime,webViewLink)",
                        "orderBy": "folder,modifiedTime desc",
                        "pageSize": 100,
                    },
                    headers=headers,
                )
            if res.status_code in {401, 403}:
                google_detail = ""
                google_reason = ""
                try:
                    err_obj = res.json().get("error") or {}
                    google_detail = str(err_obj.get("message") or "")
                    errs = err_obj.get("errors") or []
                    if errs and isinstance(errs, list):
                        google_reason = str(errs[0].get("reason") or "")
                except Exception:
                    google_detail = ""
                logger.warning(
                    "gdrive_browse_denied",
                    module_folder="app/storage/cloud/gdrive",
                    actor=actor,
                    status_code=res.status_code,
                    google_reason=google_reason,
                    google_detail=google_detail,
                )
                if google_reason == "accessNotConfigured" or "has not been used" in google_detail:
                    friendly = (
                        "La API de Google Drive no está habilitada en tu proyecto de Google Cloud. "
                        "Activa 'Google Drive API' en Google Cloud Console → APIs y servicios → "
                        "Biblioteca y espera 1 minuto."
                    )
                elif google_reason == "insufficientPermissions" or "Insufficient" in google_detail:
                    friendly = (
                        "Falta marcar la casilla de permiso de lectura en la pantalla de Google. "
                        "Pulsa 'Conectar / Autorizar Google Drive' y marca las casillas de Drive."
                    )
                else:
                    friendly = (
                        "No se puede acceder a las carpetas de Google Drive "
                        f"(HTTP {res.status_code}). "
                        + (google_detail or "Verifica los permisos o reconecta tu cuenta.")
                    )
                return CloudBrowseResult(
                    provider_id=self.provider_id,
                    accessible=False,
                    folder_id=folder_id,
                    scope_note=scope_note,
                    error_message=friendly,
                )
            if res.status_code != 200:
                return CloudBrowseResult(
                    provider_id=self.provider_id,
                    accessible=False,
                    folder_id=folder_id,
                    scope_note=scope_note,
                    error_message=(
                        f"No se puede acceder a las carpetas de Google Drive "
                        f"(HTTP {res.status_code})."
                    ),
                )

            raw_files = res.json().get("files") or []
            items: list[CloudRemoteItem] = []
            for entry in raw_files:
                mime = str(entry.get("mimeType") or "")
                is_folder = mime == "application/vnd.google-apps.folder"
                fid = str(entry.get("id") or "")
                web_url = (
                    str(entry["webViewLink"])
                    if entry.get("webViewLink")
                    else (
                        f"https://drive.google.com/drive/folders/{fid}"
                        if is_folder and fid
                        else (f"https://drive.google.com/file/d/{fid}/view" if fid else None)
                    )
                )
                items.append(
                    CloudRemoteItem(
                        id=fid,
                        name=str(entry.get("name") or "(sin nombre)"),
                        is_folder=is_folder,
                        mime_type=mime,
                        size_bytes=int(entry.get("size") or 0),
                        modified_at=str(entry["modifiedTime"])
                        if entry.get("modifiedTime")
                        else None,
                        web_url=web_url,
                    )
                )
            items.sort(key=lambda it: (not it.is_folder, it.name.lower()))
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=True,
                folder_id=folder_id,
                folder_name=self._settings.gdrive_folder_name if not folder_id else "Carpeta",
                items=tuple(items),
                scope_note=scope_note,
            )
        except Exception as exc:
            logger.error(
                "gdrive_browse_failed",
                module_folder="app/storage/cloud/gdrive",
                actor=actor,
                error=str(exc),
            )
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                folder_id=folder_id,
                scope_note=scope_note,
                error_message=f"No se puede acceder a las carpetas de Google Drive: {exc}",
            )

    def download_file(
        self,
        *,
        remote_id: str,
        dest_path: Path,
        actor: str = "local_user",
    ) -> tuple[Path, str]:
        with self._client() as client:
            token = self._ensure_valid_access_token(client, actor=actor)
            headers = {"Authorization": f"Bearer {token}"}
            meta_res = client.get(
                f"{_GDRIVE_FILES_URL}/{remote_id}",
                params={"fields": "id,name,mimeType,size"},
                headers=headers,
            )
            if meta_res.status_code in {401, 403}:
                raise CloudAuthenticationError(
                    "Permiso denegado para descargar este documento de Google Drive. "
                    "Reconecta tu cuenta para autorizar lectura.",
                    provider=self.provider_id,
                    code="download_denied",
                )
            if meta_res.status_code != 200:
                raise CloudTransferError(
                    f"No se encontró el documento en Google Drive (HTTP {meta_res.status_code}).",
                    provider=self.provider_id,
                    code="download_meta_failed",
                )
            meta = meta_res.json()
            mime = str(meta.get("mimeType") or "")
            if mime.startswith("application/vnd.google-apps."):
                raise CloudTransferError(
                    "Los documentos nativos de Google Docs/Sheets/Slides deben exportarse "
                    "primero a PDF, DOCX o XLSX desde Drive.",
                    provider=self.provider_id,
                    code="google_native_doc",
                )
            filename = Path(str(meta.get("name") or f"drive_{remote_id}")).name
            media_res = client.get(
                f"{_GDRIVE_FILES_URL}/{remote_id}",
                params={"alt": "media"},
                headers=headers,
            )
            if media_res.status_code != 200:
                raise CloudTransferError(
                    f"Error descargando documento de Google Drive (HTTP {media_res.status_code}).",
                    provider=self.provider_id,
                    code="download_failed",
                )
            if len(media_res.content) > self._settings.max_file_size_bytes:
                raise CloudTransferError(
                    f"El archivo supera el límite máximo permitido "
                    f"({self._settings.max_file_size_mb} MB).",
                    provider=self.provider_id,
                    code="file_too_large",
                )
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(media_res.content)

        logger.info(
            "gdrive_download_succeeded",
            module_folder="app/storage/cloud/gdrive",
            remote_id=remote_id,
            filename=filename,
            actor=actor,
        )
        return dest_path, filename

    def _ensure_folder_hierarchy(
        self, client: httpx.Client, token: str, folder_names: list[str]
    ) -> str | None:
        parent_id: str | None = None
        for name in folder_names:
            clean = name.strip()
            if not clean:
                continue
            parent_id = self._find_or_create_folder(client, token, clean, parent_id=parent_id)
            if parent_id is None:
                return None
        return parent_id

    @staticmethod
    def _find_or_create_folder(
        client: httpx.Client, token: str, name: str, *, parent_id: str | None = None
    ) -> str | None:
        safe_name = name.replace("'", "\\'")
        query_parts = [
            "mimeType='application/vnd.google-apps.folder'",
            f"name='{safe_name}'",
            "trashed=false",
        ]
        if parent_id:
            query_parts.append(f"'{parent_id}' in parents")
        headers = {"Authorization": f"Bearer {token}"}
        try:
            res = client.get(
                _GDRIVE_FILES_URL,
                params={"q": " and ".join(query_parts), "fields": "files(id,name)", "pageSize": 1},
                headers=headers,
            )
            if res.status_code == 200:
                files = res.json().get("files") or []
                if files and files[0].get("id"):
                    return str(files[0]["id"])
            body: dict[str, Any] = {
                "name": name,
                "mimeType": "application/vnd.google-apps.folder",
            }
            if parent_id:
                body["parents"] = [parent_id]
            create_res = client.post(_GDRIVE_FILES_URL, headers=headers, json=body)
            if create_res.status_code in {200, 201}:
                folder_id = create_res.json().get("id")
                return str(folder_id) if folder_id else None
        except Exception:
            return None
        return None

    def _ensure_valid_access_token(self, client: httpx.Client, *, actor: str = "local_user") -> str:
        creds = self._secrets.get(self.provider_id, actor=actor)
        if not creds:
            raise CloudAuthenticationError(
                "Google Drive no está conectado. Inicia sesión desde Configuración.",
                provider=self.provider_id,
                code="not_connected",
            )
        access_token = str(creds.get("access_token") or "")
        expires_at = float(creds.get("expires_at") or 0)
        if access_token and time.time() < expires_at:
            return access_token

        refresh_token = str(creds.get("refresh_token") or "")
        if not refresh_token or not self._is_configured():
            raise CloudAuthenticationError(
                "La sesión de Google Drive expiró y no hay refresh_token válido. Reconecta.",
                provider=self.provider_id,
                code="token_expired",
            )

        res = client.post(
            _GDRIVE_TOKEN_URL,
            data={
                "client_id": self._settings.gdrive_client_id or "",
                "client_secret": self._settings.gdrive_client_secret or "",
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if res.status_code != 200:
            logger.error(
                "gdrive_token_refresh_failed",
                module_folder="app/storage/cloud/gdrive",
                status_code=res.status_code,
            )
            raise CloudAuthenticationError(
                "No se pudo renovar el token de Google Drive. Vuelve a conectar tu cuenta.",
                provider=self.provider_id,
                code="refresh_failed",
            )
        refreshed = res.json()
        new_token = str(refreshed.get("access_token") or "")
        creds["access_token"] = new_token
        creds["expires_at"] = time.time() + int(refreshed.get("expires_in") or 3600) - 60
        self._secrets.set(self.provider_id, creds, actor=actor)
        logger.info("gdrive_token_refreshed", module_folder="app/storage/cloud/gdrive", actor=actor)
        return new_token

    def _init_resumable_session(
        self,
        client: httpx.Client,
        token: str,
        filename: str,
        file_size: int,
        *,
        parent_id: str | None = None,
    ) -> str:
        metadata: dict[str, Any] = {"name": filename}
        if parent_id:
            metadata["parents"] = [parent_id]
        res = client.post(
            _GDRIVE_UPLOAD_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "X-Upload-Content-Length": str(file_size),
                "Content-Type": "application/json; charset=UTF-8",
            },
            json=metadata,
        )
        if res.status_code in {401, 403}:
            detail = ""
            try:
                detail = str((res.json().get("error") or {}).get("message") or "")
            except Exception:
                detail = ""
            raise CloudAuthenticationError(
                f"Permiso denegado en Google Drive (HTTP {res.status_code})."
                + (f" {detail}" if detail else ""),
                provider=self.provider_id,
                code="auth_denied",
            )
        location = res.headers.get("location")
        if res.status_code not in {200, 201} or not location:
            raise CloudTransferError(
                f"Google Drive no inició sesión resumable (HTTP {res.status_code}).",
                provider=self.provider_id,
                code="session_init_failed",
                retryable=res.status_code in {429, 500, 502, 503, 504},
            )
        return str(location)

    def _upload_chunks(
        self, client: httpx.Client, session_uri: str, local_path: Path, file_size: int
    ) -> dict[str, Any]:
        chunk_size = self._settings.cloud_chunk_size_bytes
        offset = 0
        last_body: dict[str, Any] = {}

        with local_path.open("rb") as handle:
            while offset < file_size or (file_size == 0 and offset == 0):
                chunk = handle.read(chunk_size)
                end = offset + len(chunk) - 1
                headers = (
                    {"Content-Range": f"bytes {offset}-{end}/{file_size}"}
                    if file_size > 0
                    else {"Content-Length": "0"}
                )
                res = self._put_with_retry(client, session_uri, chunk, headers)
                if res.status_code in {200, 201}:
                    last_body = res.json() if res.content else {}
                    break
                if res.status_code != 308:
                    raise CloudTransferError(
                        f"Error subiendo bloque a Google Drive (HTTP {res.status_code}).",
                        provider=self.provider_id,
                        code="chunk_upload_failed",
                        retryable=res.status_code in {429, 500, 502, 503, 504},
                    )
                offset += len(chunk)
                if file_size == 0:
                    break
        return last_body

    def _put_with_retry(
        self, client: httpx.Client, url: str, content: bytes, headers: dict[str, str]
    ) -> httpx.Response:
        attempts = self._settings.cloud_max_retries + 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                res = client.put(url, content=content, headers=headers)
                if res.status_code not in {429, 500, 502, 503, 504} or attempt == attempts - 1:
                    return res
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt == attempts - 1:
                    raise CloudTransferError(
                        f"Fallo de red subiendo a Google Drive tras {attempts} intentos: {exc}",
                        provider=self.provider_id,
                        code="network_retry_exhausted",
                        retryable=True,
                    ) from exc
            time.sleep(0.2 * (attempt + 1))
        raise CloudTransferError(
            f"Error inesperado de transferencia en Google Drive: {last_exc}",
            provider=self.provider_id,
            code="transfer_error",
        )

    @staticmethod
    def _fetch_user_email(client: httpx.Client, token: str) -> str | None:
        try:
            res = client.get(_GDRIVE_USERINFO_URL, headers={"Authorization": f"Bearer {token}"})
            if res.status_code == 200:
                email = res.json().get("email")
                return str(email) if email else None
        except Exception:
            return None
        return None

    def _client(self) -> AbstractContextManager[httpx.Client]:
        if self._external_client is not None:
            return nullcontext(self._external_client)
        return httpx.Client(timeout=self._settings.cloud_timeout_seconds)
