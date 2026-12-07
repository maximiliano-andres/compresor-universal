"""Tests de integración para los 3 conectores independientes de almacenamiento en la nube."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from app.core.logging import configure_logging
from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudNotConfiguredError,
)
from app.storage.cloud.gdrive import GoogleDriveProvider
from app.storage.cloud.onedrive import OneDriveProvider
from app.storage.cloud.s3 import S3StorageProvider
from app.storage.cloud.secrets import CloudSecretStore


def _make_settings(tmp_path: Path, **overrides: object) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        cloud_chunk_size_bytes=262_144,
        cloud_max_retries=2,
        **overrides,  # type: ignore[arg-type]
    )
    settings.resolved_db_dir.mkdir(parents=True, exist_ok=True)
    settings.resolved_logs_dir.mkdir(parents=True, exist_ok=True)
    return settings


def test_gdrive_oauth_csrf_refresh_and_resumable_upload(tmp_path: Path) -> None:
    """Google Drive: CSRF, intercambio de tokens, refresh automático y subida por bloques."""
    settings = _make_settings(
        tmp_path,
        gdrive_client_id="gd-client-id",
        gdrive_client_secret="gd-secret",  # noqa: S106
    )
    secrets_store = CloudSecretStore(settings.resolved_db_dir / ".cloud_credentials.json")

    chunk_attempts = 0
    refresh_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal chunk_attempts, refresh_called
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            body_text = request.content.decode("utf-8")
            if "grant_type=refresh_token" in body_text:
                refresh_called = True
                return httpx.Response(
                    200,
                    json={"access_token": "gd-refreshed-token", "expires_in": 3600},
                )
            return httpx.Response(
                200,
                json={
                    "access_token": "gd-access-1",
                    "refresh_token": "gd-refresh-1",
                    "expires_in": 3600,
                },
            )
        if url == "https://www.googleapis.com/oauth2/v2/userinfo":
            return httpx.Response(200, json={"email": "finanzas@empresa.cl"})
        if "upload/drive/v3/files?uploadType=resumable" in url:
            assert request.headers.get("Authorization") == "Bearer gd-refreshed-token"
            return httpx.Response(
                200,
                headers={"Location": "https://upload.example/gdrive-session-1"},
            )
        if url == "https://upload.example/gdrive-session-1":
            chunk_attempts += 1
            if chunk_attempts == 1:
                return httpx.Response(503, text="temporary unavailable")
            if chunk_attempts == 2:
                return httpx.Response(308)
            return httpx.Response(200, json={"id": "gd-file-999"})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = GoogleDriveProvider(settings, secrets_store, http_client=mock_client)

    auth_url, state = provider.build_auth_url(login_hint="finanzas@empresa.cl")
    assert "accounts.google.com" in auth_url
    assert "drive.file" in auth_url
    assert "login_hint=finanzas%40empresa.cl" in auth_url

    with pytest.raises(CloudAuthenticationError):
        provider.handle_oauth_callback(code="abc", state="bad-state", expected_state=state)

    status = provider.handle_oauth_callback(code="auth-code-1", state=state, expected_state=state)
    assert status.connected is True
    assert status.account_label == "finanzas@empresa.cl"

    # Forzar token expirado para validar auto-refresh
    saved = secrets_store.get("gdrive")
    assert saved is not None
    saved["expires_at"] = time.time() - 10
    secrets_store.set("gdrive", saved)

    sample_bytes = b"0123456789ABCDEF" * 20_000  # 320 KB -> 2 chunks de 256 KB
    sample = tmp_path / "reporte.pdf"
    sample.write_bytes(sample_bytes)

    expected_sha = hashlib.sha256(sample_bytes).hexdigest()
    result = provider.upload_file(sample, remote_name="reporte_opt.pdf", sha256_hex=expected_sha)
    assert refresh_called is True
    assert chunk_attempts == 3  # 503 retry + 308 chunk1 + 200 chunk2
    assert result.provider_id == "gdrive"
    assert result.remote_id == "gd-file-999"
    assert result.uploaded_bytes == len(sample_bytes)
    assert result.sha256_local == expected_sha

    provider.disconnect()
    assert provider.get_status().connected is False
    mock_client.close()


def test_onedrive_oauth_and_chunked_upload_session(tmp_path: Path) -> None:
    """OneDrive: OAuth2, sesión de subida Graph API por bloques y error 403."""
    settings = _make_settings(
        tmp_path,
        onedrive_client_id="od-client-id",
        onedrive_client_secret="od-secret",  # noqa: S106
    )
    secrets_store = CloudSecretStore(settings.resolved_db_dir / ".cloud_credentials.json")
    put_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal put_count
        url = str(request.url)
        if "/oauth2/v2.0/token" in url:
            return httpx.Response(
                200,
                json={
                    "access_token": "od-token-1",
                    "refresh_token": "od-refresh-1",
                    "expires_in": 3600,
                },
            )
        if url.endswith("/v1.0/me"):
            return httpx.Response(200, json={"userPrincipalName": "rrhh@empresa.cl"})
        if url.endswith(":/createUploadSession"):
            return httpx.Response(200, json={"uploadUrl": "https://upload.example/od-session-1"})
        if url == "https://upload.example/od-session-1":
            put_count += 1
            if put_count == 1:
                return httpx.Response(202)
            return httpx.Response(
                201,
                json={"id": "od-item-77", "webUrl": "https://onedrive.live.com/item/77"},
            )
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    provider = OneDriveProvider(settings, secrets_store, http_client=mock_client)

    auth_url, state = provider.build_auth_url(login_hint="rrhh@empresa.cl")
    assert "login.microsoftonline.com" in auth_url
    assert "Files.ReadWrite.AppFolder" in auth_url
    assert "login_hint=rrhh%40empresa.cl" in auth_url

    with pytest.raises(CloudAuthenticationError):
        provider.handle_oauth_callback(code="code", state="wrong", expected_state=state)

    status = provider.handle_oauth_callback(code="od-code", state=state, expected_state=state)
    assert status.connected is True
    assert status.account_label == "rrhh@empresa.cl"

    sample = tmp_path / "contrato.docx"
    sample.write_bytes(b"ABCDEFGHIJKLMNOP" * 20_000)  # 320 KB -> 2 chunks de 256 KB

    result = provider.upload_file(sample)
    assert put_count == 2
    assert result.provider_id == "onedrive"
    assert result.remote_id == "od-item-77"
    assert result.remote_path == "Apps/Compresor Pro/contrato.docx"
    mock_client.close()


def test_s3_sigv4_upload_retry_and_auth_error(tmp_path: Path) -> None:
    """S3 / MinIO / R2: firma SigV4, reintento en 503 y rechazo 403."""
    unconfigured = _make_settings(tmp_path)
    sample = tmp_path / "factura.xml"
    sample.write_bytes(b"<factura>123</factura>")

    with pytest.raises(CloudNotConfiguredError):
        S3StorageProvider(unconfigured).upload_file(sample)

    settings = _make_settings(
        tmp_path,
        s3_bucket="archivos-prod",
        s3_region="us-east-1",
        s3_endpoint_url="https://minio.local:9000",
        s3_access_key_id="AKIA_TEST",
        s3_secret_access_key="SECRET_TEST_KEY",  # noqa: S106
        s3_prefix="compresor-pro",
    )

    attempts = 0
    seen_headers: dict[str, str] = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts, seen_headers
        attempts += 1
        seen_headers = dict(request.headers)
        if attempts == 1:
            return httpx.Response(503, text="slow down")
        return httpx.Response(200, headers={"ETag": '"etag-abc-123"'})

    mock_ok = httpx.Client(transport=httpx.MockTransport(ok_handler))
    s3 = S3StorageProvider(settings, http_client=mock_ok)
    result = s3.upload_file(sample)

    expected_sha = hashlib.sha256(b"<factura>123</factura>").hexdigest()
    assert attempts == 2
    assert result.remote_id == "etag-abc-123"
    assert result.remote_path == "s3://archivos-prod/compresor-pro/factura.xml"
    assert seen_headers.get("x-amz-content-sha256") == expected_sha
    assert seen_headers.get("x-amz-meta-sha256") == expected_sha
    assert "AWS4-HMAC-SHA256" in seen_headers.get("authorization", "")
    mock_ok.close()

    # Verificar manejo de HTTP 403
    mock_denied = httpx.Client(transport=httpx.MockTransport(lambda _req: httpx.Response(403)))
    s3_denied = S3StorageProvider(settings, http_client=mock_denied)
    with pytest.raises(CloudAuthenticationError):
        s3_denied.upload_file(sample)
    mock_denied.close()


def test_cloud_api_endpoints_and_audit_logging(tmp_path: Path) -> None:
    """Endpoints /api/cloud/*: listado, error controlado y subida auditada de un job válido."""
    settings = _make_settings(
        tmp_path,
        s3_bucket="bucket-auditoria",
        s3_access_key_id="AKIA_API",
        s3_secret_access_key="SECRET_API",  # noqa: S106
    )
    configure_logging(
        log_level="INFO",
        json_logs=False,
        log_dir=settings.resolved_logs_dir,
    )
    app = create_app(settings)

    # Inyectar MockTransport en el proveedor S3 del servicio para no salir a red
    mock_s3_client = httpx.Client(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, headers={"ETag": '"e1"'}))
    )
    service = app.state.service
    service.cloud._providers["s3"] = S3StorageProvider(settings, http_client=mock_s3_client)

    with TestClient(app) as client:
        # 1. Listado de 3 proveedores independientes
        res_list = client.get("/api/cloud/providers")
        assert res_list.status_code == 200
        providers = {item["provider_id"]: item for item in res_list.json()}
        assert set(providers.keys()) == {"gdrive", "onedrive", "s3"}
        assert providers["gdrive"]["configured"] is False
        assert providers["s3"]["connected"] is True

        # 2. Solicitar OAuth con correo inválido o proveedor sin configurar devuelve 400
        res_bad_email = client.get("/api/cloud/gdrive/auth-url?email=correo-invalido")
        assert res_bad_email.status_code == 400
        res_unconf = client.get("/api/cloud/gdrive/auth-url?email=usuario@gmail.com")
        assert res_unconf.status_code == 400

        # 3. Subir un job inexistente devuelve 404
        res_404 = client.post("/api/cloud/s3/upload/job-inexistente")
        assert res_404.status_code == 404

        # 4. Subir, comprimir un JSON real y subir su resultado validado a S3
        item_json = '    {"campo": "valor_repetido_para_minificar", "ok": true}'
        payload = (
            '{\n  "registros": [\n'
            + ",\n".join(item_json for _ in range(25))
            + "\n  ]\n}\n"
        ).encode("utf-8")
        res_upload = client.post(
            "/api/files/upload",
            files={"files": ("datos.json", payload, "application/json")},
        )
        assert res_upload.status_code == 200
        doc_entry = res_upload.json()["registered"][0]
        doc_id = doc_entry.get("document_id") or doc_entry["id"]

        res_proc = client.post("/api/process", json={"document_ids": [doc_id]})
        assert res_proc.status_code == 200
        job_id = res_proc.json()["results"][0]["job_id"]

        res_up = client.post(f"/api/cloud/s3/upload/{job_id}")
        assert res_up.status_code == 200
        up_data = res_up.json()
        assert up_data["provider_id"] == "s3"
        assert up_data["remote_id"] == "e1"
        assert up_data["uploaded_bytes"] > 0

        # 5. Verificar registro en auditoría
        res_audit = client.get("/api/audit?limit=10")
        assert res_audit.status_code == 200
        audit_entries = res_audit.json()
        assert any(
            entry.get("action") == "publish" and entry.get("technique") == "cloud_upload_s3"
            for entry in audit_entries
        )

    mock_s3_client.close()


def test_cloud_multiuser_isolation_gdrive(tmp_path: Path) -> None:
    """Cada usuario (actor) mantiene su propio token y cuenta de Drive totalmente aislados."""
    from urllib.parse import parse_qs, urlparse

    from app.storage.cloud.manager import CloudStorageManager

    settings = _make_settings(
        tmp_path,
        gdrive_client_id="gd-multi-client",
        gdrive_client_secret="gd-multi-secret",  # noqa: S106
    )
    secrets_store = CloudSecretStore(settings.resolved_db_dir)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            body_text = request.content.decode("utf-8")
            who = "juan" if "code=code-juan" in body_text else "maria"
            return httpx.Response(
                200,
                json={
                    "access_token": f"token-{who}",
                    "refresh_token": f"refresh-{who}",
                    "expires_in": 3600,
                },
            )
        if url == "https://www.googleapis.com/oauth2/v2/userinfo":
            auth = request.headers.get("Authorization", "")
            email = "juan@gmail.com" if "token-juan" in auth else "maria@gmail.com"
            return httpx.Response(200, json={"email": email})
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    gdrive = GoogleDriveProvider(settings, secrets_store, http_client=mock_client)
    manager = CloudStorageManager(settings, providers={"gdrive": gdrive})

    # Juan y María inician OAuth en paralelo sin pisarse el estado CSRF
    url_juan = manager.start_oauth("gdrive", login_hint="juan@gmail.com", actor="juan")
    url_maria = manager.start_oauth("gdrive", login_hint="maria@gmail.com", actor="maria")

    state_juan = parse_qs(urlparse(url_juan).query)["state"][0]
    state_maria = parse_qs(urlparse(url_maria).query)["state"][0]
    assert state_juan != state_maria

    st_juan = manager.complete_oauth("gdrive", code="code-juan", state=state_juan)
    st_maria = manager.complete_oauth("gdrive", code="code-maria", state=state_maria)
    assert st_juan.account_label == "juan@gmail.com"
    assert st_maria.account_label == "maria@gmail.com"

    # Cada usuario ve solo su propia cuenta; un tercero no ve ninguna
    assert manager.list_statuses(actor="juan")[0].account_label == "juan@gmail.com"
    assert manager.list_statuses(actor="maria")[0].account_label == "maria@gmail.com"
    assert manager.list_statuses(actor="pedro")[0].connected is False

    # Desconectar a Juan no afecta a María
    manager.disconnect("gdrive", actor="juan")
    assert manager.list_statuses(actor="juan")[0].connected is False
    assert manager.list_statuses(actor="maria")[0].connected is True
    assert manager.list_statuses(actor="maria")[0].account_label == "maria@gmail.com"

    mock_client.close()
