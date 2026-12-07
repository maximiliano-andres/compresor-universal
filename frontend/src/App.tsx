import { useCallback, useEffect, useState } from "react";
import { apiClient } from "./api/client";
import { Sidebar, type NavRoute } from "./components/layout/Sidebar";
import { Topbar } from "./components/layout/Topbar";
import type {
  DashboardSummary,
  ProcessingResultItem,
  RegisteredDocument,
  SessionPreferences,
} from "./types/api";
import { CompressorView } from "./views/CompressorView";
import { DashboardView } from "./views/DashboardView";
import { DocsAndLogsView } from "./views/DocsAndLogsView";
import { HistoryView } from "./views/HistoryView";
import { ResultsView } from "./views/ResultsView";
import { SettingsView } from "./views/SettingsView";

export function App() {
  const [activeRoute, setActiveRoute] = useState<NavRoute>("dashboard");
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const [backendHealthy, setBackendHealthy] = useState(true);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [documents, setDocuments] = useState<RegisteredDocument[]>([]);
  const [results, setResults] = useState<ProcessingResultItem[]>([]);

  const [loadingDashboard, setLoadingDashboard] = useState(false);
  const [loadingResults, setLoadingResults] = useState(false);
  const [preselectedIds, setPreselectedIds] = useState<string[]>([]);

  const [preferences, setPreferences] = useState<SessionPreferences>({
    actor: "local_user",
    preserveMetadata: true,
    allowLossy: false,
  });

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

  useEffect(() => {
    void refreshDashboard();
    void refreshDocuments();
    void refreshResults();

    const timer = window.setInterval(() => {
      void refreshDashboard();
    }, 10_000);
    return () => window.clearInterval(timer);
  }, [refreshDashboard, refreshDocuments, refreshResults]);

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

  const handleNavigate = (route: NavRoute) => {
    setActiveRoute(route);
    if (route === "dashboard") void refreshDashboard();
    if (route === "compressor") void refreshDocuments();
    if (route === "results") void refreshResults();
  };

  return (
    <div className="app-shell">
      <Sidebar
        activeRoute={activeRoute}
        onNavigate={handleNavigate}
        telemetry={dashboard?.telemetry ?? null}
        mobileOpen={mobileMenuOpen}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      <div className="main-wrapper">
        <Topbar
          activeRoute={activeRoute}
          backendHealthy={backendHealthy}
          allowLossy={preferences.allowLossy}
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
              preferences={preferences}
              onUpdatePreferences={setPreferences}
              onDocumentsChanged={async () => {
                await Promise.all([refreshDocuments(), refreshDashboard()]);
              }}
              onBatchCompleted={handleBatchCompleted}
              onGoToResults={() => handleNavigate("results")}
            />
          )}

          {activeRoute === "results" && (
            <ResultsView
              results={results}
              loading={loadingResults}
              onRefresh={() => void refreshResults()}
            />
          )}

          {activeRoute === "history" && <HistoryView />}

          {activeRoute === "docs" && <DocsAndLogsView />}

          {activeRoute === "settings" && (
            <SettingsView preferences={preferences} onUpdatePreferences={setPreferences} />
          )}
        </main>
      </div>
    </div>
  );
}
