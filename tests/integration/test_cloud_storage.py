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
        _env_file=None,  # type: ignore[call-arg]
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
    assert result.remote_path.startswith("Apps/Compresor Pro/")
    assert result.remote_path.endswith("/contrato.docx")
    assert result.web_url == "https://onedrive.live.com/item/77"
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


def test_cloud_bloque_a_quota_folders_dedup_and_batch_zip(tmp_path: Path) -> None:
    """Bloque A: cuota de nube, carpetas YYYY-MM, web_url, antiduplicados y subida ZIP/Auto-Sync."""
    settings = _make_settings(
        tmp_path,
        gdrive_client_id="gd-a-id",
        gdrive_client_secret="gd-a-secret",  # noqa: S106
        s3_bucket="bucket-bloque-a",
        s3_access_key_id="AKIA_A",
        s3_secret_access_key="SECRET_A",  # noqa: S106
    )
    secrets_store = CloudSecretStore(settings.resolved_db_dir)
    secrets_store.set(
        "gdrive",
        {
            "access_token": "tok-a",
            "refresh_token": "ref-a",
            "expires_at": time.time() + 3600,
            "email": "usuario@gmail.com",
        },
        actor="ana",
    )

    folder_creates = 0
    upload_sessions = 0

    def gdrive_handler(request: httpx.Request) -> httpx.Response:
        nonlocal folder_creates, upload_sessions
        url = str(request.url)
        if "drive/v3/about" in url:
            return httpx.Response(
                200,
                json={"storageQuota": {"usage": "5000000000", "limit": "15000000000"}},
            )
        if url.startswith("https://www.googleapis.com/drive/v3/files") and request.method == "GET":
            return httpx.Response(200, json={"files": []})
        if url == "https://www.googleapis.com/drive/v3/files" and request.method == "POST":
            folder_creates += 1
            return httpx.Response(200, json={"id": f"folder-{folder_creates}"})
        if "upload/drive/v3/files?uploadType=resumable" in url:
            upload_sessions += 1
            return httpx.Response(200, headers={"Location": "https://upload.example/gd-a"})
        if url == "https://upload.example/gd-a":
            return httpx.Response(
                200,
                json={
                    "id": "file-a-1",
                    "webViewLink": "https://drive.google.com/file/d/file-a-1/view",
                },
            )
        return httpx.Response(404)

    mock_gd = httpx.Client(transport=httpx.MockTransport(gdrive_handler))
    gd_provider = GoogleDriveProvider(settings, secrets_store, http_client=mock_gd)

    # 1. Cuota de Google Drive
    quota = gd_provider.get_quota(actor="ana")
    assert quota.available is True
    assert quota.used_bytes == 5_000_000_000
    assert quota.total_bytes == 15_000_000_000
    assert quota.used_pct == 33.3

    # 2. Carpeta mensual + web_url + antiduplicados vía manager
    from app.storage.cloud.manager import CloudStorageManager

    mgr = CloudStorageManager(settings, providers={"gdrive": gd_provider})
    sample = tmp_path / "estado_financiero.pdf"
    sample.write_bytes(b"%PDF-1.4 contenido de prueba")
    sha = hashlib.sha256(sample.read_bytes()).hexdigest()

    first = mgr.upload_validated_file(
        "gdrive", local_path=sample, sha256_hex=sha, actor="ana", job_id="job-1"
    )
    assert first.deduplicated is False
    assert first.web_url == "https://drive.google.com/file/d/file-a-1/view"
    assert folder_creates == 2  # Compresor Pro + YYYY-MM
    assert upload_sessions == 1

    # Segunda subida con el mismo SHA-256: no vuelve a subir a red
    second = mgr.upload_validated_file(
        "gdrive", local_path=sample, sha256_hex=sha, actor="ana", job_id="job-2"
    )
    assert second.deduplicated is True
    assert second.remote_id == "file-a-1"
    assert upload_sessions == 1
    assert "job-1" in mgr.list_uploads_by_job(actor="ana")

    mock_gd.close()

    # 3. API: Auto-Sync en /api/process + upload-batch ZIP + historial de subidas
    app = create_app(settings)
    s3_calls = 0

    def s3_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal s3_calls
        s3_calls += 1
        return httpx.Response(200, headers={"ETag": f'"etag-{s3_calls}"'})

    mock_s3 = httpx.Client(transport=httpx.MockTransport(s3_handler))
    app.state.service.cloud._providers["s3"] = S3StorageProvider(settings, http_client=mock_s3)

    with TestClient(app) as client:
        item_json = '    {"cuenta": "1001", "monto": 250000}'
        payload = (
            '{\n  "asientos": [\n'
            + ",\n".join(item_json for _ in range(20))
            + "\n  ]\n}\n"
        ).encode("utf-8")
        res_up = client.post(
            "/api/files/upload",
            files={"files": ("balance.json", payload, "application/json")},
        )
        assert res_up.status_code == 200
        doc_id = res_up.json()["registered"][0]["document_id"]

        # Auto-Sync en /api/process
        res_proc = client.post(
            "/api/process",
            json={"document_ids": [doc_id], "actor": "ana", "auto_cloud_provider": "s3"},
        )
        assert res_proc.status_code == 200
        body = res_proc.json()
        assert body["cloud_sync"]["provider_id"] == "s3"
        assert len(body["cloud_sync"]["uploaded"]) == 1
        job_id = body["results"][0]["job_id"]

        # Historial de subidas para badges
        res_hist = client.get("/api/cloud/uploads?actor=ana")
        assert res_hist.status_code == 200
        assert job_id in res_hist.json()

        # Subida masiva como ZIP consolidado
        res_zip = client.post(
            "/api/cloud/s3/upload-batch",
            json={"job_ids": [job_id], "as_zip": True, "actor": "ana"},
        )
        assert res_zip.status_code == 200
        zip_data = res_zip.json()
        assert zip_data["mode"] == "zip"
        assert len(zip_data["uploaded"]) == 1
        assert zip_data["uploaded"][0]["filename"].endswith(".zip")

        # Cuotas endpoint
        res_quotas = client.get("/api/cloud/quotas?actor=ana")
        assert res_quotas.status_code == 200
        assert len(res_quotas.json()) == 3

    mock_s3.close()


def test_cloud_browse_folders_documents_and_inaccessible_message(tmp_path: Path) -> None:
    """Explorador de carpetas/documentos de Drive y OneDrive + mensaje claro si no hay acceso."""
    settings = _make_settings(
        tmp_path,
        gdrive_client_id="gd-browse-id",
        gdrive_client_secret="gd-browse-secret",  # noqa: S106
        onedrive_client_id="od-browse-id",
        onedrive_client_secret="od-browse-secret",  # noqa: S106
    )
    app = create_app(settings)
    secrets_store = CloudSecretStore(settings.resolved_db_dir)

    # 1. Sin conectar -> devuelve accessible=False con mensaje claro
    with TestClient(app) as client:
        res_no = client.get("/api/cloud/gdrive/browse?actor=sin_conexion")
        assert res_no.status_code == 200
        body_no = res_no.json()
        assert body_no["accessible"] is False
        assert "No se puede acceder a las carpetas de Google Drive" in body_no["error_message"]

    # 2. Conectado con Google Drive -> devuelve carpetas primero y luego archivos
    secrets_store.set(
        "gdrive",
        {
            "access_token": "tok-browse",
            "refresh_token": "ref-browse",
            "expires_at": time.time() + 3600,
            "email": "finanzas@gmail.com",
        },
        actor="finanzas@gmail.com",
    )

    def gd_browse_handler(request: httpx.Request) -> httpx.Response:
        if "drive/v3/files" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "file-1",
                            "name": "factura.pdf",
                            "mimeType": "application/pdf",
                            "size": "4096",
                            "modifiedTime": "2026-12-09T10:00:00Z",
                            "webViewLink": "https://drive.google.com/file/d/file-1/view",
                        },
                        {
                            "id": "dir-1",
                            "name": "Compresor Pro",
                            "mimeType": "application/vnd.google-apps.folder",
                            "modifiedTime": "2026-12-09T09:00:00Z",
                        },
                    ]
                },
            )
        return httpx.Response(404)

    mock_gd = httpx.Client(transport=httpx.MockTransport(gd_browse_handler))
    app.state.service.cloud._providers["gdrive"] = GoogleDriveProvider(
        settings, secrets_store, http_client=mock_gd
    )

    # 3. OneDrive con error 403 -> devuelve accessible=False con aviso claro
    secrets_store.set(
        "onedrive",
        {
            "access_token": "od-tok-denied",
            "refresh_token": "od-ref",
            "expires_at": time.time() + 3600,
            "email": "finanzas@outlook.com",
        },
        actor="finanzas@outlook.com",
    )
    mock_od_denied = httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(403)))
    app.state.service.cloud._providers["onedrive"] = OneDriveProvider(
        settings, secrets_store, http_client=mock_od_denied
    )

    with TestClient(app) as client:
        res_ok = client.get("/api/cloud/gdrive/browse?actor=finanzas@gmail.com")
        assert res_ok.status_code == 200
        data = res_ok.json()
        assert data["accessible"] is True
        assert len(data["items"]) == 2
        assert data["items"][0]["is_folder"] is True
        assert data["items"][0]["name"] == "Compresor Pro"
        assert data["items"][1]["is_folder"] is False
        assert data["items"][1]["name"] == "factura.pdf"

        res_od = client.get("/api/cloud/onedrive/browse?actor=finanzas@outlook.com")
        assert res_od.status_code == 200
        od_data = res_od.json()
        assert od_data["accessible"] is False
        assert (
            "No se puede acceder a las carpetas de Microsoft OneDrive" in od_data["error_message"]
        )

    mock_gd.close()
    mock_od_denied.close()


def test_cloud_search_and_import_document_to_compressor(tmp_path: Path) -> None:
    """Búsqueda por nombre en Google Drive e importación directa al compresor local."""
    settings = _make_settings(
        tmp_path,
        gdrive_client_id="gd-imp-id",
        gdrive_client_secret="gd-imp-secret",  # noqa: S106
        gdrive_read_all_files=True,
    )
    app = create_app(settings)
    secrets_store = CloudSecretStore(settings.resolved_db_dir)
    secrets_store.set(
        "gdrive",
        {
            "access_token": "tok-imp",
            "refresh_token": "ref-imp",
            "expires_at": time.time() + 3600,
            "email": "import@gmail.com",
        },
        actor="import@gmail.com",
    )

    sample_json = b'{"cliente": "Acme", "monto": 10000}\n'

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "drive/v3/files/doc-99" in url and "alt=media" in url:
            return httpx.Response(200, content=sample_json)
        if "drive/v3/files/doc-99" in url:
            return httpx.Response(
                200,
                json={
                    "id": "doc-99",
                    "name": "estado.json",
                    "mimeType": "application/json",
                    "size": str(len(sample_json)),
                },
            )
        if "drive/v3/files" in url:
            assert "name+contains" in url or "name%20contains" in url
            return httpx.Response(
                200,
                json={
                    "files": [
                        {
                            "id": "doc-99",
                            "name": "estado.json",
                            "mimeType": "application/json",
                            "size": str(len(sample_json)),
                        }
                    ]
                },
            )
        return httpx.Response(404)

    mock_gd = httpx.Client(transport=httpx.MockTransport(handler))
    app.state.service.cloud._providers["gdrive"] = GoogleDriveProvider(
        settings, secrets_store, http_client=mock_gd
    )

    with TestClient(app) as client:
        res_search = client.get("/api/cloud/gdrive/browse?search=estado&actor=import@gmail.com")
        assert res_search.status_code == 200
        assert res_search.json()["accessible"] is True
        assert res_search.json()["items"][0]["id"] == "doc-99"

        res_imp = client.post("/api/cloud/gdrive/import/doc-99?actor=import@gmail.com")
        assert res_imp.status_code == 200
        doc = res_imp.json()["document"]
        assert doc["detected_format"] == "json"
        assert doc["filename"].endswith("estado.json")

    mock_gd.close()
