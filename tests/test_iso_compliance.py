"""Tests reales de controles de cumplimiento ISO/IEC 27001, 27701 y seguridad web."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from app.storage.cloud.base import CloudUploadResult
from app.storage.cloud.registry import CloudUploadRegistry


def test_cloud_upload_registry_enforces_0o600_permissions(tmp_path: Path) -> None:
    """ISO 27001 A.8.12 / ISO 27701: .cloud_uploads.json debe guardarse con permiso 0o600."""
    registry = CloudUploadRegistry(tmp_path / "db")
    sample = CloudUploadResult(
        provider_id="gdrive",
        remote_id="rem-iso-1",
        remote_path="Compresor Pro/2026-12/contrato.pdf",
        filename="contrato.pdf",
        uploaded_bytes=2048,
        sha256_local="a" * 64,
        duration_ms=42.0,
        web_url="https://drive.google.com/file/d/rem-iso-1/view",
    )
    registry.record(sample, actor="auditor@empresa.com", job_id="job-iso-1")

    reg_file = tmp_path / "db" / ".cloud_uploads.json"
    assert reg_file.is_file()
    if os.name != "nt":
        mode = stat.S_IMODE(reg_file.stat().st_mode)
        assert mode == 0o600, f"Se esperaba permiso 0o600, se obtuvo {oct(mode)}"


def test_security_headers_permissions_policy_and_hsts_on_https(tmp_path: Path) -> None:
    """ISO 27001 A.8.20: cabeceras defensivas completas + HSTS bajo HTTPS."""
    app = create_app(Settings(data_dir=tmp_path / "data", auth_enabled=True))
    client = TestClient(app)

    plain_resp = client.get("/api/health")
    assert plain_resp.status_code == 200
    assert plain_resp.headers["x-content-type-options"] == "nosniff"
    assert plain_resp.headers["x-frame-options"] == "DENY"
    assert plain_resp.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in plain_resp.headers["content-security-policy"]
    assert "camera=()" in plain_resp.headers["permissions-policy"]
    assert "strict-transport-security" not in plain_resp.headers

    https_resp = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert https_resp.status_code == 200
    assert "max-age=31536000" in https_resp.headers["strict-transport-security"]


def test_auth_endpoints_enforce_ip_rate_limiting(tmp_path: Path) -> None:
    """ISO 27001 A.8.5: /api/auth/login-email y /api/auth/2fa/verify limitan ráfagas (429)."""
    app = create_app(Settings(data_dir=tmp_path / "data", auth_enabled=True))
    client = TestClient(app)

    login_statuses = [
        client.post(
            "/api/auth/login-email",
            json={"email": "usuario@empresa.com", "provider_id": "email_otp", "prefer_otp": True},
        ).status_code
        for _ in range(22)
    ]
    assert 429 in login_statuses, f"No se activó 429 en /api/auth/login-email: {login_statuses}"

    verify_statuses = [
        client.post(
            "/api/auth/2fa/verify",
            json={"challenge_id": "challenge-inexistente-1234", "code": "000000"},
        ).status_code
        for _ in range(22)
    ]
    assert 429 in verify_statuses, f"No se activó 429 en /api/auth/2fa/verify: {verify_statuses}"


def test_upload_batch_limits_count_and_size_enforce_friendly_alerts(tmp_path: Path) -> None:
    """Verifica /api/limits y alertas 400/413 al superar límite de archivos o peso total de lote."""
    default_app = create_app(Settings(data_dir=tmp_path / "def", auth_enabled=False))
    default_client = TestClient(default_app)
    lim = default_client.get("/api/limits")
    assert lim.status_code == 200
    assert lim.json()["max_files_per_upload"] == 100
    assert lim.json()["max_batch_upload_mb"] == 1024

    strict_app = create_app(
        Settings(
            data_dir=tmp_path / "strict",
            auth_enabled=False,
            max_files_per_upload=2,
            max_batch_upload_mb=1,
        )
    )
    client = TestClient(strict_app)

    # 1. Exceso de cantidad de archivos (3 > 2) -> HTTP 400
    too_many = [
        ("files", (f"f{i}.json", b'{"ok": true}', "application/json")) for i in range(3)
    ]
    r_count = client.post("/api/files/upload", files=too_many)
    assert r_count.status_code == 400
    assert "Límite óptimo superado" in r_count.json()["detail"]

    # 2. Exceso de peso total del lote (> 1 MB entre 2 archivos) -> HTTP 413
    chunk_600k = b"a" * (600 * 1024)
    too_heavy = [
        ("files", ("a.txt", chunk_600k, "text/plain")),
        ("files", ("b.txt", chunk_600k, "text/plain")),
    ]
    r_size = client.post("/api/files/upload", files=too_heavy)
    assert r_size.status_code == 413
    assert "Límite óptimo superado" in r_size.json()["detail"]


def test_documents_include_registered_at_and_delete_preserves_audit(tmp_path: Path) -> None:
    """Verifica registered_at en /api/documents y borrado explícito sin perder auditoría ISO."""
    app = create_app(Settings(data_dir=tmp_path / "data", auth_enabled=False))
    client = TestClient(app)

    up = client.post(
        "/api/files/upload",
        files=[("files", ("nota.json", b'{"msg": "hola"}', "application/json"))],
    )
    assert up.status_code == 200
    doc_id = up.json()["registered"][0]["document_id"]

    docs_before = client.get("/api/documents").json()
    assert len(docs_before) == 1
    assert docs_before[0]["registered_at"]

    del_resp = client.post(
        "/api/documents/delete",
        json={"document_ids": [doc_id], "actor": "usuario@empresa.com"},
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted_count"] == 1
    assert del_resp.json()["deleted_document_ids"] == [doc_id]

    assert client.get("/api/documents").json() == []
    audit = client.get("/api/audit?limit=20").json()
    assert any(a["outcome"] == "documents_deleted" for a in audit)


