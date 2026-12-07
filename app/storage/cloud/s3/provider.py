"""Proveedor independiente S3-compatible (AWS S3 / MinIO / Cloudflare R2) con firma SigV4."""

from __future__ import annotations

import hashlib
import hmac
import time
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from app.core.config import Settings
from app.core.logging import get_logger
from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudNotConfiguredError,
    CloudProviderStatus,
    CloudStorageProvider,
    CloudTransferError,
    CloudUploadResult,
)

logger = get_logger(__name__)


def _sign_hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_headers(
    *,
    method: str,
    url: str,
    region: str,
    access_key: str,
    secret_key: str,
    payload_sha256: str,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, str]:
    """Construye cabeceras AWS Signature Version 4 sin dependencias externas."""
    parsed = urlparse(url)
    host = parsed.netloc
    canonical_uri = quote(parsed.path or "/", safe="/-_.~")
    canonical_query = parsed.query

    now = datetime.now(UTC)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")

    headers_lower: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_sha256,
        "x-amz-date": amz_date,
    }
    if extra_headers:
        for k, v in extra_headers.items():
            headers_lower[k.lower()] = v.strip()

    sorted_keys = sorted(headers_lower.keys())
    canonical_headers = "".join(f"{k}:{headers_lower[k]}\n" for k in sorted_keys)
    signed_headers = ";".join(sorted_keys)

    canonical_request = "\n".join(
        [
            method.upper(),
            canonical_uri,
            canonical_query,
            canonical_headers,
            signed_headers,
            payload_sha256,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    k_date = _sign_hmac(f"AWS4{secret_key}".encode(), date_stamp)
    k_region = _sign_hmac(k_date, region)
    k_service = _sign_hmac(k_region, "s3")
    k_signing = _sign_hmac(k_service, "aws4_request")
    signature = hmac.new(k_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    final_headers = {k: v for k, v in headers_lower.items() if k != "host"}
    final_headers["Authorization"] = auth_header
    return final_headers


class S3StorageProvider(CloudStorageProvider):
    """Conector independiente para AWS S3, MinIO y Cloudflare R2 mediante firma SigV4."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._external_client = http_client

    @property
    def provider_id(self) -> str:
        return "s3"

    @property
    def display_name(self) -> str:
        return "S3 / MinIO / R2"

    def _is_configured(self) -> bool:
        return bool(
            self._settings.s3_bucket
            and self._settings.s3_access_key_id
            and self._settings.s3_secret_access_key
        )

    def get_status(self, *, actor: str = "local_user") -> CloudProviderStatus:
        _ = actor
        configured = self._is_configured()
        bucket = self._settings.s3_bucket or "(sin bucket)"
        prefix = self._settings.s3_prefix.strip("/")
        target = f"s3://{bucket}/{prefix}" if prefix else f"s3://{bucket}"
        return CloudProviderStatus(
            provider_id=self.provider_id,
            display_name=self.display_name,
            auth_type="sigv4",
            configured=configured,
            connected=configured,
            account_label=self._settings.s3_bucket if configured else None,
            target_location=target,
            required_env_vars=(
                "COMPRESOR_S3_BUCKET",
                "COMPRESOR_S3_ACCESS_KEY_ID",
                "COMPRESOR_S3_SECRET_ACCESS_KEY",
            ),
            notes="Compatible con AWS S3, MinIO y Cloudflare R2 (firma SigV4 sin SDKs pesados).",
        )

    def build_auth_url(self, *, login_hint: str | None = None) -> tuple[str, str]:
        _ = login_hint
        raise CloudNotConfiguredError(
            "S3 / MinIO usa credenciales de servidor (SigV4), no inicio de sesión OAuth2.",
            provider=self.provider_id,
            code="oauth_not_applicable",
        )

    def handle_oauth_callback(
        self,
        *,
        code: str,
        state: str,
        expected_state: str,
        actor: str = "local_user",
    ) -> CloudProviderStatus:
        _ = (code, state, expected_state, actor)
        raise CloudNotConfiguredError(
            "S3 / MinIO no utiliza callback OAuth2.",
            provider=self.provider_id,
            code="oauth_not_applicable",
        )

    def disconnect(self, *, actor: str = "local_user") -> None:
        _ = actor
        logger.info(
            "s3_disconnect_noop",
            module_folder="app/storage/cloud/s3",
            reason="Las credenciales S3 se gestionan por variables de entorno COMPRESOR_S3_*.",
        )

    def upload_file(
        self,
        local_path: Path,
        *,
        remote_name: str | None = None,
        sha256_hex: str = "",
        actor: str = "local_user",
    ) -> CloudUploadResult:
        _ = actor
        if not self._is_configured():
            logger.warning(
                "s3_not_configured",
                module_folder="app/storage/cloud/s3",
                reason="Faltan variables COMPRESOR_S3_BUCKET / ACCESS_KEY_ID / SECRET_ACCESS_KEY.",
            )
            raise CloudNotConfiguredError(
                "Almacenamiento S3 no configurado. Define COMPRESOR_S3_BUCKET, "
                "COMPRESOR_S3_ACCESS_KEY_ID y COMPRESOR_S3_SECRET_ACCESS_KEY.",
                provider=self.provider_id,
                code="missing_credentials",
            )

        if not local_path.is_file():
            raise CloudTransferError(
                f"Archivo local inexistente para subir a S3: {local_path}",
                provider=self.provider_id,
                code="local_file_missing",
            )

        start = time.perf_counter()
        raw_bytes = local_path.read_bytes()
        payload_hash = sha256_hex or hashlib.sha256(raw_bytes).hexdigest()
        target_name = Path(remote_name or local_path.name).name
        prefix = self._settings.s3_prefix.strip("/")
        object_key = f"{prefix}/{target_name}" if prefix else target_name

        url = self._build_object_url(object_key)
        headers = _sigv4_headers(
            method="PUT",
            url=url,
            region=self._settings.s3_region,
            access_key=self._settings.s3_access_key_id or "",
            secret_key=self._settings.s3_secret_access_key or "",
            payload_sha256=payload_hash,
            extra_headers={"x-amz-meta-sha256": payload_hash},
        )

        attempts = self._settings.cloud_max_retries + 1
        with self._client() as client:
            res: httpx.Response | None = None
            for attempt in range(attempts):
                try:
                    res = client.put(url, content=raw_bytes, headers=headers)
                    if res.status_code not in {429, 500, 502, 503, 504} or attempt == attempts - 1:
                        break
                except httpx.HTTPError as exc:
                    if attempt == attempts - 1:
                        logger.error(
                            "s3_upload_network_error",
                            module_folder="app/storage/cloud/s3",
                            object_key=object_key,
                            error=str(exc),
                        )
                        raise CloudTransferError(
                            f"Error de red subiendo a S3 tras {attempts} intentos: {exc}",
                            provider=self.provider_id,
                            code="network_retry_exhausted",
                            retryable=True,
                        ) from exc
                time.sleep(0.2 * (attempt + 1))

        if res is None:
            raise CloudTransferError(
                "No se recibió respuesta del servidor S3.",
                provider=self.provider_id,
                code="empty_response",
            )
        if res.status_code in {401, 403}:
            logger.error(
                "s3_upload_auth_denied",
                module_folder="app/storage/cloud/s3",
                status_code=res.status_code,
                object_key=object_key,
            )
            raise CloudAuthenticationError(
                f"Acceso denegado en S3 (HTTP {res.status_code}). Verifica llaves y permisos.",
                provider=self.provider_id,
                code="auth_denied",
            )
        if res.status_code not in {200, 201}:
            logger.error(
                "s3_upload_failed",
                module_folder="app/storage/cloud/s3",
                status_code=res.status_code,
                object_key=object_key,
            )
            raise CloudTransferError(
                f"S3 rechazó la subida (HTTP {res.status_code}).",
                provider=self.provider_id,
                code="s3_put_failed",
                retryable=res.status_code in {429, 500, 502, 503, 504},
            )

        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        etag = res.headers.get("etag", "").strip('"') or object_key
        logger.info(
            "s3_upload_succeeded",
            module_folder="app/storage/cloud/s3",
            file_path=str(local_path),
            object_key=object_key,
            etag=etag,
            uploaded_bytes=len(raw_bytes),
            duration_ms=duration_ms,
        )
        return CloudUploadResult(
            provider_id=self.provider_id,
            remote_id=etag,
            remote_path=f"s3://{self._settings.s3_bucket}/{object_key}",
            filename=target_name,
            uploaded_bytes=len(raw_bytes),
            sha256_local=payload_hash,
            duration_ms=duration_ms,
        )

    def _build_object_url(self, object_key: str) -> str:
        bucket = self._settings.s3_bucket or ""
        encoded_key = quote(object_key, safe="/-_.~")
        if self._settings.s3_endpoint_url:
            base = self._settings.s3_endpoint_url.rstrip("/")
            return f"{base}/{bucket}/{encoded_key}"
        return f"https://{bucket}.s3.{self._settings.s3_region}.amazonaws.com/{encoded_key}"

    def _client(self) -> AbstractContextManager[httpx.Client]:
        if self._external_client is not None:
            return nullcontext(self._external_client)
        return httpx.Client(timeout=self._settings.cloud_timeout_seconds)
