"""Módulo independiente de autenticación por correo (Google/Outlook), 2FA y SMTP."""

from app.auth.mfa_store import MFAUserStore, User2FAStatus
from app.auth.service import (
    AuthError,
    AuthService,
    AuthUserSession,
    TwoFactorChallengeInfo,
    detect_provider_for_email,
    mask_email,
)
from app.auth.smtp_mailer import SMTPDeliveryError, SMTPMailer

__all__ = [
    "AuthError",
    "AuthService",
    "AuthUserSession",
    "MFAUserStore",
    "SMTPDeliveryError",
    "SMTPMailer",
    "TwoFactorChallengeInfo",
    "User2FAStatus",
    "detect_provider_for_email",
    "mask_email",
]
