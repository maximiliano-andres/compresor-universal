import type { HostTelemetry } from "../../types/api";
import {
  IconBook,
  IconCloudLock,
  IconCompress,
  IconDashboard,
  IconHashCheck,
  IconHistory,
  IconLockKey,
  IconResults,
  IconSettings,
  IconShieldCheck,
} from "../ui/Icons";

export type NavRoute =
  | "dashboard"
  | "compressor"
  | "cloud"
  | "results"
  | "history"
  | "docs"
  | "settings";
export type UiMode = "simple" | "technical";

interface SidebarProps {
  activeRoute: NavRoute;
  uiMode: UiMode;
  onChangeUiMode: (mode: UiMode) => void;
  onNavigate: (route: NavRoute) => void;
  onOpen2FA?: () => void;
  telemetry: HostTelemetry | null;
  mfaEnabled?: boolean;
  authenticated?: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const SIMPLE_NAV_ITEMS: Array<{ id: NavRoute; label: string; icon: typeof IconDashboard }> = [
  { id: "compressor", label: "Comprimir archivos", icon: IconCompress },
  { id: "cloud", label: "Mi Nube (Drive / OneDrive)", icon: IconDashboard },
  { id: "results", label: "Mis descargas", icon: IconResults },
  { id: "docs", label: "Ayuda y Seguridad", icon: IconBook },
];

const TECHNICAL_NAV_ITEMS: Array<{ id: NavRoute; label: string; icon: typeof IconDashboard }> = [
  { id: "dashboard", label: "Centro de Control", icon: IconDashboard },
  { id: "compressor", label: "Compresor", icon: IconCompress },
  { id: "cloud", label: "Explorador de Nube", icon: IconResults },
  { id: "results", label: "Resultados y ZIP", icon: IconResults },
  { id: "history", label: "Registro de Auditoría", icon: IconHistory },
  { id: "docs", label: "Guía, Seguridad y Logs", icon: IconBook },
  { id: "settings", label: "Configuración y Formatos", icon: IconSettings },
];

export function Sidebar({
  activeRoute,
  uiMode,
  onChangeUiMode,
  onNavigate,
  onOpen2FA,
  telemetry,
  mfaEnabled = false,
  authenticated = false,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const cpu = telemetry ? Math.min(100, Math.round(telemetry.cpu_percent)) : 0;
  const ram = telemetry ? Math.min(100, Math.round(telemetry.ram_percent)) : 0;
  const items = uiMode === "simple" ? SIMPLE_NAV_ITEMS : TECHNICAL_NAV_ITEMS;

  return (
    <>
      <div
        className={`sidebar-overlay ${mobileOpen ? "open" : ""}`}
        onClick={onCloseMobile}
        aria-hidden="true"
      />
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`} aria-label="Navegación principal">
        <div className="sidebar-brand">
          <div className="brand-mark" aria-hidden="true">
            CD
          </div>
          <div>
            <div className="brand-title">Compresor Pro</div>
            <div className="brand-subtitle">
              {uiMode === "simple" ? "Fácil, local y seguro" : "Fintech Document Engine"}
            </div>
          </div>
        </div>

        {/* Selector de modo: Simple (todos los usuarios) vs Técnico (Auditoría/TI) */}
        <div className="mode-switch" role="group" aria-label="Modo de interfaz">
          <button
            type="button"
            className={`mode-switch-btn ${uiMode === "simple" ? "active" : ""}`}
            aria-pressed={uiMode === "simple"}
            onClick={() => onChangeUiMode("simple")}
          >
            Modo Simple
          </button>
          <button
            type="button"
            className={`mode-switch-btn ${uiMode === "technical" ? "active" : ""}`}
            aria-pressed={uiMode === "technical"}
            onClick={() => onChangeUiMode("technical")}
          >
            Modo Técnico
          </button>
        </div>

        <nav className="sidebar-nav">
          {items.map((item) => {
            const Icon = item.icon;
            const isActive = activeRoute === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`nav-item ${isActive ? "active" : ""}`}
                aria-current={isActive ? "page" : undefined}
                onClick={() => {
                  onNavigate(item.id);
                  onCloseMobile();
                }}
              >
                <Icon />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        {uiMode === "technical" ? (
          <>
            <section className="sidebar-security-panel" aria-label="Seguridad verificada activa">
              <div className="sidebar-security-title">Seguridad activa</div>
              <div className="sidebar-security-grid">
                <button
                  type="button"
                  className="security-chip-row clickable"
                  onClick={() => {
                    onNavigate("dashboard");
                    onCloseMobile();
                  }}
                  title={
                    mfaEnabled
                      ? "Doble verificación (2FA) activa en tu cuenta"
                      : "Haz clic para activar la doble verificación en el Centro de Control"
                  }
                >
                  <span className="security-chip-left">
                    <IconShieldCheck style={{ color: mfaEnabled ? "#34d399" : "#fbbf24" }} />
                    <span>Doble verificación</span>
                  </span>
                  <span className={`security-dot ${mfaEnabled ? "ok" : "warn"}`} />
                </button>

                <div
                  className="security-chip-row"
                  title="Tus llaves de nube se guardan cifradas de forma privada en tu equipo"
                >
                  <span className="security-chip-left">
                    <IconLockKey style={{ color: "#60a5fa" }} />
                    <span>Acceso cifrado</span>
                  </span>
                  <span className="security-dot ok" />
                </div>

                <div
                  className="security-chip-row"
                  title="Verificamos cada archivo antes de descargarlo y tus originales quedan intactos"
                >
                  <span className="security-chip-left">
                    <IconHashCheck style={{ color: "#34d399" }} />
                    <span>Originales intactos</span>
                  </span>
                  <span className="security-dot ok" />
                </div>

                <div
                  className="security-chip-row"
                  title={
                    authenticated
                      ? "Tu sesión verificada permanece protegida durante 30 días"
                      : "Tus archivos se procesan directamente en tu equipo"
                  }
                >
                  <span className="security-chip-left">
                    <IconCloudLock style={{ color: "#93c5fd" }} />
                    <span>{authenticated ? "Sesión segura (30d)" : "Todo en tu equipo"}</span>
                  </span>
                  <span className="security-dot ok" />
                </div>
              </div>
            </section>

            <section className="sidebar-telemetry" aria-label="Telemetría del sistema">
              <div className="telemetry-title">Recursos locales</div>

              <div className="telemetry-row">
                <span>CPU</span>
                <strong className="mono">{telemetry ? `${telemetry.cpu_percent}%` : "—"}</strong>
              </div>
              <div className="telemetry-bar" aria-hidden="true">
                <div className="telemetry-bar-fill" style={{ width: `${cpu}%` }} />
              </div>

              <div className="telemetry-row">
                <span>RAM Equipo</span>
                <strong className="mono">{telemetry ? `${telemetry.ram_percent}%` : "—"}</strong>
              </div>
              <div className="telemetry-bar" aria-hidden="true">
                <div className="telemetry-bar-fill" style={{ width: `${ram}%` }} />
              </div>

              <div className="telemetry-row">
                <span>Proceso local</span>
                <strong className="mono">
                  {telemetry ? `${telemetry.process_rss_mb} MB` : "—"}
                </strong>
              </div>
            </section>
          </>
        ) : (
          <section className="sidebar-telemetry" aria-label="Privacidad garantizada">
            <div className="telemetry-title">Privacidad garantizada</div>
            <p style={{ fontSize: 12, color: "#cbd5e1", lineHeight: 1.45, marginBottom: 10 }}>
              Tus archivos se procesan en tu equipo y tus originales siempre quedan intactos.
            </p>
            <div className="sidebar-security-grid">
              <button
                type="button"
                className="security-chip-row clickable"
                onClick={() => {
                  if (onOpen2FA) {
                    onOpen2FA();
                  } else {
                    onChangeUiMode("technical");
                    onNavigate("dashboard");
                  }
                  onCloseMobile();
                }}
                title={
                  mfaEnabled
                    ? "Tu cuenta está protegida con verificación en 2 pasos"
                    : "Haz clic para activar la verificación en 2 pasos"
                }
              >
                <span className="security-chip-left">
                  <IconShieldCheck style={{ color: mfaEnabled ? "#34d399" : "#fbbf24" }} />
                  <span>{mfaEnabled ? "Verificación en 2 pasos" : "Activar 2 pasos"}</span>
                </span>
                <span className={`security-dot ${mfaEnabled ? "ok" : "warn"}`} />
              </button>

              <div
                className="security-chip-row"
                title="Tus permisos de Drive y OneDrive se guardan cifrados de forma privada"
              >
                <span className="security-chip-left">
                  <IconLockKey style={{ color: "#60a5fa" }} />
                  <span>Acceso cifrado y privado</span>
                </span>
                <span className="security-dot ok" />
              </div>

              <div
                className="security-chip-row"
                title="Comprobamos que cada documento abra sin errores y sin borrar el original"
              >
                <span className="security-chip-left">
                  <IconHashCheck style={{ color: "#34d399" }} />
                  <span>Originales protegidos</span>
                </span>
                <span className="security-dot ok" />
              </div>

              <div
                className="security-chip-row"
                title={
                  authenticated
                    ? "Tu sesión permanece protegida durante 30 días"
                    : "Tus documentos se procesan de forma privada en tu equipo"
                }
              >
                <span className="security-chip-left">
                  <IconCloudLock style={{ color: "#93c5fd" }} />
                  <span>{authenticated ? "Sesión segura (30 días)" : "Privado en tu equipo"}</span>
                </span>
                <span className="security-dot ok" />
              </div>
            </div>
          </section>
        )}
      </aside>
    </>
  );
}
