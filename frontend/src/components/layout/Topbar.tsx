import { Badge } from "../ui/Badge";
import { IconMenu, IconShield } from "../ui/Icons";
import type { NavRoute } from "./Sidebar";

interface TopbarProps {
  activeRoute: NavRoute;
  backendHealthy: boolean;
  allowLossy: boolean;
  onOpenMobileMenu: () => void;
}

const ROUTE_META: Record<NavRoute, { title: string; subtitle: string }> = {
  dashboard: {
    title: "Dashboard Ejecutivo",
    subtitle: "Métricas reales de almacenamiento, integridad y actividad reciente",
  },
  compressor: {
    title: "Compresor de Documentos",
    subtitle: "Detección por Magic Bytes, estimación previa y procesamiento validado",
  },
  results: {
    title: "Resultados Validados",
    subtitle: "Comparativa real Antes vs Después, hashes SHA-256 y descarga segura",
  },
  history: {
    title: "Historial y Auditoría",
    subtitle: "Trazabilidad inmutable de operaciones, filtros y exportación",
  },
  settings: {
    title: "Configuración y Capacidades",
    subtitle: "Políticas de sesión, matriz de formatos y seguridad del motor local",
  },
};

export function Topbar({
  activeRoute,
  backendHealthy,
  allowLossy,
  onOpenMobileMenu,
}: TopbarProps) {
  const meta = ROUTE_META[activeRoute];

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          type="button"
          className="mobile-menu-btn"
          onClick={onOpenMobileMenu}
          aria-label="Abrir menú de navegación"
        >
          <IconMenu />
        </button>
        <div>
          <h1 className="topbar-title">{meta.title}</h1>
          <p className="topbar-subtitle">{meta.subtitle}</p>
        </div>
      </div>

      <div className="topbar-right">
        <Badge tone={allowLossy ? "warning" : "success"}>
          <IconShield />
          <span>{allowLossy ? "Lossy autorizado" : "Lossless estricto"}</span>
        </Badge>
        <Badge tone={backendHealthy ? "info" : "error"}>
          <span>{backendHealthy ? "Motor local activo" : "Sin conexión"}</span>
        </Badge>
      </div>
    </header>
  );
}
