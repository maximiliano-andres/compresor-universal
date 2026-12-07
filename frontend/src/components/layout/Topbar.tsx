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
    title: "Centro de Control y Seguridad",
    subtitle: "Balance real de almacenamiento, controles verificados y registro de operaciones",
  },
  compressor: {
    title: "Compresor de Documentos",
    subtitle: "Flujo rápido: arrastra, optimiza con validación SHA-256 y descarga en ZIP",
  },
  results: {
    title: "Resultados Validados y Paquetes ZIP",
    subtitle: "Comparativa Antes vs Después, huellas SHA-256 y descarga individual o masiva",
  },
  history: {
    title: "Registro Inmutable de Auditoría",
    subtitle: "Trazabilidad completa de operaciones, filtros y exportación CSV/JSON",
  },
  docs: {
    title: "Guía, Seguridad y Logs en Vivo",
    subtitle: "Documentación operativa integrada, controles de integridad y diagnóstico en tiempo real",
  },
  settings: {
    title: "Configuración y Matriz de Formatos",
    subtitle: "Políticas de sesión, capacidades reales del motor y seguridad local",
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
