"""Cliente SMTP empresarial con diseño comercial HTML para 2FA, respaldos y alertas."""

from __future__ import annotations

import io
import smtplib
import ssl
from collections.abc import Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_LOGO_CANDIDATES = (
    _PROJECT_ROOT / "frontend" / "public" / "img" / "max_andres_head_256.webp",
    _PROJECT_ROOT / "frontend" / "dist" / "img" / "max_andres_head_256.webp",
)


@lru_cache(maxsize=1)
def _load_inline_logo_png() -> bytes | None:
    """Carga el logo del proyecto y lo convierte a PNG 96x96 para máxima compatibilidad email."""
    logo_path = next((p for p in _LOGO_CANDIDATES if p.is_file()), None)
    if logo_path is None:
        return None
    try:
        from PIL import Image

        with Image.open(logo_path) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail((96, 96))
            buf = io.BytesIO()
            rgba.save(buf, format="PNG", optimize=True)
            return buf.getvalue()
    except Exception as exc:
        logger.warning("smtp_logo_load_failed", module_folder="app/auth", error=str(exc))
        return None


class SMTPDeliveryError(RuntimeError):
    """Error controlado al intentar enviar un correo mediante SMTP."""


def _render_enterprise_email(
    *,
    preheader: str,
    badge: str,
    badge_bg: str,
    badge_color: str,
    accent_color: str,
    title: str,
    subtitle: str,
    body_html: str,
    footer_note: str,
    has_inline_logo: bool = False,
) -> str:
    """Plantilla HTML comercial empresarial compatible con Gmail, Outlook y Apple Mail."""
    year = datetime.now(UTC).year
    logo_cell_html = (
        """<td style="width:44px;height:44px;vertical-align:middle;">
             <img src="cid:brand_logo" alt="Compresor Documental Pro" width="42" height="42"
                  style="display:block;width:42px;height:42px;border-radius:10px;
                         border:1px solid rgba(255,255,255,0.22);" />
           </td>"""
        if has_inline_logo
        else """<td style="width:38px;height:38px;border-radius:10px;
                   background-color:#2563eb;text-align:center;
                   vertical-align:middle;color:#ffffff;font-weight:800;
                   font-size:15px;letter-spacing:0.03em;">
          CD
        </td>"""
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
</head>
<body style="margin:0;padding:0;background-color:#eef2f7;
             font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
             color:#0f172a;-webkit-font-smoothing:antialiased;">
  <div style="display:none;max-height:0;overflow:hidden;opacity:0;font-size:1px;line-height:1px;">
    {preheader}
  </div>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
         style="background-color:#eef2f7;padding:32px 14px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="max-width:600px;background-color:#ffffff;border-radius:16px;
                      border:1px solid #dbe3ee;overflow:hidden;
                      box-shadow:0 12px 32px rgba(15,23,42,0.08);">
          <!-- Cabecera comercial corporativa -->
          <tr>
            <td style="background-color:#0b162c;padding:24px 32px;
                       border-bottom:4px solid {accent_color};">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                <tr>
                  <td valign="middle">
                    <table role="presentation" cellspacing="0" cellpadding="0" border="0">
                      <tr>
                        {logo_cell_html}
                        <td style="padding-left:12px;">
                          <div style="color:#ffffff;font-size:16px;font-weight:700;
                                      line-height:1.2;letter-spacing:-0.01em;">
                            Compresor Documental Universal Pro
                          </div>
                          <div style="color:#94a3b8;font-size:12px;margin-top:2px;">
                            Seguridad y Optimización Documental Empresarial
                          </div>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td align="right" valign="middle">
                    <span style="display:inline-block;padding:5px 12px;border-radius:999px;
                                 background-color:{badge_bg};color:{badge_color};
                                 font-size:11px;font-weight:700;letter-spacing:0.05em;">
                      {badge}
                    </span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Contenido principal -->
          <tr>
            <td style="padding:32px 32px 16px 32px;">
              <h1 style="margin:0 0 10px 0;font-size:22px;line-height:1.28;
                         color:#0f172a;font-weight:800;letter-spacing:-0.02em;">
                {title}
              </h1>
              <p style="margin:0 0 24px 0;font-size:14.5px;line-height:1.65;color:#475569;">
                {subtitle}
              </p>
              {body_html}
            </td>
          </tr>

          <!-- Banda de confianza -->
          <tr>
            <td style="padding:0 32px 20px 32px;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
                     style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;">
                <tr>
                  <td align="center" style="padding:10px 8px;font-size:11.5px;color:#475569;
                                            font-weight:600;">
                    &#128274; Cifrado AES-256-GCM &nbsp;&middot;&nbsp;
                    &#9989; Integridad SHA-256 &nbsp;&middot;&nbsp;
                    &#128187; Procesamiento Local-First
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Pie institucional -->
          <tr>
            <td style="padding:20px 32px 26px 32px;background-color:#f8fafc;
                       border-top:1px solid #e2e8f0;">
              <p style="margin:0 0 10px 0;font-size:12px;line-height:1.6;color:#64748b;">
                {footer_note}
              </p>
              <p style="margin:0;font-size:11px;color:#94a3b8;">
                &copy; {year} Compresor Documental Universal Pro · Correo automático de seguridad.
                Por favor, no respondas a este mensaje.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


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
        self._logo_png: bytes | None = _load_inline_logo_png()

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
        """Envía código de verificación 2FA de 6 dígitos con diseño comercial empresarial."""
        minutes = max(1, ttl_seconds // 60)
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        subject = f"[{code}] Tu código de acceso seguro — Compresor Documental Pro"
        plain = (
            "COMPRESOR DOCUMENTAL UNIVERSAL PRO — VERIFICACIÓN EN 2 PASOS (2FA)\n\n"
            f"Tu código de acceso temporal de 6 dígitos es: {code}\n"
            f"Validez: {minutes} minuto(s)\n"
            f"Cuenta: {to_email}\n"
            f"Proveedor: {provider_label}\n"
            f"Fecha (UTC): {timestamp}\n\n"
            "Nunca compartas este código. Si no reconoces este acceso, ignora este mensaje."
        )
        body_html = f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#f8fafc;border:1px solid #cbd5e1;
                      border-top:4px solid #2563eb;border-radius:12px;margin-bottom:22px;">
          <tr>
            <td align="center" style="padding:24px 20px;">
              <div style="font-size:11.5px;font-weight:700;text-transform:uppercase;
                          letter-spacing:0.1em;color:#2563eb;margin-bottom:10px;">
                Código de verificación de un solo uso
              </div>
              <div style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
                          font-size:38px;font-weight:800;letter-spacing:12px;color:#0f172a;
                          padding-left:12px;">
                {code}
              </div>
              <div style="margin-top:12px;display:inline-block;padding:4px 12px;
                          border-radius:999px;background-color:#eff6ff;color:#1d4ed8;
                          font-size:12px;font-weight:600;">
                Válido por {minutes} minuto(s)
              </div>
            </td>
          </tr>
        </table>

        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#ffffff;border:1px solid #e2e8f0;border-radius:12px;
                      font-size:13px;margin-bottom:12px;">
          <tr>
            <td style="padding:11px 16px;color:#64748b;border-bottom:1px solid #f1f5f9;">
              Cuenta solicitante
            </td>
            <td align="right" style="padding:11px 16px;font-weight:600;color:#0f172a;
                                     border-bottom:1px solid #f1f5f9;">{to_email}</td>
          </tr>
          <tr>
            <td style="padding:11px 16px;color:#64748b;border-bottom:1px solid #f1f5f9;">
              Servicio de acceso
            </td>
            <td align="right" style="padding:11px 16px;font-weight:600;color:#0f172a;
                                     border-bottom:1px solid #f1f5f9;">{provider_label}</td>
          </tr>
          <tr>
            <td style="padding:11px 16px;color:#64748b;">Fecha y hora (UTC)</td>
            <td align="right" style="padding:11px 16px;font-family:monospace;color:#334155;">
              {timestamp}
            </td>
          </tr>
        </table>
        """
        html = _render_enterprise_email(
            preheader=f"Tu código de verificación es {code}. Expira en {minutes} minuto(s).",
            badge="VERIFICACIÓN 2FA",
            badge_bg="#1e3a8a",
            badge_color="#bfdbfe",
            accent_color="#2563eb",
            title="Confirma tu inicio de sesión",
            subtitle=(
                "Ingresa este código de 6 dígitos en la pantalla de acceso para abrir tu sesión "
                "segura de 30 días en Compresor Documental Universal Pro."
            ),
            body_html=body_html,
            has_inline_logo=self._logo_png is not None,
            footer_note=(
                "Consejo de seguridad: nunca compartas este código con terceros. Si no fuiste tú "
                "quien solicitó el acceso, puedes ignorar este correo con total tranquilidad."
            ),
        )
        self._send_message(to_email=to_email, subject=subject, plain=plain, html=html, kind="otp")

    def send_2fa_enabled_with_backup_codes(
        self,
        *,
        to_email: str,
        backup_codes: list[str],
        regenerated: bool = False,
    ) -> None:
        """Envía correo comercial empresarial con confirmación 2FA y los 8 códigos de respaldo."""
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        action_title = (
            "Nuevos códigos de respaldo 2FA generados"
            if regenerated
            else "Doble factor de seguridad (2FA) activado"
        )
        subject = f"{action_title} — Códigos de respaldo | Compresor Pro"
        codes_plain = "\n".join(f"  {idx + 1}. {code}" for idx, code in enumerate(backup_codes))
        plain = (
            f"COMPRESOR DOCUMENTAL UNIVERSAL PRO — {action_title.upper()}\n\n"
            f"Cuenta protegida: {to_email}\n"
            f"Fecha (UTC): {timestamp}\n\n"
            "CÓDIGOS DE RESPALDO DE UN SOLO USO (guárdalos en un lugar seguro):\n"
            f"{codes_plain}\n\n"
            "Cada código puede usarse una sola vez si no tienes acceso temporal a tu correo.\n"
            "El servidor almacena únicamente hashes SHA-256 con sal de estos códigos."
        )

        rows_html: list[str] = []
        for idx in range(0, len(backup_codes), 2):
            c1 = backup_codes[idx]
            n1 = idx + 1
            c2 = backup_codes[idx + 1] if idx + 1 < len(backup_codes) else ""
            n2 = idx + 2
            c2_cell = (
                f"""<td width="50%" style="padding:6px;">
                  <div style="background-color:#ffffff;border:1px solid #cbd5e1;
                              border-radius:10px;padding:11px 14px;text-align:center;">
                    <span style="font-size:11px;color:#94a3b8;font-weight:700;
                                 margin-right:6px;">#{n2}</span>
                    <span style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
                                 font-size:15px;font-weight:700;letter-spacing:2px;color:#0f172a;">
                      {c2}
                    </span>
                  </div>
                </td>"""
                if c2
                else '<td width="50%" style="padding:6px;"></td>'
            )
            rows_html.append(
                f"""<tr>
                  <td width="50%" style="padding:6px;">
                    <div style="background-color:#ffffff;border:1px solid #cbd5e1;
                                border-radius:10px;padding:11px 14px;text-align:center;">
                      <span style="font-size:11px;color:#94a3b8;font-weight:700;
                                   margin-right:6px;">#{n1}</span>
                      <span style="font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
                                   font-size:15px;font-weight:700;letter-spacing:2px;
                                   color:#0f172a;">
                        {c1}
                      </span>
                    </div>
                  </td>
                  {c2_cell}
                </tr>"""
            )

        body_html = f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:12px;
                      margin-bottom:20px;">
          <tr>
            <td style="padding:14px 18px;font-size:13.5px;line-height:1.5;color:#065f46;">
              <strong>&#9989; Cuenta protegida:</strong> <strong>{to_email}</strong> ahora cuenta
              con autenticación en 2 pasos (2FA) y respaldo de emergencia.
            </td>
          </tr>
        </table>

        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#f8fafc;border:1px solid #cbd5e1;border-radius:14px;
                      margin-bottom:20px;">
          <tr>
            <td style="padding:18px 16px 14px 16px;">
              <div style="font-size:12px;font-weight:700;text-transform:uppercase;
                          letter-spacing:0.07em;color:#334155;margin-bottom:4px;
                          padding-left:6px;">
                Tus {len(backup_codes)} códigos de respaldo de un solo uso
              </div>
              <div style="font-size:12.5px;color:#64748b;margin-bottom:12px;padding-left:6px;">
                Úsalos en la pantalla de 2FA si en algún momento no puedes recibir correos.
              </div>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">
                {"".join(rows_html)}
              </table>
            </td>
          </tr>
        </table>

        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#fffbeb;border:1px solid #fde68a;border-radius:12px;
                      margin-bottom:14px;">
          <tr>
            <td style="padding:14px 18px;font-size:12.5px;line-height:1.6;color:#92400e;">
              <strong>Cómo resguardar tus códigos:</strong><br/>
              &bull; Guárdalos en un gestor de contraseñas o en un lugar físico seguro.<br/>
              &bull; Cada código se invalida automáticamente tras un único uso.<br/>
              &bull; Por norma ISO/IEC 27001, el servidor solo conserva hashes SHA-256 con sal.
            </td>
          </tr>
        </table>

        <p style="margin:0;font-size:12px;color:#64748b;">
          Registro de auditoría: <span style="font-family:monospace;">{timestamp}</span>
        </p>
        """
        html = _render_enterprise_email(
            preheader=(
                f"2FA activado para {to_email}. Incluye tus {len(backup_codes)} códigos de "
                "respaldo de un solo uso."
            ),
            badge="2FA ACTIVO",
            badge_bg="#065f46",
            badge_color="#a7f3d0",
            accent_color="#10b981",
            title=action_title,
            subtitle=(
                "Tu espacio de trabajo ahora tiene doble capa de protección. Guarda los siguientes "
                "códigos de respaldo para garantizar acceso continuo en caso de emergencia."
            ),
            body_html=body_html,
            has_inline_logo=self._logo_png is not None,
            footer_note=(
                "Si no solicitaste esta activación, cierra sesión de inmediato en Compresor "
                "Documental Pro y actualiza la seguridad de tu cuenta de correo."
            ),
        )
        self._send_message(
            to_email=to_email, subject=subject, plain=plain, html=html, kind="2fa_backup_codes"
        )

    def send_login_alert(
        self,
        *,
        to_email: str,
        provider_label: str,
        verified_2fa: bool,
    ) -> None:
        """Envía alerta corporativa de inicio de sesión exitoso."""
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        mfa_text = (
            "Doble factor (2FA) verificado" if verified_2fa else "OAuth 2.0 oficial verificado"
        )
        subject = "Nuevo inicio de sesión confirmado — Compresor Documental Pro"
        plain = (
            "COMPRESOR DOCUMENTAL UNIVERSAL PRO — INICIO DE SESIÓN CONFIRMADO\n\n"
            f"- Cuenta: {to_email}\n"
            f"- Servicio conectado: {provider_label}\n"
            f"- Verificación: {mfa_text}\n"
            f"- Fecha y hora (UTC): {timestamp}\n\n"
            "Tus archivos originales nunca se modifican ni se eliminan automáticamente."
        )
        body_html = f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;
                      font-size:13.5px;margin-bottom:18px;">
          <tr>
            <td style="padding:12px 16px;color:#64748b;border-bottom:1px solid #e2e8f0;">
              Cuenta autenticada
            </td>
            <td align="right" style="padding:12px 16px;font-weight:700;color:#0f172a;
                                     border-bottom:1px solid #e2e8f0;">{to_email}</td>
          </tr>
          <tr>
            <td style="padding:12px 16px;color:#64748b;border-bottom:1px solid #e2e8f0;">
              Servicio conectado
            </td>
            <td align="right" style="padding:12px 16px;font-weight:600;color:#0f172a;
                                     border-bottom:1px solid #e2e8f0;">{provider_label}</td>
          </tr>
          <tr>
            <td style="padding:12px 16px;color:#64748b;border-bottom:1px solid #e2e8f0;">
              Nivel de verificación
            </td>
            <td align="right" style="padding:12px 16px;font-weight:700;color:#059669;
                                     border-bottom:1px solid #e2e8f0;">{mfa_text}</td>
          </tr>
          <tr>
            <td style="padding:12px 16px;color:#64748b;">Fecha y hora (UTC)</td>
            <td align="right" style="padding:12px 16px;font-family:monospace;color:#334155;">
              {timestamp}
            </td>
          </tr>
        </table>
        <div style="font-size:13px;line-height:1.6;color:#475569;padding:12px 16px;
                    background-color:#eff6ff;border:1px solid #bfdbfe;border-radius:10px;">
          Tu sesión segura permanecerá activa por <strong>30 días</strong>. Puedes cerrarla en
          cualquier momento desde el botón <strong>Salir</strong> en la barra superior.
        </div>
        """
        html = _render_enterprise_email(
            preheader=f"Acceso confirmado para {to_email} mediante {provider_label}.",
            badge="TRAZABILIDAD",
            badge_bg="#1e293b",
            badge_color="#e2e8f0",
            accent_color="#2563eb",
            title="Inicio de sesión confirmado",
            subtitle=(
                "Te informamos de este acceso autorizado para mantener el control y trazabilidad "
                "completa sobre tus documentos y nube conectada."
            ),
            body_html=body_html,
            has_inline_logo=self._logo_png is not None,
            footer_note=(
                "Si no reconoces este acceso, cierra tu sesión inmediatamente y revisa los "
                "permisos de aplicaciones conectadas en tu cuenta de Google o Microsoft."
            ),
        )
        self._send_message(
            to_email=to_email, subject=subject, plain=plain, html=html, kind="login_alert"
        )

    def send_test_email(self, *, to_email: str) -> None:
        """Envía correo comercial de prueba para confirmar que SMTP funciona correctamente."""
        timestamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
        subject = "Servicio de correo verificado — Compresor Documental Pro"
        plain = (
            "COMPRESOR DOCUMENTAL UNIVERSAL PRO — PRUEBA SMTP EXITOSA\n\n"
            f"Tu servidor SMTP funciona correctamente para {to_email} ({timestamp}).\n"
            "Los códigos 2FA, códigos de respaldo y alertas de seguridad se entregarán aquí."
        )
        body_html = f"""
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#ecfdf5;border:1px solid #a7f3d0;border-radius:12px;
                      margin-bottom:16px;">
          <tr>
            <td style="padding:16px 18px;font-size:13.5px;line-height:1.6;color:#065f46;">
              <strong>&#9989; Servidor SMTP operativo</strong><br/>
              Destinatario verificado: <strong>{to_email}</strong><br/>
              Fecha (UTC): <span style="font-family:monospace;">{timestamp}</span>
            </td>
          </tr>
        </table>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="background-color:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;
                      font-size:13px;color:#334155;">
          <tr>
            <td style="padding:14px 18px;line-height:1.7;">
              <strong>Servicios de correo habilitados:</strong><br/>
              &#10003; Códigos temporales 2FA de 6 dígitos al iniciar sesión.<br/>
              &#10003; Envío automático de 8 códigos de respaldo al activar 2FA.<br/>
              &#10003; Alertas automáticas de trazabilidad ante nuevos accesos.
            </td>
          </tr>
        </table>
        """
        html = _render_enterprise_email(
            preheader=f"Conexión SMTP verificada para {to_email}.",
            badge="SMTP ACTIVO",
            badge_bg="#065f46",
            badge_color="#a7f3d0",
            accent_color="#10b981",
            title="Tu servicio de correo está listo",
            subtitle=(
                "La configuración SMTP de Compresor Documental Universal Pro respondió "
                "correctamente y ya puede enviar notificaciones de seguridad."
            ),
            body_html=body_html,
            has_inline_logo=self._logo_png is not None,
            footer_note="Este es un correo automático de verificación de infraestructura.",
        )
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
        if self._logo_png is not None:
            html_part = msg.get_body(preferencelist=("html",))
            if html_part is not None:
                html_part.add_related(
                    self._logo_png,
                    maintype="image",
                    subtype="png",
                    cid="<brand_logo>",
                    filename="logo.png",
                    disposition="inline",
                )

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
                smtp_pass = raw_pass.replace(" ", "") if "gmail" in host.lower() else raw_pass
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
