import { useCallback, useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { Sidebar, type NavRoute, type UiMode } from "./components/layout/Sidebar";
import { Topbar } from "./components/layout/Topbar";
import type {
  AuthMeResponse,
  AuthUserSession,
  DashboardSummary,
  ProcessingResultItem,
  RegisteredDocument,
  SessionPreferences,
  TwoFactorChallengeInfo,
} from "./types/api";
import { CompressorView } from "./views/CompressorView";
import { CloudBrowserSection } from "./components/cloud/CloudBrowserSection";
import { DashboardView } from "./views/DashboardView";
import { DocsAndLogsView } from "./views/DocsAndLogsView";
import { HistoryView } from "./views/HistoryView";
import { LoginView } from "./views/LoginView";
import { ResultsView } from "./views/ResultsView";
import { SettingsView } from "./views/SettingsView";

export function App() {
  const [uiMode, setUiMode] = useState<UiMode>(() => {
    try {
      const saved = window.localStorage.getItem("compresor_ui_mode");
      return saved === "technical" ? "technical" : "simple";
    } catch {
      return "simple";
    }
  });
  const [activeRoute, setActiveRoute] = useState<NavRoute>(() =>
    uiMode === "technical" ? "dashboard" : "compressor",
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealthy, setBackendHealthy] = useState(true);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [documents, setDocuments] = useState<RegisteredDocument[]>([]);
  const [results, setResults] = useState<ProcessingResultItem[]>([]);

  const [loadingDashboard, setLoadingDashboard] = useState(false);
  const [loadingResults, setLoadingResults] = useState(false);
  const [preselectedIds, setPreselectedIds] = useState<string[]>([]);

  const [authInfo, setAuthInfo] = useState<AuthMeResponse | null>(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [url2FAChallenge, setUrl2FAChallenge] = useState<TwoFactorChallengeInfo | null>(null);
  const [urlAuthError, setUrlAuthError] = useState<string | null>(null);

  const [preferences, setPreferences] = useState<SessionPreferences>({
    actor: "local_user",
    preserveMetadata: true,
    allowLossy: false,
  });

  const refreshAuth = useCallback(async () => {
    try {
      const me = await apiClient.getAuthMe();
      setAuthInfo(me);
      if (me.authenticated && me.user?.email) {
        setPreferences((prev) => ({ ...prev, actor: me.user!.email }));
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

  const handleAuthenticated = useCallback((user: AuthUserSession) => {
    setUrl2FAChallenge(null);
    setPreferences((prev) => ({ ...prev, actor: user.email }));
    setAuthInfo((prev) =>
      prev ? { ...prev, authenticated: true, user } : prev,
    );
  }, []);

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

    const timer = window.setInterval(() => {
      void refreshDashboard();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [canLoadWorkspaceData, refreshDashboard, refreshDocuments, refreshResults]);

  const handleQuickUploadFromDashboard = useCallback(
    async (fileList: FileList) => {
      const files = Array.from(fileList);
      if (files.length === 0) return;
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
      <Sidebar
        activeRoute={activeRoute}
        uiMode={uiMode}
        onChangeUiMode={handleChangeUiMode}
        onNavigate={handleNavigate}
        telemetry={dashboard?.telemetry ?? null}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="main-wrapper">
        <Topbar
          activeRoute={activeRoute}
          uiMode={uiMode}
          backendHealthy={backendHealthy}
          allowLossy={preferences.allowLossy}
          userEmail={authInfo?.user?.email ?? null}
          onLogout={authInfo?.authenticated ? () => void handleLogout() : undefined}
          onOpenMobileMenu={() => setMobileMenuOpen(true)}
        />

        <main className="main-content">
          {activeRoute === "dashboard" && (
            <DashboardView
              summary={dashboard}
              loading={loadingDashboard}
              onRefresh={() => void refreshDashboard()}
              onQuickUpload={handleQuickUploadFromDashboard}
              onGoToCompressor={() => handleNavigate("compressor")}
              onGoToDocs={() => handleNavigate("docs")}
            />
          )}

          {activeRoute === "compressor" && (
            <CompressorView
              documents={documents}
              preselectedIds={preselectedIds}
              uiMode={uiMode}
              preferences={preferences}
              onUpdatePreferences={setPreferences}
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
              actor={preferences.actor}
              loading={loadingResults}
              onRefresh={() => void refreshResults()}
            />
          )}

          {activeRoute === "history" && <HistoryView />}

          {activeRoute === "docs" && <DocsAndLogsView />}

          {activeRoute === "settings" && (
            <SettingsView
              preferences={preferences}
              authenticatedEmail={authInfo?.user?.email ?? null}
              smtpConfigured={authInfo?.smtp_configured ?? false}
              onUpdatePreferences={setPreferences}
            />
          )}
        </main>
      </div>
    </div>
  );
}
