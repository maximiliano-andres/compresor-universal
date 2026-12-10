"""Servicio de autenticación por correo (Gmail / Outlook), 2FA OTP y sesiones HMAC."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.audit.engine import AuditEngine
from app.auth.mfa_store import MFAUserStore, User2FAStatus
from app.auth.smtp_mailer import SMTPDeliveryError, SMTPMailer
from app.core import json_fast
from app.core.config import Settings
from app.core.enums import AuditAction
from app.core.logging import get_logger
from app.core.models import FrozenModel

logger = get_logger(__name__)

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_RESEND_COOLDOWN_SECONDS = 25.0


class AuthError(RuntimeError):
    """Error de autenticación o verificación 2FA."""

    def __init__(self, message: str, *, code: str = "auth_error", status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


class AuthUserSession(FrozenModel):
    """Sesión autenticada del usuario (nunca contiene secretos ni contraseñas)."""

    email: str
    provider_id: str  # gdrive | onedrive | email_otp
    verified_2fa: bool = False
    logged_in_at: str
    expires_at: float


class TwoFactorChallengeInfo(FrozenModel):
    """Información pública devuelta al frontend cuando se requiere código 2FA por correo."""

    challenge_id: str
    masked_email: str
    provider_id: str
    expires_in_seconds: int


@dataclass
class _PendingChallenge:
    challenge_id: str
    email: str
    provider_id: str
    salt: str
    code_hash: str
    expires_at: float
    last_sent_at: float
    attempts: int = 0


def mask_email(email: str) -> str:
    """Enmascara parcialmente un correo para mostrarlo en pantalla (ej. ma***@gmail.com)."""
    parts = email.split("@", 1)
    if len(parts) != 2:
        return "***"
    local, domain = parts
    visible = local[:2] if len(local) > 2 else local[:1]
    return f"{visible}***@{domain}"


def detect_provider_for_email(email: str) -> str | None:
    """Sugiere el proveedor de nube según el dominio del correo electrónico."""
    domain = email.strip().lower().split("@")[-1]
    if domain in {"gmail.com", "googlemail.com"}:
        return "gdrive"
    if (
        domain.startswith("outlook.")
        or domain.startswith("hotmail.")
        or domain.startswith("live.")
        or domain == "msn.com"
    ):
        return "onedrive"
    return None


class AuthService:
    """Gestiona login por correo real, desafíos 2FA por SMTP y cookies de sesión HMAC-SHA256."""

    def __init__(
        self,
        settings: Settings,
        *,
        audit: AuditEngine | None = None,
        mailer: SMTPMailer | None = None,
    ) -> None:
        self._settings = settings
        self._audit = audit
        self._mailer = mailer or SMTPMailer(settings)
        self._secret = self._load_or_create_secret(settings)
        self._mfa_store = MFAUserStore(settings.resolved_db_dir)
        self._lock = threading.Lock()
        self._challenges: dict[str, _PendingChallenge] = {}
        self._revoked_tokens: set[str] = set()

    def is_2fa_required_for_user(self, email: str) -> bool:
        """Indica si el usuario requiere 2FA en el login (respetando su configuración + SMTP)."""
        if not self.smtp_configured:
            return False
        return self._mfa_store.is_enabled(email, default_enabled=self._settings.auth_require_2fa)

    def get_user_2fa_status(self, email: str) -> User2FAStatus:
        clean_email = self.validate_email(email)
        return self._mfa_store.get_status(
            clean_email,
            default_enabled=self._settings.auth_require_2fa,
            smtp_configured=self.smtp_configured,
        )

    def enable_user_2fa(
        self, email: str, *, regenerate: bool = False
    ) -> tuple[User2FAStatus, list[str]]:
        """Activa 2FA (o regenera códigos), guarda hashes y envía correo con códigos de respaldo."""
        clean_email = self.validate_email(email)
        if not self.smtp_configured:
            raise AuthError(
                "Para activar el doble factor (2FA) primero configura SMTP en .env "
                "(COMPRESOR_SMTP_USERNAME y COMPRESOR_SMTP_PASSWORD).",
                code="smtp_not_configured",
                status_code=400,
            )
        plain_codes, _rec = self._mfa_store.enable_and_set_backup_codes(clean_email)
        try:
            self._mailer.send_2fa_enabled_with_backup_codes(
                to_email=clean_email,
                backup_codes=plain_codes,
                regenerated=regenerate,
            )
        except SMTPDeliveryError as exc:
            raise AuthError(str(exc), code="smtp_failed", status_code=502) from exc

        action_name = "auth_2fa_backup_codes_regenerated" if regenerate else "auth_2fa_enabled"
        if self._audit is not None:
            self._audit.log(
                action=AuditAction.REGISTER,
                outcome=action_name,
                actor=clean_email,
                technique="mfa_smtp_backup_codes",
                metadata={"backup_codes_count": len(plain_codes)},
            )
        logger.info(
            action_name,
            module_folder="app/auth",
            actor=clean_email,
            backup_codes_count=len(plain_codes),
        )
        return self.get_user_2fa_status(clean_email), plain_codes

    def disable_user_2fa(self, email: str) -> User2FAStatus:
        clean_email = self.validate_email(email)
        self._mfa_store.disable(clean_email)
        if self._audit is not None:
            self._audit.log(
                action=AuditAction.SKIP,
                outcome="auth_2fa_disabled",
                actor=clean_email,
                technique="mfa_disabled",
            )
        logger.info("auth_2fa_disabled", module_folder="app/auth", actor=clean_email)
        return self.get_user_2fa_status(clean_email)

    @staticmethod
    def _load_or_create_secret(settings: Settings) -> bytes:
        if settings.auth_session_secret:
            return settings.auth_session_secret.encode("utf-8")
        secret_path: Path = (settings.resolved_db_dir / ".session_secret").resolve()
        if secret_path.is_file():
            raw = secret_path.read_bytes().strip()
            if len(raw) >= 32:
                return raw
        secret_path.parent.mkdir(parents=True, exist_ok=True)
        generated = secrets.token_hex(32).encode("ascii")
        tmp = secret_path.with_suffix(".tmp")
        tmp.write_bytes(generated)
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, secret_path)
        return generated

    def send_test_email(self, *, to_email: str) -> None:
        clean_email = self.validate_email(to_email)
        try:
            self._mailer.send_test_email(to_email=clean_email)
        except SMTPDeliveryError as exc:
            raise AuthError(str(exc), code="smtp_failed", status_code=502) from exc

    @property
    def auth_enabled(self) -> bool:
        return self._settings.auth_enabled

    @property
    def require_2fa(self) -> bool:
        return self._settings.auth_require_2fa

    @property
    def smtp_configured(self) -> bool:
        return self._mailer.is_configured

    @staticmethod
    def validate_email(email: str) -> str:
        clean = email.strip().lower()
        if not clean or not _EMAIL_RE.match(clean):
            raise AuthError(
                "Ingresa un correo electrónico real y válido (ej. usuario@gmail.com o "
                "usuario@outlook.com).",
                code="invalid_email",
                status_code=400,
            )
        return clean

    def create_2fa_challenge(
        self,
        *,
        email: str,
        provider_id: str,
    ) -> TwoFactorChallengeInfo:
        """Genera un código OTP de 6 dígitos, lo guarda hasheado y lo envía por SMTP."""
        clean_email = self.validate_email(email)
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        code_hash = self._hash_code(salt, code)
        challenge_id = secrets.token_urlsafe(24)
        now = time.monotonic()
        ttl = self._settings.auth_otp_ttl_seconds
        provider_label = self._provider_label(provider_id)

        try:
            self._mailer.send_otp_code(
                to_email=clean_email,
                code=code,
                ttl_seconds=ttl,
                provider_label=provider_label,
            )
        except SMTPDeliveryError as exc:
            raise AuthError(str(exc), code="smtp_failed", status_code=502) from exc

        with self._lock:
            self._prune_expired_challenges()
            self._challenges[challenge_id] = _PendingChallenge(
                challenge_id=challenge_id,
                email=clean_email,
                provider_id=provider_id,
                salt=salt,
                code_hash=code_hash,
                expires_at=now + ttl,
                last_sent_at=now,
            )

        logger.info(
            "auth_2fa_challenge_created",
            module_folder="app/auth",
            recipient=clean_email,
            provider=provider_id,
            ttl_seconds=ttl,
        )
        return TwoFactorChallengeInfo(
            challenge_id=challenge_id,
            masked_email=mask_email(clean_email),
            provider_id=provider_id,
            expires_in_seconds=ttl,
        )

    def resend_2fa_challenge(self, challenge_id: str) -> TwoFactorChallengeInfo:
        """Genera y reenvía un nuevo código OTP respetando un cooldown anti-spam."""
        now = time.monotonic()
        with self._lock:
            challenge = self._challenges.get(challenge_id)
            if challenge is None or now > challenge.expires_at:
                self._challenges.pop(challenge_id, None)
                raise AuthError(
                    "El desafío de verificación expiró. Inicia sesión nuevamente.",
                    code="challenge_expired",
                    status_code=400,
                )
            remaining_cooldown = _RESEND_COOLDOWN_SECONDS - (now - challenge.last_sent_at)
            if remaining_cooldown > 0:
                raise AuthError(
                    f"Espera {int(remaining_cooldown) + 1}s antes de solicitar otro código.",
                    code="resend_cooldown",
                    status_code=429,
                )
            email = challenge.email
            provider_id = challenge.provider_id

        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        code_hash = self._hash_code(salt, code)
        ttl = self._settings.auth_otp_ttl_seconds

        try:
            self._mailer.send_otp_code(
                to_email=email,
                code=code,
                ttl_seconds=ttl,
                provider_label=self._provider_label(provider_id),
            )
        except SMTPDeliveryError as exc:
            raise AuthError(str(exc), code="smtp_failed", status_code=502) from exc

        with self._lock:
            existing = self._challenges.get(challenge_id)
            if existing is not None:
                existing.salt = salt
                existing.code_hash = code_hash
                existing.expires_at = time.monotonic() + ttl
                existing.last_sent_at = time.monotonic()
                existing.attempts = 0

        return TwoFactorChallengeInfo(
            challenge_id=challenge_id,
            masked_email=mask_email(email),
            provider_id=provider_id,
            expires_in_seconds=ttl,
        )

    def verify_2fa_challenge(
        self,
        *,
        challenge_id: str,
        code: str,
    ) -> tuple[AuthUserSession, str]:
        """Valida el código de 6 dígitos y emite una sesión autenticada firmada."""
        clean_code = code.strip().replace(" ", "")
        now = time.monotonic()

        with self._lock:
            challenge = self._challenges.get(challenge_id)
            if challenge is None or now > challenge.expires_at:
                self._challenges.pop(challenge_id, None)
                raise AuthError(
                    "El código de verificación expiró o no existe. Solicita uno nuevo.",
                    code="otp_expired",
                    status_code=400,
                )
            challenge.attempts += 1
            if challenge.attempts > self._settings.auth_otp_max_attempts:
                self._challenges.pop(challenge_id, None)
                logger.warning(
                    "auth_2fa_max_attempts",
                    module_folder="app/auth",
                    recipient=challenge.email,
                )
                raise AuthError(
                    "Demasiados intentos fallidos. Inicia sesión nuevamente.",
                    code="otp_locked",
                    status_code=429,
                )
            expected_hash = challenge.code_hash
            actual_hash = self._hash_code(challenge.salt, clean_code)
            matched_otp = hmac.compare_digest(actual_hash, expected_hash)
            matched_backup = False
            if not matched_otp:
                matched_backup = self._mfa_store.consume_backup_code(challenge.email, code)
            if not matched_otp and not matched_backup:
                left = self._settings.auth_otp_max_attempts - challenge.attempts
                logger.warning(
                    "auth_2fa_invalid_code",
                    module_folder="app/auth",
                    recipient=challenge.email,
                    attempts_left=max(0, left),
                )
                raise AuthError(
                    f"Código incorrecto. Te quedan {max(0, left)} intento(s).",
                    code="otp_invalid",
                    status_code=401,
                )
            self._challenges.pop(challenge_id, None)
            email = challenge.email
            provider_id = challenge.provider_id

        if matched_backup and self._audit is not None:
            self._audit.log(
                action=AuditAction.REGISTER,
                outcome="auth_2fa_backup_code_used",
                actor=email,
                technique="mfa_backup_code",
            )
        return self.issue_session(email=email, provider_id=provider_id, verified_2fa=True)

    def issue_session(
        self,
        *,
        email: str,
        provider_id: str,
        verified_2fa: bool = False,
        send_alert: bool = True,
    ) -> tuple[AuthUserSession, str]:
        """Emite una sesión firmada HMAC-SHA256, registra auditoría y envía alerta SMTP opcional."""
        clean_email = self.validate_email(email)
        expires_at = time.time() + self._settings.auth_session_ttl_hours * 3600
        session = AuthUserSession(
            email=clean_email,
            provider_id=provider_id,
            verified_2fa=verified_2fa,
            logged_in_at=datetime.now(UTC).isoformat(),
            expires_at=expires_at,
        )
        token = self._sign_session(session)

        if self._audit is not None:
            self._audit.log(
                action=AuditAction.REGISTER,
                outcome="auth_login_succeeded",
                actor=clean_email,
                technique=f"auth_{provider_id}{'_2fa' if verified_2fa else ''}",
                metadata={"provider_id": provider_id, "verified_2fa": verified_2fa},
            )
        logger.info(
            "auth_session_created",
            module_folder="app/auth",
            actor=clean_email,
            provider=provider_id,
            verified_2fa=verified_2fa,
        )

        if send_alert and self._mailer.is_configured:
            provider_label = self._provider_label(provider_id)

            def _send_alert_bg() -> None:
                with contextlib.suppress(SMTPDeliveryError):
                    self._mailer.send_login_alert(
                        to_email=clean_email,
                        provider_label=provider_label,
                        verified_2fa=verified_2fa,
                    )

            threading.Thread(
                target=_send_alert_bg,
                name="compresor-login-alert",
                daemon=True,
            ).start()

        return session, token

    def verify_session_token(self, token: str | None) -> AuthUserSession | None:
        """Valida la firma HMAC-SHA256 y expiración de la cookie de sesión."""
        if not token or "." not in token:
            return None
        with self._lock:
            if token in self._revoked_tokens:
                return None
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            expected_sig = self._hmac_b64(payload_b64.encode("ascii"))
            if not hmac.compare_digest(sig_b64, expected_sig):
                return None
            padded = payload_b64 + "=" * (-len(payload_b64) % 4)
            raw = base64.urlsafe_b64decode(padded.encode("ascii"))
            data: dict[str, Any] = json_fast.loads(raw)
            session = AuthUserSession(**data)
            if time.time() > session.expires_at:
                return None
            return session
        except Exception:
            return None

    def revoke_session(self, token: str | None) -> None:
        if not token:
            return
        session = self.verify_session_token(token)
        with self._lock:
            self._revoked_tokens.add(token)
        if session is not None:
            if self._audit is not None:
                self._audit.log(
                    action=AuditAction.SKIP,
                    outcome="auth_logout",
                    actor=session.email,
                    technique="auth_logout",
                )
            logger.info("auth_logout", module_folder="app/auth", actor=session.email)

    def _sign_session(self, session: AuthUserSession) -> str:
        raw = json_fast.dumps_bytes(session.model_dump(mode="json"))
        payload_b64 = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
        sig_b64 = self._hmac_b64(payload_b64.encode("ascii"))
        return f"{payload_b64}.{sig_b64}"

    def _hmac_b64(self, payload: bytes) -> str:
        digest = hmac.new(self._secret, payload, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")

    @staticmethod
    def _hash_code(salt: str, code: str) -> str:
        return hashlib.sha256(f"{salt}:{code}".encode()).hexdigest()

    @staticmethod
    def _provider_label(provider_id: str) -> str:
        if provider_id == "gdrive":
            return "Google (Google Drive)"
        if provider_id == "onedrive":
            return "Microsoft Outlook (OneDrive)"
        return "Correo electrónico (2FA)"

    def _prune_expired_challenges(self) -> None:
        now = time.monotonic()
        expired = [cid for cid, c in self._challenges.items() if now > c.expires_at]
        for cid in expired:
            self._challenges.pop(cid, None)
