"""Cliente SMTP seguro para envío automático de códigos 2FA y alertas de acceso."""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SMTPDeliveryError(RuntimeError):
    """Error controlado al intentar enviar un correo mediante SMTP."""


class SMTPMailer:
    """Envía correos transaccionales HTML/texto vía SMTP (STARTTLS o SSL) sin loguear secretos."""

    def __init__(
        self,
        settings: Settings,
        *,
        smtp_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._settings = settings
        self._smtp_factory = smtp_factory

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.smtp_host
            and self._settings.smtp_username
            and self._settings.smtp_password
        )

    @property
    def from_email(self) -> str:
        return (
            self._settings.smtp_from_email
            or self._settings.smtp_username
            or "no-reply@compresor-pro.local"
        )

    def send_otp_code(
        self,
        *,
        to_email: str,
        code: str,
        ttl_seconds: int,
        provider_label: str,
    ) -> None:
        """Envía código de verificación 2FA de 6 dígitos al correo real del usuario."""
        minutes = max(1, ttl_seconds // 60)
        subject = f"Tu código de acceso ({code}) — Compresor Documental Pro"
        plain = (
            "Compresor Documental Universal Pro\n\n"
            f"Tu código de verificación en 2 pasos (2FA) es: {code}\n"
            f"Válido por {minutes} minuto(s).\n"
            f"Proveedor seleccionado: {provider_label}\n\n"
            "Si no solicitaste este acceso, ignora este mensaje."
        )
        html = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    max-width: 520px; margin: 0 auto; padding: 24px; color: #0f172a;
                    border: 1px solid #e2e8f0; border-radius: 12px;">
          <h2 style="margin: 0 0 8px; font-size: 18px; color: #0f172a;">
            Verificación de seguridad (2FA)
          </h2>
          <p style="margin: 0 0 18px; font-size: 14px; color: #475569;">
            Usa el siguiente código de 6 dígitos para confirmar tu inicio de sesión en
            <strong>Compresor Documental Universal Pro</strong> ({provider_label}):
          </p>
          <div style="background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 10px;
                      padding: 18px; text-align: center; font-size: 30px; font-weight: 700;
                      letter-spacing: 8px; color: #0f172a; font-family: monospace;">
            {code}
          </div>
          <p style="margin: 16px 0 0; font-size: 12px; color: #64748b;">
            Este código expira en <strong>{minutes} minuto(s)</strong>. Nunca compartas este código
            con terceros. Si no fuiste tú, puedes ignorar este correo.
          </p>
        </div>
        """
        self._send_message(to_email=to_email, subject=subject, plain=plain, html=html, kind="otp")

    def send_login_alert(
        self,
        *,
        to_email: str,
        provider_label: str,
        verified_2fa: bool,
    ) -> None:
        """Envía notificación automática de inicio de sesión exitoso para trazabilidad."""
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        mfa_text = "Sí (código 2FA verificado por correo)" if verified_2fa else "OAuth 2.0 oficial"
        subject = "Nuevo inicio de sesión — Compresor Documental Pro"
        plain = (
            "Compresor Documental Universal Pro\n\n"
            "Se registró un inicio de sesión autorizado en tu cuenta.\n"
            f"- Cuenta: {to_email}\n"
            f"- Proveedor: {provider_label}\n"
            f"- Verificación: {mfa_text}\n"
            f"- Fecha y hora: {timestamp}\n\n"
            "Tus archivos originales nunca se modifican ni se eliminan automáticamente."
        )
        html = f"""
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    max-width: 520px; margin: 0 auto; padding: 24px; color: #0f172a;
                    border: 1px solid #e2e8f0; border-radius: 12px;">
          <h2 style="margin: 0 0 8px; font-size: 18px; color: #0f172a;">
            Inicio de sesión confirmado
          </h2>
          <p style="margin: 0 0 14px; font-size: 14px; color: #475569;">
            Tu cuenta ha ingresado correctamente a <strong>Compresor Documental Pro</strong>.
          </p>
          <table style="width: 100%; border-collapse: collapse; font-size: 13px;">
            <tr><td style="padding: 6px 0; color: #64748b;">Cuenta</td>
                <td style="padding: 6px 0; font-weight: 600;">{to_email}</td></tr>
            <tr><td style="padding: 6px 0; color: #64748b;">Servicio conectado</td>
                <td style="padding: 6px 0; font-weight: 600;">{provider_label}</td></tr>
            <tr><td style="padding: 6px 0; color: #64748b;">Verificación</td>
                <td style="padding: 6px 0;">{mfa_text}</td></tr>
            <tr><td style="padding: 6px 0; color: #64748b;">Fecha (UTC)</td>
                <td style="padding: 6px 0; font-family: monospace;">{timestamp}</td></tr>
          </table>
        </div>
        """
        self._send_message(
            to_email=to_email, subject=subject, plain=plain, html=html, kind="login_alert"
        )

    def send_test_email(self, *, to_email: str) -> None:
        """Envía un correo de prueba para verificar que SMTP funciona correctamente."""
        subject = "Prueba de correo SMTP — Compresor Documental Pro"
        plain = (
            "Compresor Documental Universal Pro\n\n"
            "Tu configuración SMTP funciona correctamente.\n"
            "Los códigos 2FA y alertas de inicio de sesión se enviarán a este correo."
        )
        html = """
        <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    max-width: 520px; margin: 0 auto; padding: 24px; color: #0f172a;
                    border: 1px solid #e2e8f0; border-radius: 12px;">
          <h2 style="margin: 0 0 8px; font-size: 18px; color: #0f172a;">
            Conexión SMTP verificada
          </h2>
          <p style="margin: 0; font-size: 14px; color: #475569;">
            Tu servidor de correo funciona correctamente para enviar códigos 2FA y alertas de
            seguridad en <strong>Compresor Documental Pro</strong>.
          </p>
        </div>
        """
        self._send_message(to_email=to_email, subject=subject, plain=plain, html=html, kind="test")

    def _send_message(
        self,
        *,
        to_email: str,
        subject: str,
        plain: str,
        html: str,
        kind: str,
    ) -> None:
        if not self.is_configured:
            logger.warning(
                "smtp_not_configured",
                module_folder="app/auth",
                kind=kind,
                reason="Faltan credenciales SMTP (HOST, USERNAME o PASSWORD).",
            )
            raise SMTPDeliveryError(
                "El servidor SMTP no está configurado. Define COMPRESOR_SMTP_HOST, "
                "COMPRESOR_SMTP_USERNAME y COMPRESOR_SMTP_PASSWORD en .env."
            )

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.from_email
        msg["To"] = to_email
        msg.set_content(plain)
        msg.add_alternative(html, subtype="html")

        host = self._settings.smtp_host or ""
        port = self._settings.smtp_port
        timeout = self._settings.smtp_timeout_seconds

        try:
            if self._smtp_factory is not None:
                client = self._smtp_factory(host, port, timeout=timeout)
            elif self._settings.smtp_use_ssl:
                context = ssl.create_default_context()
                client = smtplib.SMTP_SSL(host, port, timeout=timeout, context=context)
            else:
                client = smtplib.SMTP(host, port, timeout=timeout)

            with client as server:
                if self._settings.smtp_use_tls and not self._settings.smtp_use_ssl:
                    server.ehlo()
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                smtp_user = (self._settings.smtp_username or "").strip()
                raw_pass = self._settings.smtp_password or ""
                # Gmail App Passwords suelen copiarse con espacios (xxxx xxxx xxxx xxxx)
                smtp_pass = (
                    raw_pass.replace(" ", "")
                    if "gmail" in host.lower()
                    else raw_pass
                )
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)

            logger.info(
                "smtp_email_sent",
                module_folder="app/auth",
                kind=kind,
                recipient=to_email,
                smtp_host=host,
            )
        except Exception as exc:
            logger.error(
                "smtp_email_failed",
                module_folder="app/auth",
                kind=kind,
                recipient=to_email,
                smtp_host=host,
                error=str(exc),
            )
            raise SMTPDeliveryError(
                f"No se pudo enviar el correo vía SMTP ({host}:{port}): {exc}"
            ) from exc
