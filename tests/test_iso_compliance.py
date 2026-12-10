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
