import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { Sidebar, type NavRoute, type UiMode } from "./components/layout/Sidebar";
import { Topbar } from "./components/layout/Topbar";
import { Badge } from "./components/ui/Badge";
import { Button } from "./components/ui/Button";
import { Modal } from "./components/ui/Modal";
import type {
  AuthMeResponse,
  AuthUserSession,
  CloudProviderStatus,
  DashboardSummary,
  ProcessingResultItem,
  RegisteredDocument,
  SessionPreferences,
  TwoFactorChallengeInfo,
  User2FAStatus,
} from "./types/api";
import { CompressorView } from "./views/CompressorView";
import { LoginView } from "./views/LoginView";

const CloudBrowserSection = lazy(() =>
  import("./components/cloud/CloudBrowserSection").then((m) => ({
    default: m.CloudBrowserSection,
  })),
);
const DashboardView = lazy(() =>
  import("./views/DashboardView").then((m) => ({ default: m.DashboardView })),
);
const DocsAndLogsView = lazy(() =>
  import("./views/DocsAndLogsView").then((m) => ({ default: m.DocsAndLogsView })),
);
const HistoryView = lazy(() =>
  import("./views/HistoryView").then((m) => ({ default: m.HistoryView })),
);
const ResultsView = lazy(() =>
  import("./views/ResultsView").then((m) => ({ default: m.ResultsView })),
);
const SettingsView = lazy(() =>
  import("./views/SettingsView").then((m) => ({ default: m.SettingsView })),
);

export function App() {
  const [uiMode, setUiMode] = useState<UiMode>(() => {
    try {
      const qMode = new URLSearchParams(window.location.search).get("mode");
      if (qMode === "technical" || qMode === "simple") return qMode;
      const saved = window.localStorage.getItem("compresor_ui_mode");
      return saved === "technical" ? "technical" : "simple";
    } catch {
      return "simple";
    }
  });
  const [activeRoute, setActiveRoute] = useState<NavRoute>(() => {
    try {
      const qView = new URLSearchParams(window.location.search).get("view");
      const valid: NavRoute[] = [
        "dashboard",
        "compressor",
        "cloud",
        "results",
        "history",
        "docs",
        "settings",
      ];
      if (qView && valid.includes(qView as NavRoute)) return qView as NavRoute;
    } catch {
      // ignore
    }
    return uiMode === "technical" ? "dashboard" : "compressor";
  });
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealthy, setBackendHealthy] = useState(true);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [documents, setDocuments] = useState<RegisteredDocument[]>([]);
  const [results, setResults] = useState<ProcessingResultItem[]>([]);
  const [cloudProviders, setCloudProviders] = useState<CloudProviderStatus[]>([]);

  const [loadingDashboard, setLoadingDashboard] = useState(false);
  const [loadingResults, setLoadingResults] = useState(false);
  const [preselectedIds, setPreselectedIds] = useState<string[]>([]);

  const [authInfo, setAuthInfo] = useState<AuthMeResponse | null>(null);
  const [mfaStatus, setMfaStatus] = useState<User2FAStatus | null>(null);
  const [mfaModalOpen, setMfaModalOpen] = useState(false);
  const [mfaBusy, setMfaBusy] = useState(false);
  const [mfaModalMsg, setMfaModalMsg] = useState<string | null>(null);
  const [mfaModalErr, setMfaModalErr] = useState<string | null>(null);
  const [mfaModalCodes, setMfaModalCodes] = useState<string[] | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [url2FAChallenge, setUrl2FAChallenge] = useState<TwoFactorChallengeInfo | null>(null);
  const [urlAuthError, setUrlAuthError] = useState<string | null>(null);

  const [preferences, setPreferences] = useState<SessionPreferences>(() => {
    let savedPreserveMeta = true;
    try {
      const raw = window.localStorage.getItem("compresor_preserve_metadata_v1");
      if (raw === "false") savedPreserveMeta = false;
    } catch {
      // ignore storage errors
    }
    return {
      actor: "local_user",
      preserveMetadata: savedPreserveMeta,
      allowLossy: false,
    };
  });
  const [helpModalOpen, setHelpModalOpen] = useState(false);
  const [globalAlert, setGlobalAlert] = useState<string | null>(null);

  const handleUpdatePreferences = useCallback((next: SessionPreferences) => {
    setPreferences(next);
    try {
      window.localStorage.setItem(
        "compresor_preserve_metadata_v1",
        String(next.preserveMetadata),
      );
    } catch {
      // ignore storage errors
    }
  }, []);

  const refreshAuth = useCallback(async () => {
    try {
      const me = await apiClient.getAuthMe();
      setAuthInfo(me);
      if (me.authenticated && me.user?.email) {
        setPreferences((prev) => ({ ...prev, actor: me.user!.email }));
      } else {
        setMfaStatus(null);
      }
    } catch {
      setAuthInfo(null);
    } finally {
      setAuthLoading(false);
    }
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const challengeId = params.get("auth_2fa_challenge");
    const maskedEmail = params.get("email");
    const provider = params.get("provider") || "gdrive";
    const ttl = Number(params.get("ttl") || "300");
    const authErr = params.get("auth_error");
    if (authErr) {
      setUrlAuthError(authErr);
      params.delete("auth_error");
      const nextUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ""}`;
      window.history.replaceState({}, "", nextUrl);
    }
    if (challengeId && maskedEmail) {
      setUrl2FAChallenge({
        challenge_id: challengeId,
        masked_email: maskedEmail,
        provider_id: provider,
        expires_in_seconds: Number.isFinite(ttl) ? ttl : 300,
      });
      params.delete("auth_2fa_challenge");
      params.delete("email");
      params.delete("provider");
      params.delete("ttl");
      const nextUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ""}`;
      window.history.replaceState({}, "", nextUrl);
    }
    void refreshAuth();
  }, [refreshAuth]);

  const refresh2FAStatus = useCallback(async (email?: string | null) => {
    if (!email) {
      setMfaStatus(null);
      return;
    }
    try {
      const st = await apiClient.get2FAStatus(email);
      setMfaStatus(st);
    } catch {
      // keep previous status on transient error
    }
  }, []);

  useEffect(() => {
    if (authInfo?.authenticated && authInfo.user?.email) {
      void refresh2FAStatus(authInfo.user.email);
    }
  }, [authInfo?.authenticated, authInfo?.user?.email, refresh2FAStatus]);

  const handleAuthenticated = useCallback(
    (user: AuthUserSession) => {
      setUrl2FAChallenge(null);
      setPreferences((prev) => ({ ...prev, actor: user.email }));
      setAuthInfo((prev) =>
        prev ? { ...prev, authenticated: true, user } : prev,
      );
      if (user.verified_2fa) {
        setMfaStatus((prev) =>
          prev ?? {
            email: user.email,
            enabled: true,
            smtp_configured: true,
            backup_codes_remaining: 0,
            backup_codes_total: 8,
            enabled_at: null,
            updated_at: null,
          },
        );
      }
      void refresh2FAStatus(user.email);
    },
    [refresh2FAStatus],
  );

  const handleOpen2FAModal = useCallback(() => {
    setMfaModalMsg(null);
    setMfaModalErr(null);
    setMfaModalCodes(null);
    setMfaModalOpen(true);
    void refresh2FAStatus(authInfo?.user?.email ?? null);
  }, [authInfo?.user?.email, refresh2FAStatus]);

  const handleToggle2FAFromModal = useCallback(
    async (action: "enable" | "regenerate" | "disable") => {
      const targetEmail = authInfo?.user?.email ?? undefined;
      setMfaBusy(true);
      setMfaModalErr(null);
      setMfaModalMsg(null);
      try {
        if (action === "disable") {
          const res = await apiClient.disable2FA(targetEmail);
          setMfaStatus(res.status);
          setMfaModalCodes(null);
          setMfaModalMsg("Verificación en 2 pasos desactivada.");
        } else {
          const res =
            action === "regenerate"
              ? await apiClient.regenerate2FABackupCodes(targetEmail)
              : await apiClient.enable2FA(targetEmail);
          setMfaStatus(res.status);
          setMfaModalCodes(res.backup_codes);
          setMfaModalMsg(
            `¡Listo! Enviamos un correo a ${res.status.email} con tus ${res.backup_codes.length} códigos de respaldo.`,
          );
        }
      } catch (err) {
        setMfaModalErr(
          err instanceof Error ? err.message : "No se pudo actualizar la verificación en 2 pasos.",
        );
      } finally {
        setMfaBusy(false);
      }
    },
    [authInfo?.user?.email],
  );

  const handleLogout = useCallback(async () => {
    try {
      await apiClient.logout();
    } finally {
      setPreferences((prev) => ({ ...prev, actor: "local_user" }));
      await refreshAuth();
    }
  }, [refreshAuth]);

  const refreshDashboard = useCallback(async () => {
    setLoadingDashboard(true);
    try {
      const data = await apiClient.getDashboard();
      setDashboard(data);
      setBackendHealthy(true);
    } catch {
      setBackendHealthy(false);
    } finally {
      setLoadingDashboard(false);
    }
  }, []);

  const refreshDocuments = useCallback(async () => {
    try {
      const docs = await apiClient.getDocuments();
      setDocuments(docs);
      setBackendHealthy(true);
    } catch {
      setBackendHealthy(false);
    }
  }, []);

  const refreshResults = useCallback(async () => {
    setLoadingResults(true);
    try {
      const rows = await apiClient.getResults();
      setResults(rows);
      setBackendHealthy(true);
    } catch {
      setBackendHealthy(false);
    } finally {
      setLoadingResults(false);
    }
  }, []);

  const effectiveActor = authInfo?.user?.email ?? preferences.actor;

  const refreshCloudProviders = useCallback(async () => {
    try {
      const list = await apiClient.getCloudProviders(effectiveActor);
      setCloudProviders(list);
    } catch {
      // mantener último estado conocido ante fallo transitorio
    }
  }, [effectiveActor]);

  const handleBatchCompleted = useCallback(async () => {
    await Promise.all([refreshDashboard(), refreshDocuments(), refreshResults()]);
  }, [refreshDashboard, refreshDocuments, refreshResults]);

  const canLoadWorkspaceData =
    !authLoading && (!authInfo?.auth_enabled || Boolean(authInfo.authenticated));

  useEffect(() => {
    if (!canLoadWorkspaceData) return;
    void refreshDashboard();
    void refreshDocuments();
    void refreshResults();
    void refreshCloudProviders();
  }, [
    canLoadWorkspaceData,
    refreshDashboard,
    refreshDocuments,
    refreshResults,
    refreshCloudProviders,
  ]);

  // Sincronización en tiempo real del indicador de nube en el Header
  useEffect(() => {
    if (!canLoadWorkspaceData) return;
    const onCloudChanged = () => {
      void refreshCloudProviders();
    };
    const onFocusOrVisible = () => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refreshCloudProviders();
    };
    window.addEventListener("compresor:cloud-changed", onCloudChanged);
    window.addEventListener("focus", onFocusOrVisible);
    document.addEventListener("visibilitychange", onFocusOrVisible);
    const timer = window.setInterval(onFocusOrVisible, 30_000);
    return () => {
      window.removeEventListener("compresor:cloud-changed", onCloudChanged);
      window.removeEventListener("focus", onFocusOrVisible);
      document.removeEventListener("visibilitychange", onFocusOrVisible);
      window.clearInterval(timer);
    };
  }, [canLoadWorkspaceData, refreshCloudProviders]);

  useEffect(() => {
    if (!canLoadWorkspaceData || activeRoute !== "dashboard") return;
    const pollIfVisible = () => {
      if (typeof document !== "undefined" && document.hidden) return;
      void refreshDashboard();
    };
    const timer = window.setInterval(pollIfVisible, 10_000);
    const onVisibilityChange = () => {
      if (!document.hidden) {
        void refreshDashboard();
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [canLoadWorkspaceData, activeRoute, refreshDashboard]);

  const handleQuickUploadFromDashboard = useCallback(
    async (fileList: FileList) => {
      const files = Array.from(fileList);
      if (files.length === 0) return;
      const totalBytes = files.reduce((acc, f) => acc + f.size, 0);
      if (files.length > 100 || totalBytes > 1024 * 1024 * 1024) {
        setGlobalAlert(
          `Límite óptimo superado: seleccionaste ${files.length} archivo(s). ` +
            "El máximo recomendado por lote es de 100 archivos o 1 GB en total para mantener el equipo fluido. " +
            "Divide el envío en lotes más pequeños desde el Compresor.",
        );
        setActiveRoute("compressor");
        return;
      }
      setGlobalAlert(null);
      const res = await apiClient.uploadFiles(files, preferences.actor);
      const selectable = res.registered
        .filter((d) => d.lossless_supported)
        .map((d) => d.document_id);
      await Promise.all([refreshDocuments(), refreshDashboard()]);
      setPreselectedIds(selectable);
      setActiveRoute("compressor");
    },
    [preferences.actor, refreshDocuments, refreshDashboard],
  );

  const handleChangeUiMode = (nextMode: UiMode) => {
    setUiMode(nextMode);
    try {
      window.localStorage.setItem("compresor_ui_mode", nextMode);
    } catch {
      // ignore storage errors
    }
    if (nextMode === "simple" && !["compressor", "cloud", "results", "docs"].includes(activeRoute)) {
      setActiveRoute("compressor");
    }
  };

  const handleNavigate = (route: NavRoute) => {
    setActiveRoute(route);
    if (route === "dashboard") void refreshDashboard();
    if (route === "compressor") void refreshDocuments();
    if (route === "results") void refreshResults();
  };

  if (authLoading) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "var(--color-text-muted)",
        }}
      >
        Verificando sesión...
      </div>
    );
  }

  if (authInfo?.auth_enabled && !authInfo.authenticated) {
    return (
      <LoginView
        authInfo={authInfo}
        initialChallenge={url2FAChallenge}
        initialError={urlAuthError}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Saltar al contenido principal
      </a>
      <Sidebar
        activeRoute={activeRoute}
        uiMode={uiMode}
        onChangeUiMode={handleChangeUiMode}
        onNavigate={handleNavigate}
        onOpen2FA={handleOpen2FAModal}
        telemetry={dashboard?.telemetry ?? null}
        mfaEnabled={Boolean(mfaStatus?.enabled)}
        authenticated={Boolean(authInfo?.authenticated)}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="main-wrapper">
        <Topbar
          activeRoute={activeRoute}
          uiMode={uiMode}
          backendHealthy={backendHealthy}
          allowLossy={preferences.allowLossy}
          mfaEnabled={Boolean(mfaStatus?.enabled)}
          mfaBackupRemaining={mfaStatus?.backup_codes_remaining ?? 0}
          cloudProviders={cloudProviders}
          onGoToCloud={() => handleNavigate("cloud")}
          onGoToSecurity={handleOpen2FAModal}
          onOpenHelp={() => setHelpModalOpen(true)}
          userEmail={authInfo?.user?.email ?? null}
          onLogout={authInfo?.authenticated ? () => void handleLogout() : undefined}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main id="main-content" tabIndex={-1} className="main-content">
          {globalAlert && (
            <div
              className="alert alert-warning"
              role="alert"
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 12,
                marginBottom: 14,
              }}
            >
              <span>{globalAlert}</span>
              <Button variant="ghost" size="sm" onClick={() => setGlobalAlert(null)}>
                Entendido
              </Button>
            </div>
          )}
          <Suspense
            fallback={
              <div className="surface-card" style={{ padding: 24, textAlign: "center" }}>
                <span className="muted">Cargando sección...</span>
              </div>
            }
          >
            {activeRoute === "dashboard" && (
              <DashboardView
                summary={dashboard}
                userEmail={authInfo?.user?.email ?? null}
                loading={loadingDashboard}
                onRefresh={() => void refreshDashboard()}
                onQuickUpload={handleQuickUploadFromDashboard}
                onGoToCompressor={() => handleNavigate("compressor")}
                onGoToDocs={() => handleNavigate("docs")}
                on2FAStatusChanged={setMfaStatus}
              />
            )}

            {activeRoute === "compressor" && (
              <CompressorView
                documents={documents}
                preselectedIds={preselectedIds}
                uiMode={uiMode}
                preferences={preferences}
                onUpdatePreferences={handleUpdatePreferences}
                onDocumentsChanged={async () => {
                  await Promise.all([refreshDocuments(), refreshDashboard()]);
                }}
                onBatchCompleted={handleBatchCompleted}
                onGoToResults={() => handleNavigate("results")}
              />
            )}

            {activeRoute === "cloud" && (
              <CloudBrowserSection
                actor={authInfo?.user?.email ?? preferences.actor}
                uiMode={uiMode}
                onDocumentImported={(doc) => {
                  void Promise.all([refreshDocuments(), refreshDashboard()]);
                  setPreselectedIds([doc.document_id]);
                  setActiveRoute("compressor");
                }}
              />
            )}

            {activeRoute === "results" && (
              <ResultsView
                results={results}
                uiMode={uiMode}
                actor={authInfo?.user?.email ?? preferences.actor}
                loading={loadingResults}
                onRefresh={() => void refreshResults()}
              />
            )}

            {activeRoute === "history" && (
              <HistoryView
                documents={documents}
                actor={authInfo?.user?.email ?? preferences.actor}
                onDocumentsChanged={async () => {
                  await Promise.all([refreshDocuments(), refreshDashboard(), refreshResults()]);
                }}
              />
            )}

            {activeRoute === "docs" && <DocsAndLogsView />}

            {activeRoute === "settings" && (
              <SettingsView
                preferences={preferences}
                authenticatedEmail={authInfo?.user?.email ?? null}
                smtpConfigured={authInfo?.smtp_configured ?? false}
                onUpdatePreferences={handleUpdatePreferences}
              />
            )}
          </Suspense>
        </main>
      </div>

      {/* Modal de Ayuda rápida en 3 pasos (ISO 9241-110 Idoneidad para el aprendizaje) */}
      <Modal
        open={helpModalOpen}
        title="Guía rápida de uso (3 pasos)"
        onClose={() => setHelpModalOpen(false)}
        footer={
          <div className="toolbar" style={{ justifyContent: "space-between", width: "100%" }}>
            <Button
              variant="secondary"
              onClick={() => {
                setHelpModalOpen(false);
                handleNavigate("docs");
              }}
            >
              Ver documentación y logs
            </Button>
            <Button variant="primary" onClick={() => setHelpModalOpen(false)}>
              Entendido
            </Button>
          </div>
        }
      >
        <div style={{ display: "grid", gap: 12, fontSize: 13.5, color: "#334155" }}>
          <div className="surface-card" style={{ padding: 12 }}>
            <strong>1. Carga tus documentos (hasta 100 archivos o 1 GB por lote)</strong>
            <p style={{ margin: "4px 0 0", color: "#475569" }}>
              Arrastra archivos o carpetas al Compresor, o impórtalos desde <strong>Mi Nube</strong>.
              Tus originales nunca se modifican ni se borran.
            </p>
          </div>
          <div className="surface-card" style={{ padding: 12 }}>
            <strong>2. Elige perfil y comprime en 1 clic</strong>
            <p style={{ margin: "4px 0 0", color: "#475569" }}>
              Usa <strong>Calidad 100% original</strong> (recomendado) para PDFs, Word, Excel y planos,
              o <strong>Máximo ahorro</strong> para fotos pesadas.
            </p>
          </div>
          <div className="surface-card" style={{ padding: 12 }}>
            <strong>3. Descarga, respalda en tu nube y limpia el registro</strong>
            <p style={{ margin: "4px 0 0", color: "#475569" }}>
              Al terminar se abrirá la ventana de acciones directas (descarga individual, ZIP o Drive/OneDrive).
              El botón <strong>Limpiar registro</strong> solo aparece tras entregar tus archivos y nunca borra la auditoría.
            </p>
          </div>
          <p style={{ margin: 0, fontSize: 12, color: "#64748b" }}>
            Atajos: presiona <code>Esc</code> para cerrar ventanas emergentes y usa <strong>Modo Simple / Técnico</strong> en el menú lateral según tu nivel de detalle preferido.
          </p>
        </div>
      </Modal>

      {/* Modal limpio de Verificación en 2 pasos (sin sacar al usuario del Modo Simple) */}
      <Modal
        open={mfaModalOpen}
        title="Verificación en 2 pasos"
        onClose={() => setMfaModalOpen(false)}
        footer={
          <div className="toolbar" style={{ justifyContent: "flex-end", width: "100%" }}>
            {mfaStatus?.enabled ? (
              <>
                <Button
                  variant="secondary"
                  disabled={mfaBusy || !mfaStatus.smtp_configured}
                  onClick={() => void handleToggle2FAFromModal("regenerate")}
                >
                  {mfaBusy ? "Generando..." : "Nuevos códigos de respaldo"}
                </Button>
                <Button
                  variant="ghost"
                  disabled={mfaBusy}
                  onClick={() => void handleToggle2FAFromModal("disable")}
                >
                  Desactivar
                </Button>
              </>
            ) : (
              <Button
                variant="primary"
                disabled={mfaBusy || !mfaStatus?.smtp_configured}
                onClick={() => void handleToggle2FAFromModal("enable")}
              >
                {mfaBusy ? "Activando..." : "Activar y enviar códigos a mi correo"}
              </Button>
            )}
            <Button variant="secondary" onClick={() => setMfaModalOpen(false)}>
              Cerrar
            </Button>
          </div>
        }
      >
        <div style={{ display: "grid", gap: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Badge tone={mfaStatus?.enabled ? "success" : "warning"}>
              {mfaStatus?.enabled ? "Activa y protegida" : "Desactivada"}
            </Badge>
            {mfaStatus?.enabled && (
              <span style={{ fontSize: 12.5, color: "var(--color-text-muted)" }}>
                {mfaStatus.backup_codes_remaining} de {mfaStatus.backup_codes_total} códigos de
                respaldo disponibles
              </span>
            )}
          </div>
          <p className="panel-subtitle" style={{ margin: 0 }}>
            {mfaStatus?.enabled
              ? "Cada vez que inicies sesión te pediremos un código enviado a tu correo, y siempre tendrás códigos de respaldo por si los necesitas."
              : mfaStatus?.smtp_configured
                ? "Al activarla, te enviaremos automáticamente un correo con 8 códigos de respaldo de un solo uso para proteger tu cuenta."
                : "El envío automático de correos aún no ha sido activado por el administrador de este equipo."}
          </p>
          {mfaModalErr && <div className="alert alert-error">{mfaModalErr}</div>}
          {mfaModalMsg && <div className="alert alert-info">{mfaModalMsg}</div>}
          {mfaModalCodes && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
              {mfaModalCodes.map((code) => (
                <div
                  key={code}
                  className="mono"
                  style={{
                    padding: "8px 10px",
                    textAlign: "center",
                    borderRadius: 8,
                    border: "1px solid var(--color-border)",
                    background: "var(--color-surface-subtle)",
                    fontWeight: 700,
                    fontSize: 14,
                  }}
                >
                  {code}
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
