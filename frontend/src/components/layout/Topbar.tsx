import type { CloudProviderStatus } from "../../types/api";
import { Badge } from "../ui/Badge";
import { IconMenu, IconShield, IconShieldCheck } from "../ui/Icons";
import type { NavRoute, UiMode } from "./Sidebar";

function GoogleDriveMiniLogo() {
  return (
    <svg width="16" height="16" viewBox="0 0 87.3 78" aria-hidden="true">
      <path d="M6.6 66.85l3.85 6.65c.8 1.4 1.95 2.5 3.3 3.3l13.75-23.8H0c0 1.55.4 3.1 1.2 4.5l5.4 9.35z" fill="#0066da" />
      <path d="M43.65 25L29.9 1.2C28.55 2 27.4 3.1 26.6 4.5L1.2 48.5A9.06 9.06 0 0 0 0 53h27.5l16.15-28z" fill="#00ac47" />
      <path d="M73.55 76.8c1.35-.8 2.5-1.9 3.3-3.3l1.6-2.75 7.65-13.25c.8-1.4 1.2-2.95 1.2-4.5H59.8l5.85 11.4 7.9 12.4z" fill="#ea4335" />
      <path d="M43.65 25L57.4 1.2C56.05.4 54.5 0 52.9 0H34.4c-1.6 0-3.15.45-4.5 1.2L43.65 25z" fill="#00832d" />
      <path d="M59.8 53H27.5L13.75 76.8c1.35.8 2.9 1.2 4.5 1.2h50.8c1.6 0 3.15-.45 4.5-1.2L59.8 53z" fill="#2684fc" />
      <path d="M73.4 26.5l-12.7-22c-.8-1.4-1.95-2.5-3.3-3.3L43.65 25l16.15 28h27.45c0-1.55-.4-3.1-1.2-4.5l-12.65-22z" fill="#ffba00" />
    </svg>
  );
}

function OneDriveMiniLogo() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true">
      <path
        d="M10.4 8.2A5.5 5.5 0 0 1 19.6 11a3.8 3.8 0 0 1-.4 7.5H6.5a4.5 4.5 0 0 1-.8-8.9A5.4 5.4 0 0 1 10.4 8.2z"
        fill="#0078D4"
      />
      <path
        d="M14.8 11.2a3.8 3.8 0 0 1 4.4 7.3H10.5l4.3-7.3z"
        fill="#28A8EA"
        opacity="0.9"
      />
    </svg>
  );
}

function CloudOffMiniLogo() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M22.61 16.95A5 5 0 0 0 18 10h-1.26a8 8 0 0 0-7.05-6M5 5a8 8 0 0 0 4 15h9a5 5 0 0 0 1.7-.3" />
      <line x1="1" y1="1" x2="23" y2="23" />
    </svg>
  );
}

interface TopbarProps {
  activeRoute: NavRoute;
  uiMode: UiMode;
  backendHealthy: boolean;
  allowLossy: boolean;
  mfaEnabled?: boolean;
  mfaBackupRemaining?: number;
  cloudProviders?: CloudProviderStatus[];
  onGoToCloud?: () => void;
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
  cloudProviders = [],
  onGoToCloud,
  onGoToSecurity,
  onOpenHelp,
  userEmail,
  onLogout,
  onOpenMobileMenu,
}: TopbarProps) {
  const meta = (uiMode === "simple" ? SIMPLE_META : TECHNICAL_META)[activeRoute];
  const gdrive = cloudProviders.find((p) => p.provider_id === "gdrive" && p.connected);
  const onedrive = cloudProviders.find((p) => p.provider_id === "onedrive" && p.connected);
  const hasAnyCloud = Boolean(gdrive || onedrive);
  const cloudTooltip = hasAnyCloud
    ? [
        gdrive ? `Google Drive conectado (${gdrive.account_label ?? "activo"})` : null,
        onedrive ? `OneDrive conectado (${onedrive.account_label ?? "activo"})` : null,
      ]
        .filter(Boolean)
        .join(" · ")
    : "Sin nube conectada · Haz clic para conectar Google Drive u OneDrive";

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
        {/* Indicador en tiempo real de conexión a Google Drive / OneDrive */}
        <button
          type="button"
          className={`topbar-cloud-pill ${hasAnyCloud ? "connected" : "disconnected"}`}
          onClick={onGoToCloud}
          title={cloudTooltip}
          aria-label={cloudTooltip}
        >
          {hasAnyCloud ? (
            <>
              <span className="topbar-live-dot" aria-hidden="true" />
              {gdrive && <GoogleDriveMiniLogo />}
              {onedrive && <OneDriveMiniLogo />}
              <span>
                {gdrive && onedrive
                  ? "Drive · OneDrive"
                  : gdrive
                    ? "Drive"
                    : "OneDrive"}
              </span>
            </>
          ) : (
            <>
              <CloudOffMiniLogo />
              <span>Sin nube</span>
            </>
          )}
        </button>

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
