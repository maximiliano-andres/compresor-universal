import type { HostTelemetry } from "../../types/api";
import {
  IconBook,
  IconCompress,
  IconDashboard,
  IconHistory,
  IconResults,
  IconSettings,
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
  telemetry: HostTelemetry | null;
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
  telemetry,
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
              <strong className="mono">{telemetry ? `${telemetry.process_rss_mb} MB` : "—"}</strong>
            </div>
          </section>
        ) : (
          <section className="sidebar-telemetry" aria-label="Privacidad local">
            <div className="telemetry-title">Privacidad garantizada</div>
            <p style={{ fontSize: 12, color: "#cbd5e1", lineHeight: 1.45 }}>
              Tus archivos nunca se suben a internet y tus originales siempre quedan intactos.
            </p>
          </section>
        )}
      </aside>
    </>
  );
}
