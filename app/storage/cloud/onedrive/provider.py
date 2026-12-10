"""Conector independiente para Microsoft OneDrive (Graph API + Upload Session)."""

from __future__ import annotations

import secrets
import time
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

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

_GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_ONEDRIVE_SCOPE_MIN = "Files.ReadWrite.AppFolder offline_access User.Read"
_ONEDRIVE_SCOPE_READ = "Files.ReadWrite.AppFolder Files.Read offline_access User.Read"


class OneDriveProvider(CloudStorageProvider):
    """Conector independiente para OneDrive / Microsoft 365 con carpeta aislada ``AppFolder``."""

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

    @property
    def provider_id(self) -> str:
        return "onedrive"

    @property
    def display_name(self) -> str:
        return "Microsoft OneDrive"

    def _is_configured(self) -> bool:
        return bool(self._settings.onedrive_client_id and self._settings.onedrive_client_secret)

    def _auth_endpoint(self) -> str:
        tenant = self._settings.onedrive_tenant_id
        return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize"

    def _token_endpoint(self) -> str:
        tenant = self._settings.onedrive_tenant_id
        return f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token"

    def get_status(self, *, actor: str = "local_user") -> CloudProviderStatus:
        creds = self._secrets.get(self.provider_id, actor=actor)
        connected = bool(creds and (creds.get("access_token") or creds.get("refresh_token")))
        account = str(creds.get("email")) if creds and creds.get("email") else None
        return CloudProviderStatus(
            provider_id=self.provider_id,
            display_name=self.display_name,
            auth_type="oauth2",
            configured=self._is_configured(),
            connected=connected,
            account_label=account,
            target_location=f"OneDrive / Apps / {self._settings.onedrive_folder_name}",
            required_env_vars=(
                "COMPRESOR_ONEDRIVE_CLIENT_ID",
                "COMPRESOR_ONEDRIVE_CLIENT_SECRET",
            ),
            notes=(
                "Permiso mínimo Files.ReadWrite.AppFolder: aislado a la carpeta propia de la app."
            ),
        )

    def _oauth_scope(self) -> str:
        return (
            _ONEDRIVE_SCOPE_READ if self._settings.onedrive_read_all_files else _ONEDRIVE_SCOPE_MIN
        )

    def build_auth_url(self, *, login_hint: str | None = None) -> tuple[str, str]:
        if not self._is_configured():
            logger.warning(
                "onedrive_not_configured",
                module_folder="app/storage/cloud/onedrive",
                reason="Faltan COMPRESOR_ONEDRIVE_CLIENT_ID o COMPRESOR_ONEDRIVE_CLIENT_SECRET.",
            )
            raise CloudNotConfiguredError(
                "Microsoft OneDrive no está configurado. Define COMPRESOR_ONEDRIVE_CLIENT_ID "
                "y COMPRESOR_ONEDRIVE_CLIENT_SECRET.",
                provider=self.provider_id,
                code="missing_credentials",
            )

        state = secrets.token_urlsafe(32)
        query_params: dict[str, str] = {
            "client_id": self._settings.onedrive_client_id or "",
            "redirect_uri": self._settings.onedrive_redirect_uri,
            "response_type": "code",
            "scope": self._oauth_scope(),
            "response_mode": "query",
            "prompt": "consent",
            "state": state,
        }
        if login_hint:
            query_params["login_hint"] = login_hint.strip()
        params = urlencode(query_params)
        logger.info(
            "onedrive_auth_url_created",
            module_folder="app/storage/cloud/onedrive",
            has_login_hint=bool(login_hint),
        )
        return f"{self._auth_endpoint()}?{params}", state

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
                "onedrive_oauth_csrf_mismatch",
                module_folder="app/storage/cloud/onedrive",
                error="Estado CSRF inválido en callback de OneDrive.",
            )
            raise CloudAuthenticationError(
                "Validación de seguridad CSRF fallida en el callback de OneDrive.",
                provider=self.provider_id,
                code="invalid_csrf_state",
            )

        if not self._is_configured():
            raise CloudNotConfiguredError(
                "OneDrive no está configurado.",
                provider=self.provider_id,
                code="missing_credentials",
            )

        with self._client() as client:
            try:
                res = client.post(
                    self._token_endpoint(),
                    data={
                        "client_id": self._settings.onedrive_client_id or "",
                        "client_secret": self._settings.onedrive_client_secret or "",
                        "code": code,
                        "redirect_uri": self._settings.onedrive_redirect_uri,
                        "grant_type": "authorization_code",
                        "scope": self._oauth_scope(),
                    },
                )
            except httpx.HTTPError as exc:
                logger.error(
                    "onedrive_token_exchange_network_error",
                    module_folder="app/storage/cloud/onedrive",
                    error=str(exc),
                )
                raise CloudTransferError(
                    f"Error de red autenticando con Microsoft OneDrive: {exc}",
                    provider=self.provider_id,
                    code="network_error",
                    retryable=True,
                ) from exc

            if res.status_code != 200:
                logger.error(
                    "onedrive_token_exchange_failed",
                    module_folder="app/storage/cloud/onedrive",
                    status_code=res.status_code,
                )
                raise CloudAuthenticationError(
                    f"Microsoft rechazó la autorización (HTTP {res.status_code}).",
                    provider=self.provider_id,
                    code="oauth_exchange_failed",
                )

            token_data: dict[str, Any] = res.json()
            access_token = str(token_data.get("access_token") or "")
            refresh_token = str(token_data.get("refresh_token") or "")
            expires_in = int(token_data.get("expires_in") or 3600)

            email = self._fetch_user_principal(client, access_token)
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
                "onedrive_connected",
                module_folder="app/storage/cloud/onedrive",
                account=email or "desconocido",
                actor=effective_actor,
                has_refresh_token=bool(preserved_refresh),
            )
            return self.get_status(actor=effective_actor)

    def disconnect(self, *, actor: str = "local_user") -> None:
        self._secrets.delete(self.provider_id, actor=actor)
        logger.info(
            "onedrive_disconnected", module_folder="app/storage/cloud/onedrive", actor=actor
        )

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
                f"Archivo local inexistente para subir a OneDrive: {local_path}",
                provider=self.provider_id,
                code="local_file_missing",
            )

        start = time.perf_counter()
        file_size = local_path.stat().st_size
        target_name = Path(remote_name or local_path.name).name
        month_folder = datetime.now(UTC).strftime("%Y-%m")
        safe_remote = quote(
            f"{self._settings.onedrive_folder_name}/{month_folder}/{target_name}", safe="/"
        )

        with self._client() as client:
            token = self._ensure_valid_access_token(client, actor=actor)
            upload_url = self._create_upload_session(client, token, safe_remote)
            remote_meta = self._upload_chunks(client, upload_url, local_path, file_size)

        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        remote_id = str(remote_meta.get("id") or "unknown")
        web_url = str(remote_meta["webUrl"]) if remote_meta.get("webUrl") else None
        remote_path = f"Apps/{self._settings.onedrive_folder_name}/{month_folder}/{target_name}"
        logger.info(
            "onedrive_upload_succeeded",
            module_folder="app/storage/cloud/onedrive",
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
                res = client.get(
                    f"{_GRAPH_BASE}/me/drive?$select=quota",
                    headers={"Authorization": f"Bearer {token}"},
                )
            if res.status_code != 200:
                return CloudQuotaInfo(provider_id=self.provider_id, available=False)
            quota = res.json().get("quota") or {}
            used = int(quota.get("used") or 0)
            total = int(quota.get("total") or 0)
            free = int(quota.get("remaining") or max(0, total - used))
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
                "onedrive_quota_fetch_failed",
                module_folder="app/storage/cloud/onedrive",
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
            "Exploración completa de tu OneDrive (solo lectura en tus carpetas existentes + "
            "escritura en la carpeta propia de Compresor Pro)."
            if self._settings.onedrive_read_all_files
            else (
                "Por seguridad (permiso mínimo Files.ReadWrite.AppFolder), solo se muestran "
                "carpetas y documentos dentro de la carpeta aislada de Compresor Pro."
            )
        )
        if not self._is_configured():
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                scope_note=scope_note,
                error_message=(
                    "Microsoft OneDrive aún no está configurado en el servidor. Define "
                    "COMPRESOR_ONEDRIVE_CLIENT_ID y COMPRESOR_ONEDRIVE_CLIENT_SECRET en .env."
                ),
            )
        if not self.get_status(actor=actor).connected:
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                scope_note=scope_note,
                error_message=(
                    "No se puede acceder a las carpetas de Microsoft OneDrive: tu cuenta no está "
                    "conectada. Conéctala primero con tu correo."
                ),
            )
        try:
            with self._client() as client:
                token = self._ensure_valid_access_token(client, actor=actor)
                clean_search = (search or "").strip()
                if clean_search:
                    safe_q = quote(clean_search.replace("'", "''"), safe="")
                    endpoint = f"{_GRAPH_BASE}/me/drive/root/search(q='{safe_q}')"
                elif folder_id:
                    endpoint = f"{_GRAPH_BASE}/me/drive/items/{quote(folder_id, safe='')}/children"
                elif self._settings.onedrive_read_all_files:
                    endpoint = f"{_GRAPH_BASE}/me/drive/root/children"
                else:
                    endpoint = f"{_GRAPH_BASE}/me/drive/special/approot/children"
                res = client.get(
                    endpoint,
                    params={
                        "$select": "id,name,size,lastModifiedDateTime,webUrl,folder,file",
                        "$top": 100,
                    },
                    headers={"Authorization": f"Bearer {token}"},
                )
            if res.status_code in {401, 403}:
                graph_msg = ""
                try:
                    graph_msg = str((res.json().get("error") or {}).get("message") or "")
                except Exception:
                    graph_msg = ""
                logger.warning(
                    "onedrive_browse_denied",
                    module_folder="app/storage/cloud/onedrive",
                    actor=actor,
                    status_code=res.status_code,
                    graph_message=graph_msg,
                )
                return CloudBrowseResult(
                    provider_id=self.provider_id,
                    accessible=False,
                    folder_id=folder_id,
                    scope_note=scope_note,
                    error_message=(
                        "No se puede acceder a las carpetas de Microsoft OneDrive "
                        f"(HTTP {res.status_code}). "
                        + (graph_msg or "Verifica los permisos o reconecta tu cuenta.")
                    ),
                )
            if res.status_code != 200:
                return CloudBrowseResult(
                    provider_id=self.provider_id,
                    accessible=False,
                    folder_id=folder_id,
                    scope_note=scope_note,
                    error_message=(
                        "No se puede acceder a las carpetas de Microsoft OneDrive "
                        f"(HTTP {res.status_code})."
                    ),
                )

            raw_items = res.json().get("value") or []
            items: list[CloudRemoteItem] = []
            for entry in raw_items:
                is_folder = "folder" in entry and entry["folder"] is not None
                file_meta = entry.get("file") or {}
                mime = (
                    "application/vnd.onedrive.folder"
                    if is_folder
                    else str(file_meta.get("mimeType") or "")
                )
                items.append(
                    CloudRemoteItem(
                        id=str(entry.get("id") or ""),
                        name=str(entry.get("name") or "(sin nombre)"),
                        is_folder=is_folder,
                        mime_type=mime,
                        size_bytes=int(entry.get("size") or 0),
                        modified_at=str(entry["lastModifiedDateTime"])
                        if entry.get("lastModifiedDateTime")
                        else None,
                        web_url=str(entry["webUrl"]) if entry.get("webUrl") else None,
                    )
                )
            items.sort(key=lambda it: (not it.is_folder, it.name.lower()))
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=True,
                folder_id=folder_id,
                folder_name=self._settings.onedrive_folder_name if not folder_id else "Carpeta",
                items=tuple(items),
                scope_note=scope_note,
            )
        except Exception as exc:
            logger.error(
                "onedrive_browse_failed",
                module_folder="app/storage/cloud/onedrive",
                actor=actor,
                error=str(exc),
            )
            return CloudBrowseResult(
                provider_id=self.provider_id,
                accessible=False,
                folder_id=folder_id,
                scope_note=scope_note,
                error_message=f"No se puede acceder a las carpetas de Microsoft OneDrive: {exc}",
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
                f"{_GRAPH_BASE}/me/drive/items/{quote(remote_id, safe='')}",
                params={"$select": "id,name,size"},
                headers=headers,
            )
            if meta_res.status_code in {401, 403}:
                raise CloudAuthenticationError(
                    "Permiso denegado para descargar este documento de OneDrive.",
                    provider=self.provider_id,
                    code="download_denied",
                )
            if meta_res.status_code != 200:
                raise CloudTransferError(
                    f"No se encontró el documento en OneDrive (HTTP {meta_res.status_code}).",
                    provider=self.provider_id,
                    code="download_meta_failed",
                )
            filename = Path(str(meta_res.json().get("name") or f"onedrive_{remote_id}")).name
            dl_res = client.get(
                f"{_GRAPH_BASE}/me/drive/items/{quote(remote_id, safe='')}/content",
                headers=headers,
                follow_redirects=True,
            )
            if dl_res.status_code != 200:
                raise CloudTransferError(
                    f"Error descargando documento de OneDrive (HTTP {dl_res.status_code}).",
                    provider=self.provider_id,
                    code="download_failed",
                )
            if len(dl_res.content) > self._settings.max_file_size_bytes:
                raise CloudTransferError(
                    f"El archivo supera el límite máximo permitido "
                    f"({self._settings.max_file_size_mb} MB).",
                    provider=self.provider_id,
                    code="file_too_large",
                )
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_bytes(dl_res.content)

        logger.info(
            "onedrive_download_succeeded",
            module_folder="app/storage/cloud/onedrive",
            remote_id=remote_id,
            filename=filename,
            actor=actor,
        )
        return dest_path, filename

    def _ensure_valid_access_token(self, client: httpx.Client, *, actor: str = "local_user") -> str:
        creds = self._secrets.get(self.provider_id, actor=actor)
        if not creds:
            raise CloudAuthenticationError(
                "OneDrive no está conectado. Inicia sesión desde Configuración.",
                provider=self.provider_id,
                code="not_connected",
            )
        access_token = str(creds.get("access_token") or "")
        if access_token and time.time() < float(creds.get("expires_at") or 0):
            return access_token

        refresh_token = str(creds.get("refresh_token") or "")
        if not refresh_token or not self._is_configured():
            raise CloudAuthenticationError(
                "La sesión de OneDrive expiró. Vuelve a conectar tu cuenta.",
                provider=self.provider_id,
                code="token_expired",
            )

        res = client.post(
            self._token_endpoint(),
            data={
                "client_id": self._settings.onedrive_client_id or "",
                "client_secret": self._settings.onedrive_client_secret or "",
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
                "scope": self._oauth_scope(),
            },
        )
        if res.status_code != 200:
            logger.error(
                "onedrive_token_refresh_failed",
                module_folder="app/storage/cloud/onedrive",
                status_code=res.status_code,
            )
            raise CloudAuthenticationError(
                "No se pudo renovar el token de OneDrive. Reconecta tu cuenta.",
                provider=self.provider_id,
                code="refresh_failed",
            )
        refreshed = res.json()
        new_token = str(refreshed.get("access_token") or "")
        creds["access_token"] = new_token
        creds["expires_at"] = time.time() + int(refreshed.get("expires_in") or 3600) - 60
        self._secrets.set(self.provider_id, creds, actor=actor)
        logger.info(
            "onedrive_token_refreshed", module_folder="app/storage/cloud/onedrive", actor=actor
        )
        return new_token

    def _create_upload_session(
        self, client: httpx.Client, token: str, encoded_remote_path: str
    ) -> str:
        url = f"{_GRAPH_BASE}/me/drive/special/approot:/{encoded_remote_path}:/createUploadSession"
        res = client.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"item": {"@microsoft.graph.conflictBehavior": "rename"}},
        )
        if res.status_code in {401, 403}:
            raise CloudAuthenticationError(
                f"Permiso denegado en Microsoft Graph (HTTP {res.status_code}).",
                provider=self.provider_id,
                code="auth_denied",
            )
        if res.status_code not in {200, 201}:
            raise CloudTransferError(
                f"OneDrive no creó sesión de carga (HTTP {res.status_code}).",
                provider=self.provider_id,
                code="session_init_failed",
                retryable=res.status_code in {429, 500, 502, 503, 504},
            )
        upload_url = res.json().get("uploadUrl")
        if not upload_url:
            raise CloudTransferError(
                "Respuesta de OneDrive sin uploadUrl.",
                provider=self.provider_id,
                code="missing_upload_url",
            )
        return str(upload_url)

    def _upload_chunks(
        self, client: httpx.Client, upload_url: str, local_path: Path, file_size: int
    ) -> dict[str, Any]:
        chunk_size = self._settings.cloud_chunk_size_bytes
        offset = 0
        last_body: dict[str, Any] = {}

        with local_path.open("rb") as handle:
            while offset < file_size or (file_size == 0 and offset == 0):
                chunk = handle.read(chunk_size)
                end = offset + len(chunk) - 1
                headers = {
                    "Content-Length": str(len(chunk)),
                    "Content-Range": f"bytes {offset}-{end}/{file_size}",
                }
                res = self._put_with_retry(client, upload_url, chunk, headers)
                if res.status_code in {200, 201}:
                    last_body = res.json() if res.content else {}
                    break
                if res.status_code != 202:
                    raise CloudTransferError(
                        f"Error subiendo bloque a OneDrive (HTTP {res.status_code}).",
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
                        f"Fallo de red subiendo a OneDrive tras {attempts} intentos: {exc}",
                        provider=self.provider_id,
                        code="network_retry_exhausted",
                        retryable=True,
                    ) from exc
            time.sleep(0.2 * (attempt + 1))
        raise CloudTransferError(
            f"Error inesperado de transferencia en OneDrive: {last_exc}",
            provider=self.provider_id,
            code="transfer_error",
        )

    @staticmethod
    def _fetch_user_principal(client: httpx.Client, token: str) -> str | None:
        try:
            res = client.get(f"{_GRAPH_BASE}/me", headers={"Authorization": f"Bearer {token}"})
            if res.status_code == 200:
                body = res.json()
                account = body.get("mail") or body.get("userPrincipalName")
                return str(account) if account else None
        except Exception:
            return None
        return None

    def _client(self) -> AbstractContextManager[httpx.Client]:
        if self._external_client is not None:
            return nullcontext(self._external_client)
        return httpx.Client(timeout=self._settings.cloud_timeout_seconds)
