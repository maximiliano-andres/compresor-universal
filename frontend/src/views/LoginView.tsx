import { useState, type FormEvent } from "react";
import { apiClient } from "../api/client";
import type {
  AuthMeResponse,
  AuthUserSession,
  TwoFactorChallengeInfo,
} from "../types/api";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";

interface LoginViewProps {
  authInfo: AuthMeResponse;
  initialChallenge?: TwoFactorChallengeInfo | null;
  initialError?: string | null;
  onAuthenticated: (user: AuthUserSession) => void;
}

function GoogleLogo() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.27 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62H1.29A11.98 11.98 0 0 0 0 12c0 1.94.46 3.77 1.29 5.38l3.98-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
      />
    </svg>
  );
}

function MicrosoftLogo() {
  return (
    <svg width="20" height="20" viewBox="0 0 21 21" aria-hidden="true">
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
  );
}

function BrandShieldIcon() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 2L4 5.5V11.5C4 16.8 7.4 21.4 12 22.8C16.6 21.4 20 16.8 20 11.5V5.5L12 2Z"
        stroke="#60A5FA"
        strokeWidth="1.8"
        fill="rgba(37,99,235,0.22)"
      />
      <path
        d="M8.8 12.2L11 14.4L15.6 9.8"
        stroke="#34D399"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function LoginView({
  authInfo,
  initialChallenge = null,
  initialError = null,
  onAuthenticated,
}: LoginViewProps) {
  const [email, setEmail] = useState("");
  const [selectedProvider, setSelectedProvider] = useState<"gdrive" | "onedrive">("gdrive");
  const [challenge, setChallenge] = useState<TwoFactorChallengeInfo | null>(initialChallenge);
  const [otpCode, setOtpCode] = useState("");
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [info, setInfo] = useState<string | null>(
    initialChallenge
      ? `Enviamos un código de 6 dígitos a ${initialChallenge.masked_email} para confirmar tu identidad.`
      : null,
  );

  const gdriveInfo = authInfo.oauth_providers.find((p) => p.provider_id === "gdrive");
  const onedriveInfo = authInfo.oauth_providers.find((p) => p.provider_id === "onedrive");

  const handleEmailChange = (value: string) => {
    setEmail(value);
    const domain = value.trim().toLowerCase().split("@")[1] ?? "";
    if (domain === "gmail.com" || domain === "googlemail.com") {
      setSelectedProvider("gdrive");
    } else if (
      domain.startsWith("outlook.") ||
      domain.startsWith("hotmail.") ||
      domain.startsWith("live.") ||
      domain === "msn.com"
    ) {
      setSelectedProvider("onedrive");
    }
  };

  const handleDirectProviderOAuth = async (providerId: "gdrive" | "onedrive") => {
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      const clean = email.trim();
      const { auth_url } = await apiClient.getCloudAuthUrl(
        providerId,
        clean || undefined,
        clean || "local_user",
      );
      window.location.href = auth_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo iniciar la autorización.");
    } finally {
      setLoading(false);
    }
  };

  const handleEmailSubmit = async (e: FormEvent, preferOtp = false) => {
    e.preventDefault();
    setError(null);
    setInfo(null);
    const clean = email.trim();
    if (!clean || !clean.includes("@") || !clean.includes(".")) {
      setError("Ingresa un correo real válido (ej. tu.nombre@gmail.com o usuario@outlook.com).");
      return;
    }
    setLoading(true);
    try {
      const res = await apiClient.loginWithEmail(
        clean,
        preferOtp ? "email_otp" : selectedProvider,
        preferOtp,
      );
      if (res.mode === "oauth" && res.auth_url) {
        window.location.href = res.auth_url;
        return;
      }
      if (res.mode === "otp_required" && res.challenge) {
        setChallenge(res.challenge);
        setInfo(
          `Código 2FA de 6 dígitos enviado automáticamente a ${res.challenge.masked_email}.`,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo iniciar sesión.");
    } finally {
      setLoading(false);
    }
  };

  const handleVerifyOtp = async (e: FormEvent) => {
    e.preventDefault();
    if (!challenge) return;
    setError(null);
    setLoading(true);
    try {
      const res = await apiClient.verify2FA(challenge.challenge_id, otpCode);
      if (res.authenticated && res.user) {
        onAuthenticated(res.user);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Código 2FA inválido.");
    } finally {
      setLoading(false);
    }
  };

  const handleResendOtp = async () => {
    if (!challenge) return;
    setError(null);
    setResending(true);
    try {
      const res = await apiClient.resend2FA(challenge.challenge_id);
      setChallenge(res.challenge);
      setInfo(`Nuevo código 2FA reenviado a ${res.challenge.masked_email}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo reenviar el código.");
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="login-backdrop">
      <div className="login-shell">
        {/* Columna Izquierda: Identidad Fintech, Seguridad y Valor */}
        <section className="login-brand-panel" aria-label="Información de seguridad">
          <div className="login-brand-badge">
            <span className="login-brand-dot" />
            <span>Compresor Documental Universal Pro</span>
          </div>

          <div style={{ display: "grid", gap: 12 }}>
            <h1 className="login-hero-title">
              Compresión documental <span>verificada</span> con tu propia nube privada.
            </h1>
            <p className="login-hero-sub">
              Optimiza PDFs, Excel, Word, imágenes y archivos técnicos localmente con motores nativos
              Rust/C++, y respalda los resultados aprobados directamente en tu Google Drive o
              OneDrive.
            </p>
          </div>

          <div className="login-pillars">
            <div className="login-pillar">
              <div className="login-pillar-icon">
                <BrandShieldIcon />
              </div>
              <div>
                <strong>Integridad SHA-256 y originales intactos</strong>
                <p>
                  Cada archivo pasa validación binaria y semántica antes de publicarse. Tus
                  originales nunca se modifican ni se eliminan automáticamente.
                </p>
              </div>
            </div>

            <div className="login-pillar">
              <div className="login-pillar-icon">☁️</div>
              <div>
                <strong>Almacenamiento privado aislado por cuenta</strong>
                <p>
                  Cada usuario conecta su propio Google Drive o OneDrive con permiso mínimo (
                  <code>drive.file</code> / <code>AppFolder</code>). Nadie más ve tus documentos.
                </p>
              </div>
            </div>

            <div className="login-pillar">
              <div className="login-pillar-icon">🔐</div>
              <div>
                <strong>Sesión segura de 30 días + Verificación 2FA</strong>
                <p>
                  Sesión protegida con cookie <code>HttpOnly</code> firmada HMAC-SHA256, renovación
                  automática de tokens y código de 6 dígitos por correo SMTP.
                </p>
              </div>
            </div>
          </div>

          <div className="login-tech-strip">
            <span className="login-tech-chip">OAuth 2.0 Oficial</span>
            <span className="login-tech-chip">Sesión 30 días</span>
            <span className="login-tech-chip">2FA SMTP</span>
            <span className="login-tech-chip">Auditoría Inmutable</span>
          </div>
        </section>

        {/* Columna Derecha: Tarjeta de Acceso Clásica */}
        <section className="login-card" aria-label="Inicio de sesión">
          <div style={{ display: "grid", gap: 8 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
              <Badge tone="info">Acceso Seguro</Badge>
              {authInfo.require_2fa && authInfo.smtp_configured && (
                <Badge tone="success">2FA por Correo Activo</Badge>
              )}
              {authInfo.require_2fa && !authInfo.smtp_configured && (
                <Badge tone="warning">2FA SMTP pendiente en .env</Badge>
              )}
            </div>
            <h2 style={{ margin: 0, fontSize: 22, fontWeight: 700, letterSpacing: "-0.02em" }}>
              {challenge ? "Verifica tu código 2FA" : "Iniciar sesión"}
            </h2>
            <p className="panel-subtitle" style={{ margin: 0 }}>
              {challenge
                ? "Ingresa el código de 6 dígitos enviado a tu correo real para abrir tu sesión de 30 días."
                : "Accede con tu cuenta de Google o Microsoft para autorizar tu Drive u OneDrive."}
            </p>
          </div>

          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          {info && (
            <div className="alert alert-info" role="status">
              {info}
            </div>
          )}

          {challenge ? (
            /* Paso 2: Verificación 2FA por código SMTP */
            <form onSubmit={(e) => void handleVerifyOtp(e)} style={{ display: "grid", gap: 14 }}>
              <div>
                <label
                  htmlFor="otp-input"
                  style={{ display: "block", fontSize: 13, fontWeight: 600, marginBottom: 8 }}
                >
                  Código de verificación para {challenge.masked_email}
                </label>
                <input
                  id="otp-input"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  className="login-otp-input"
                  placeholder="000000"
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                  required
                />
              </div>

              <Button
                type="submit"
                variant="primary"
                className="btn-lg"
                disabled={loading || otpCode.length < 6}
              >
                {loading ? "Verificando código..." : "Confirmar e ingresar"}
              </Button>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={resending}
                  onClick={() => void handleResendOtp()}
                >
                  {resending ? "Reenviando..." : "Reenviar código"}
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setChallenge(null);
                    setOtpCode("");
                    setError(null);
                    setInfo(null);
                  }}
                >
                  Cambiar cuenta
                </Button>
              </div>
            </form>
          ) : (
            /* Paso 1: Botones clásicos oficiales Google + Microsoft y correo real */
            <>
              <div style={{ display: "grid", gap: 10 }}>
                <button
                  type="button"
                  className="login-oauth-btn"
                  disabled={loading || !gdriveInfo?.configured}
                  onClick={() => void handleDirectProviderOAuth("gdrive")}
                >
                  <GoogleLogo />
                  <span>
                    {gdriveInfo?.configured
                      ? "Continuar con Google (Google Drive)"
                      : "Google Drive (pendiente configurar en .env)"}
                  </span>
                </button>

                <button
                  type="button"
                  className="login-oauth-btn"
                  disabled={loading || !onedriveInfo?.configured}
                  onClick={() => void handleDirectProviderOAuth("onedrive")}
                >
                  <MicrosoftLogo />
                  <span>
                    {onedriveInfo?.configured
                      ? "Continuar con Microsoft / Outlook (OneDrive)"
                      : "Microsoft OneDrive (pendiente configurar en .env)"}
                  </span>
                </button>
              </div>

              <div className="login-divider">o ingresa con tu correo electrónico</div>

              <form
                onSubmit={(e) => void handleEmailSubmit(e, false)}
                style={{ display: "grid", gap: 12 }}
              >
                <div>
                  <label
                    htmlFor="login-email"
                    style={{ display: "block", fontSize: 13, fontWeight: 600, marginBottom: 6 }}
                  >
                    Correo electrónico real (Gmail, Outlook o corporativo)
                  </label>
                  <div className="login-email-wrap">
                    <span className="login-email-icon" aria-hidden="true">
                      <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
                        <rect
                          x="3"
                          y="5"
                          width="18"
                          height="14"
                          rx="2.5"
                          stroke="currentColor"
                          strokeWidth="1.8"
                        />
                        <path
                          d="M4 7l8 6 8-6"
                          stroke="currentColor"
                          strokeWidth="1.8"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                        />
                      </svg>
                    </span>
                    <input
                      id="login-email"
                      type="email"
                      className="login-email-input"
                      placeholder="tu.nombre@gmail.com o usuario@outlook.com"
                      value={email}
                      onChange={(e) => handleEmailChange(e.target.value)}
                      required
                    />
                  </div>
                </div>

                <div className="cloud-picker-row">
                  <span className="cloud-picker-label">Nube a autorizar</span>
                  <div className="cloud-segmented" role="group" aria-label="Elegir nube">
                    <button
                      type="button"
                      className={`cloud-seg-btn ${selectedProvider === "gdrive" ? "active" : ""}`}
                      onClick={() => setSelectedProvider("gdrive")}
                    >
                      <GoogleLogo />
                      <span>Google Drive</span>
                    </button>
                    <button
                      type="button"
                      className={`cloud-seg-btn ${selectedProvider === "onedrive" ? "active" : ""}`}
                      onClick={() => setSelectedProvider("onedrive")}
                    >
                      <MicrosoftLogo />
                      <span>OneDrive</span>
                    </button>
                  </div>
                </div>

                <Button type="submit" variant="primary" className="btn-lg" disabled={loading}>
                  {loading ? "Abriendo autorización..." : "Continuar y autorizar permisos"}
                </Button>

                {authInfo.smtp_configured && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={loading}
                    onClick={(e) => void handleEmailSubmit(e as unknown as FormEvent, true)}
                  >
                    Ingresar solo con código 2FA por correo (SMTP)
                  </Button>
                )}
              </form>

              <div
                style={{
                  fontSize: 11.5,
                  color: "#64748b",
                  borderTop: "1px solid #e2e8f0",
                  paddingTop: 12,
                  lineHeight: 1.5,
                }}
              >
                <strong>Seguridad garantizada:</strong> Tu sesión permanece activa{" "}
                <strong>30 días</strong> con renovación automática de permisos mínimos. Nunca
                pedimos ni guardamos tu contraseña.
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
