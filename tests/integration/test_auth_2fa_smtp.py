"""Tests de integración para login por correo (Gmail/Outlook), 2FA OTP y envío SMTP."""

from __future__ import annotations

import re
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.auth.service import AuthService
from app.auth.smtp_mailer import SMTPMailer
from app.core.config import Settings
from app.storage.cloud.gdrive import GoogleDriveProvider
from app.storage.cloud.secrets import CloudSecretStore


class _FakeSMTPServer:
    """Servidor SMTP en memoria para probar envío de códigos 2FA y alertas sin salir a red."""

    def __init__(self, inbox: list[EmailMessage]) -> None:
        self._inbox = inbox
        self.tls_started = False
        self.logged_in_as: str | None = None

    def __enter__(self) -> _FakeSMTPServer:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def ehlo(self) -> None:
        return None

    def starttls(self, **_kwargs: Any) -> None:
        self.tls_started = True

    def login(self, user: str, _password: str) -> None:
        self.logged_in_as = user

    def send_message(self, msg: EmailMessage) -> None:
        self._inbox.append(msg)


def _extract_6digit_code(msg: EmailMessage) -> str:
    body = msg.get_body(preferencelist=("plain",))
    content = body.get_content() if body is not None else str(msg)
    match = re.search(r"\b(\d{6})\b", content)
    assert match is not None, f"No se encontró código de 6 dígitos en: {content}"
    return match.group(1)


def test_email_login_2fa_smtp_verify_and_logout(tmp_path: Path) -> None:
    """Flujo completo: login correo -> envío 2FA SMTP -> verificación -> cookie -> logout."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=tmp_path / "data",
        auth_enabled=True,
        auth_require_2fa=True,
        auth_session_secret="test-secret-hmac-key",  # noqa: S106
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        smtp_username="alertas@empresa.cl",
        smtp_password="app-password-16ch",  # noqa: S106
    )
    app = create_app(settings)
    inbox: list[EmailMessage] = []
    mailer = SMTPMailer(
        settings,
        smtp_factory=lambda _h, _p, timeout=15.0: _FakeSMTPServer(inbox),
    )
    app.state.service.auth = AuthService(settings, audit=app.state.service.audit, mailer=mailer)

    with TestClient(app) as client:
        # 1. Sin autenticar
        me0 = client.get("/api/auth/me")
        assert me0.status_code == 200
        assert me0.json()["auth_enabled"] is True
        assert me0.json()["authenticated"] is False
        assert me0.json()["smtp_configured"] is True

        # 2. Correo inválido rechazado
        bad = client.post(
            "/api/auth/login-email",
            json={"email": "no-es-correo", "prefer_otp": True},
        )
        assert bad.status_code == 400

        # 3. Solicitar código 2FA por SMTP
        res_login = client.post(
            "/api/auth/login-email",
            json={"email": "finanzas@gmail.com", "prefer_otp": True},
        )
        assert res_login.status_code == 200
        data = res_login.json()
        assert data["mode"] == "otp_required"
        challenge_id = data["challenge"]["challenge_id"]
        assert data["challenge"]["masked_email"] == "fi***@gmail.com"
        assert len(inbox) == 1
        assert inbox[0]["To"] == "finanzas@gmail.com"

        code = _extract_6digit_code(inbox[0])

        # 4. Código incorrecto devuelve 401
        wrong = client.post(
            "/api/auth/2fa/verify",
            json={"challenge_id": challenge_id, "code": "000000" if code != "000000" else "999999"},
        )
        assert wrong.status_code == 401

        # 5. Código correcto autentica, setea cookie HttpOnly y envía alerta de acceso por SMTP
        ok = client.post(
            "/api/auth/2fa/verify",
            json={"challenge_id": challenge_id, "code": code},
        )
        assert ok.status_code == 200
        assert ok.json()["authenticated"] is True
        assert ok.json()["user"]["email"] == "finanzas@gmail.com"
        assert ok.json()["user"]["verified_2fa"] is True
        assert len(inbox) == 2  # OTP + alerta automática de inicio de sesión

        # 6. /api/auth/me reconoce la cookie de sesión
        me1 = client.get("/api/auth/me")
        assert me1.status_code == 200
        assert me1.json()["authenticated"] is True
        assert me1.json()["user"]["email"] == "finanzas@gmail.com"

        # 7. Logout revoca sesión
        out = client.post("/api/auth/logout")
        assert out.status_code == 200
        me2 = client.get("/api/auth/me")
        assert me2.json()["authenticated"] is False


def test_oauth_gdrive_callback_triggers_smtp_2fa_challenge(tmp_path: Path) -> None:
    """Al volver de Google OAuth con permisos de Drive, dispara 2FA automático por SMTP."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=tmp_path / "data",
        auth_enabled=True,
        auth_require_2fa=True,
        gdrive_client_id="gd-oauth-id",
        gdrive_client_secret="gd-oauth-secret",  # noqa: S106
        smtp_host="smtp.gmail.com",
        smtp_username="bot@empresa.cl",
        smtp_password="smtp-secret-value",  # noqa: S106
    )
    app = create_app(settings)
    inbox: list[EmailMessage] = []
    mailer = SMTPMailer(
        settings,
        smtp_factory=lambda _h, _p, timeout=15.0: _FakeSMTPServer(inbox),
    )
    app.state.service.auth = AuthService(settings, audit=app.state.service.audit, mailer=mailer)

    def gd_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200,
                json={"access_token": "tok-1", "refresh_token": "ref-1", "expires_in": 3600},
            )
        if url == "https://www.googleapis.com/oauth2/v2/userinfo":
            return httpx.Response(200, json={"email": "max@gmail.com"})
        return httpx.Response(404)

    mock_gd = httpx.Client(transport=httpx.MockTransport(gd_handler))
    secrets_store = CloudSecretStore(settings.resolved_db_dir)
    app.state.service.cloud._providers["gdrive"] = GoogleDriveProvider(
        settings, secrets_store, http_client=mock_gd
    )

    with TestClient(app) as client:
        # 1. Iniciar login con correo Gmail -> redirige a Google Drive OAuth
        res = client.post("/api/auth/login-email", json={"email": "max@gmail.com"})
        assert res.status_code == 200
        assert res.json()["mode"] == "oauth"
        auth_url = res.json()["auth_url"]
        state = parse_qs(urlparse(auth_url).query)["state"][0]

        # 2. Callback de Google -> obtiene max@gmail.com y dispara código 2FA vía SMTP
        cb = client.get(
            f"/api/cloud/gdrive/callback?code=google-code-1&state={state}",
            follow_redirects=False,
        )
        assert cb.status_code == 302
        location = cb.headers["location"]
        assert "auth_2fa_challenge=" in location
        assert len(inbox) == 1
        assert inbox[0]["To"] == "max@gmail.com"

        challenge_id = parse_qs(urlparse(location).query)["auth_2fa_challenge"][0]
        otp = _extract_6digit_code(inbox[0])

        # 3. Verificar código 2FA -> sesión autenticada + Drive conectado
        verify = client.post(
            "/api/auth/2fa/verify",
            json={"challenge_id": challenge_id, "code": otp},
        )
        assert verify.status_code == 200
        assert verify.json()["user"]["email"] == "max@gmail.com"
        assert verify.json()["user"]["verified_2fa"] is True

    mock_gd.close()


def test_security_audit_regressions_middleware_actor_and_callback_errors(tmp_path: Path) -> None:
    """Regresiones de auditoría: middleware 401, actor real post-OAuth, error OAuth y SMTP test."""
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        data_dir=tmp_path / "data",
        auth_enabled=True,
        auth_require_2fa=False,
        gdrive_client_id="gd-sec-id",
        gdrive_client_secret="gd-sec-secret",  # noqa: S106
        smtp_host="smtp.gmail.com",
        smtp_username="bot@empresa.cl",
        smtp_password="abcd efgh ijkl mnop",  # noqa: S106
    )
    app = create_app(settings)
    inbox: list[EmailMessage] = []
    mailer = SMTPMailer(
        settings,
        smtp_factory=lambda _h, _p, timeout=15.0: _FakeSMTPServer(inbox),
    )
    app.state.service.auth = AuthService(settings, audit=app.state.service.audit, mailer=mailer)

    def gd_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://oauth2.googleapis.com/token":
            return httpx.Response(
                200,
                json={"access_token": "tok-sec", "refresh_token": "ref-sec", "expires_in": 3600},
            )
        if url == "https://www.googleapis.com/oauth2/v2/userinfo":
            return httpx.Response(200, json={"email": "max.real@gmail.com"})
        return httpx.Response(404)

    mock_gd = httpx.Client(transport=httpx.MockTransport(gd_handler))
    secrets_store = CloudSecretStore(settings.resolved_db_dir)
    app.state.service.cloud._providers["gdrive"] = GoogleDriveProvider(
        settings, secrets_store, http_client=mock_gd
    )

    with TestClient(app) as client:
        # 1. Endpoints protegidos rechazan sin cookie con 401
        assert client.get("/api/documents").status_code == 401
        assert client.get("/api/cloud/providers").status_code == 401
        assert client.get("/api/health").status_code == 200

        # 2. Callback OAuth cancelado redirige limpiamente a /?auth_error=...
        err_cb = client.get(
            "/api/cloud/gdrive/callback?error=access_denied",
            follow_redirects=False,
        )
        assert err_cb.status_code == 302
        assert "auth_error=" in err_cb.headers["location"]

        # 3. Botón "Continuar con Google" (actor inicial local_user) guarda token bajo correo real
        auth_res = client.get("/api/cloud/gdrive/auth-url")
        assert auth_res.status_code == 200
        state = parse_qs(urlparse(auth_res.json()["auth_url"]).query)["state"][0]

        cb_ok = client.get(
            f"/api/cloud/gdrive/callback?code=ok-code&state={state}",
            follow_redirects=False,
        )
        assert cb_ok.status_code == 302
        assert "cloud_connected=gdrive" in cb_ok.headers["location"]

        # 4. Ya con cookie, /api/cloud/providers muestra Drive CONECTADO incluso si intentan
        #    suplantar ?actor=atacante@evil.com
        provs = client.get("/api/cloud/providers?actor=atacante@evil.com")
        assert provs.status_code == 200
        gd = next(p for p in provs.json() if p["provider_id"] == "gdrive")
        assert gd["connected"] is True
        assert gd["account_label"] == "max.real@gmail.com"

        # 5. Prueba de envío SMTP
        test_mail = client.post("/api/auth/smtp/test")
        assert test_mail.status_code == 200
        assert test_mail.json()["recipient"] == "max.real@gmail.com"

    # 6. Secreto de sesión persistido en .session_secret sobrevive reinicios
    reloaded = AuthService(settings)
    assert reloaded._secret == app.state.service.auth._secret
    mock_gd.close()
