import type { HostTelemetry } from "../../types/api";
import {
  IconBook,
  IconCompress,
  IconDashboard,
  IconHistory,
  IconResults,
  IconSettings,
} from "../ui/Icons";

export type NavRoute = "dashboard" | "compressor" | "results" | "history" | "docs" | "settings";

interface SidebarProps {
  activeRoute: NavRoute;
  onNavigate: (route: NavRoute) => void;
  telemetry: HostTelemetry | null;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

const NAV_ITEMS: Array<{ id: NavRoute; label: string; icon: typeof IconDashboard }> = [
  { id: "dashboard", label: "Centro de Control", icon: IconDashboard },
  { id: "compressor", label: "Compresor", icon: IconCompress },
  { id: "results", label: "Resultados y ZIP", icon: IconResults },
  { id: "history", label: "Registro de Auditoría", icon: IconHistory },
  { id: "docs", label: "Guía, Seguridad y Logs", icon: IconBook },
  { id: "settings", label: "Configuración", icon: IconSettings },
];

export function Sidebar({
  activeRoute,
  onNavigate,
  telemetry,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const cpu = telemetry ? Math.min(100, Math.round(telemetry.cpu_percent)) : 0;
  const ram = telemetry ? Math.min(100, Math.round(telemetry.ram_percent)) : 0;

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
            <div className="brand-subtitle">Optimización Documental</div>
          </div>
        </div>

        <nav className="sidebar-nav">
          {NAV_ITEMS.map((item) => {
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
      </aside>
    </>
  );
}
