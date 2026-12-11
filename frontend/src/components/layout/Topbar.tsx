import { Badge } from "../ui/Badge";
import { IconMenu, IconShield, IconShieldCheck } from "../ui/Icons";
import type { NavRoute, UiMode } from "./Sidebar";

interface TopbarProps {
  activeRoute: NavRoute;
  uiMode: UiMode;
  backendHealthy: boolean;
  allowLossy: boolean;
  mfaEnabled?: boolean;
  mfaBackupRemaining?: number;
  onGoToSecurity?: () => void;
  onOpenHelp?: () => void;
  userEmail?: string | null;
  onLogout?: () => void;
  onOpenMobileMenu: () => void;
}

const SIMPLE_META: Record<NavRoute, { title: string; subtitle: string }> = {
  dashboard: {
    title: "Resumen general",
    subtitle: "Espacio ahorrado y actividad reciente en tu equipo",
  },
  compressor: {
    title: "Comprimir documentos y fotos",
    subtitle: "Arrastra tus archivos, elige calidad y descarga en 1 clic sin tocar tus originales",
  },
  cloud: {
    title: "Mi Nube (Google Drive y OneDrive)",
    subtitle: "Explora tus carpetas y documentos en la nube o impórtalos para comprimir",
  },
  results: {
    title: "Mis descargas listas",
    subtitle: "Todos los archivos aquí fueron verificados para abrir sin errores",
  },
  history: {
    title: "Historial de operaciones",
    subtitle: "Registro completo de archivos procesados",
  },
  docs: {
    title: "Ayuda, Seguridad y Diagnóstico",
    subtitle: "Guía en 3 pasos, garantías de seguridad y visor técnico de logs",
  },
  settings: {
    title: "Configuración",
    subtitle: "Preferencias de compresión y formatos compatibles",
  },
};

const TECHNICAL_META: Record<NavRoute, { title: string; subtitle: string }> = {
  dashboard: {
    title: "Centro de Control y Seguridad",
    subtitle: "Balance real de almacenamiento, controles verificados y ledger de operaciones",
  },
  compressor: {
    title: "Compresor de Documentos",
    subtitle: "Magic Bytes, simulación Modo 2, cola SSE y validación SHA-256",
  },
  cloud: {
    title: "Explorador de Nube (Drive / OneDrive)",
    subtitle: "Navegación de carpetas remotas, búsqueda e importación segura al compresor local",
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
    subtitle: "Documentación operativa integrada, controles de integridad y diagnóstico",
  },
  settings: {
    title: "Configuración y Matriz de Formatos",
    subtitle: "Políticas de sesión, capacidades reales del motor y seguridad local",
  },
};

export function Topbar({
  activeRoute,
  uiMode,
  backendHealthy,
  allowLossy,
  mfaEnabled = false,
  mfaBackupRemaining = 0,
  onGoToSecurity,
  onOpenHelp,
  userEmail,
  onLogout,
  onOpenMobileMenu,
}: TopbarProps) {
  const meta = (uiMode === "simple" ? SIMPLE_META : TECHNICAL_META)[activeRoute];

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
        <button
          type="button"
          onClick={onGoToSecurity}
          style={{
            border: "none",
            background: "none",
            padding: 0,
            cursor: onGoToSecurity ? "pointer" : "default",
          }}
          title={
            mfaEnabled
              ? `Verificación en 2 pasos activa · ${mfaBackupRemaining} códigos de respaldo disponibles`
              : "Haz clic para activar la verificación en 2 pasos"
          }
        >
          <Badge tone={mfaEnabled ? "success" : "warning"}>
            <IconShieldCheck />
            <span>
              {uiMode === "simple"
                ? mfaEnabled
                  ? "2 pasos activo"
                  : "Activar 2 pasos"
                : mfaEnabled
                  ? "2FA Activo"
                  : "2FA Inactivo"}
            </span>
          </Badge>
        </button>

        {uiMode === "technical" && (
          <>
            <Badge tone={allowLossy ? "warning" : "success"}>
              <IconShield />
              <span>{allowLossy ? "Lossy autorizado" : "Lossless estricto"}</span>
            </Badge>
            <Badge tone={backendHealthy ? "info" : "error"}>
              <span>{backendHealthy ? "Motor local activo" : "Sin conexión"}</span>
            </Badge>
          </>
        )}

        {!backendHealthy && uiMode === "simple" && (
          <Badge tone="error">
            <span>Sin conexión</span>
          </Badge>
        )}

        {onOpenHelp && (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onOpenHelp}
            aria-label="Abrir guía rápida de uso en 3 pasos"
            title="Guía rápida en 3 pasos y atajos de teclado"
          >
            <span>? Ayuda</span>
          </button>
        )}

        {userEmail && (
          <div className="topbar-user-pill">
            <span className="topbar-user-avatar" aria-hidden="true">
              {userEmail.charAt(0).toUpperCase()}
            </span>
            <span className="topbar-user-email" title={userEmail}>
              {userEmail}
            </span>
            {onLogout && (
              <button
                type="button"
                className="topbar-logout-btn"
                onClick={onLogout}
              >
                Salir
              </button>
            )}
          </div>
        )}
      </div>
    </header>
  );
}
