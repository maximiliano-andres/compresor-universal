"""Módulo independiente de autenticación por correo (Google/Outlook), 2FA y SMTP."""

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
    "SMTPDeliveryError",
    "SMTPMailer",
    "TwoFactorChallengeInfo",
    "detect_provider_for_email",
    "mask_email",
]
