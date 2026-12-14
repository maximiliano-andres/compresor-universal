import { useCallback, useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type {
  CloudProviderStatus,
  CloudUploadHistoryEntry,
  ProcessingResultItem,
} from "../types/api";
import {
  formatBytes,
  formatDateTime,
  friendlyWarningMessage,
  shortHash,
  statusLabel,
} from "../utils/format";
import type { UiMode } from "../components/layout/Sidebar";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ComparisonBar } from "../components/ui/ComparisonBar";
import { IconDownload, IconRefresh } from "../components/ui/Icons";
import { ImageCompareSlider } from "../components/ui/ImageCompareSlider";
import { Modal } from "../components/ui/Modal";
import {
  CloudUploadResultModal,
  type CloudUploadOutcome,
} from "../components/cloud/CloudUploadResultModal";

interface ResultsViewProps {
  results: ProcessingResultItem[];
  uiMode: UiMode;
  actor: string;
  loading: boolean;
  onRefresh: () => void;
}

const DOWNLOADED_STORAGE_KEY = "compresor_downloaded_jobs_v1";
const CLOUD_SAVED_STORAGE_KEY = "compresor_cloud_saved_jobs_v1";

function loadStoredJobIds(storageKey: string): Set<string> {
  try {
    const raw = window.localStorage.getItem(storageKey);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((v): v is string => typeof v === "string"));
    }
  } catch {
    // ignore storage errors
  }
  return new Set();
}

function saveStoredJobIds(storageKey: string, ids: Set<string>): void {
  try {
    window.localStorage.setItem(storageKey, JSON.stringify(Array.from(ids).slice(-500)));
  } catch {
    // ignore storage errors
  }
}

interface CloudUploadProgressState {
  providerLabel: string;
  asZip: boolean;
  files: { filename: string; size: number }[];
  totalBytes: number;
}

function CloudUploadIcon() {
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M16 16l-4-4-4 4" />
      <path d="M12 12v9" />
      <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3" />
    </svg>
  );
}

function formatToneClass(fmt: string): string {
  const lower = fmt.toLowerCase();
  if (lower === "pdf") return "fmt-pdf";
  if (["png", "jpeg", "jpg", "webp", "tiff", "gif", "svg"].includes(lower)) return "fmt-img";
  if (["docx", "doc", "pptx", "odt", "odp"].includes(lower)) return "fmt-office";
  if (["xlsx", "xlsm", "xls", "ods", "csv"].includes(lower)) return "fmt-sheet";
  if (["zip", "gz", "bz2", "xz", "zst"].includes(lower)) return "fmt-archive";
  return "fmt-default";
}

function splitCreationDate(iso: string): { day: string; time: string } {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    return { day: formatDateTime(iso), time: "" };
  }
  return {
    day: d.toLocaleDateString("es-CL", { day: "2-digit", month: "short", year: "numeric" }),
    time: d.toLocaleTimeString("es-CL", { hour: "2-digit", minute: "2-digit" }),
  };
}

function TrashIcon() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <polyline points="3 6 5 6 21 6" />
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
      <path d="M9 6V4a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2" />
    </svg>
  );
}

export function ResultsView({ results, uiMode, actor, loading, onRefresh }: ResultsViewProps) {
  const [selectedDetail, setSelectedDetail] = useState<ProcessingResultItem | null>(null);
  const [selectedJobIds, setSelectedJobIds] = useState<Set<string>>(new Set());
  const [downloadedJobIds, setDownloadedJobIds] = useState<Set<string>>(() =>
    loadStoredJobIds(DOWNLOADED_STORAGE_KEY),
  );
  const [cloudSavedJobIds, setCloudSavedJobIds] = useState<Set<string>>(() =>
    loadStoredJobIds(CLOUD_SAVED_STORAGE_KEY),
  );
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [clearingIds, setClearingIds] = useState<Set<string>>(new Set());
  const [confirmClearTarget, setConfirmClearTarget] = useState<string[] | null>(null);
  const [zipError, setZipError] = useState<string | null>(null);
  const [cleanupNotice, setCleanupNotice] = useState<string | null>(null);
  const [connectedClouds, setConnectedClouds] = useState<CloudProviderStatus[]>([]);
  const [cloudUploadsByJob, setCloudUploadsByJob] = useState<
    Record<string, CloudUploadHistoryEntry[]>
  >({});
  const [cloudUploadStatus, setCloudUploadStatus] = useState<string | null>(null);
  const [cloudUploadLink, setCloudUploadLink] = useState<string | null>(null);
  const [bulkCloudUploading, setBulkCloudUploading] = useState(false);
  const [cloudUploadModal, setCloudUploadModal] = useState<CloudUploadProgressState | null>(null);
  const [cloudOutcome, setCloudOutcome] = useState<CloudUploadOutcome | null>(null);
  const [listSearch, setListSearch] = useState("");
  const [listFilter, setListFilter] = useState<"all" | "ready" | "delivered">("all");
  const [filenamePrefix, setFilenamePrefix] = useState("");
  const [showPdfPreview, setShowPdfPreview] = useState(false);

  const monthPrefix = useMemo(() => {
    const now = new Date();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    return `${now.getFullYear()}-${m}_`;
  }, []);

  const markAsDownloaded = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    setDownloadedJobIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      saveStoredJobIds(DOWNLOADED_STORAGE_KEY, next);
      return next;
    });
  }, []);

  const markAsCloudSaved = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    setCloudSavedJobIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      saveStoredJobIds(CLOUD_SAVED_STORAGE_KEY, next);
      return next;
    });
  }, []);

  const providerDisplayName = useCallback(
    (providerId: string) => {
      const found = connectedClouds.find((c) => c.provider_id === providerId);
      if (found) return found.display_name;
      if (providerId === "gdrive") return "Google Drive";
      if (providerId === "onedrive") return "Microsoft OneDrive";
      return providerId.toUpperCase();
    },
    [connectedClouds],
  );

  const loadCloudState = useCallback(async () => {
    try {
      const [list, uploads] = await Promise.all([
        apiClient.getCloudProviders(actor),
        apiClient.getCloudUploads(actor).catch(() => ({})),
      ]);
      setConnectedClouds(list.filter((p) => p.connected));
      setCloudUploadsByJob(uploads);
    } catch {
      setConnectedClouds([]);
    }
  }, [actor]);

  useEffect(() => {
    void loadCloudState();
  }, [loadCloudState]);

  const handleUploadToCloud = async (providerId: string, jobId: string) => {
    const label = providerDisplayName(providerId);
    const targetItem = results.find((r) => r.job_id === jobId);
    setCloudUploadStatus(`Subiendo a ${label}...`);
    setCloudUploadLink(null);
    setCleanupNotice(null);
    setCloudUploadModal({
      providerLabel: label,
      asZip: false,
      files: targetItem
        ? [{ filename: targetItem.filename, size: targetItem.final_size }]
        : [{ filename: "Documento optimizado", size: 0 }],
      totalBytes: targetItem?.final_size ?? 0,
    });
    try {
      const res = await apiClient.uploadResultToCloud(providerId, jobId, actor);
      markAsCloudSaved([jobId]);
      setCloudUploadStatus(
        res.deduplicated
          ? `Ya existía en la nube (sin duplicar): ${res.remote_path}`
          : `Guardado en ${res.remote_path}`,
      );
      setCloudUploadLink(res.web_url ?? null);
      setCloudOutcome({
        providerLabel: label,
        mode: "single",
        uploaded: [res],
        errors: [],
      });
      await loadCloudState();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Error subiendo a la nube.";
      setCloudUploadStatus(msg);
      setCloudOutcome({
        providerLabel: label,
        mode: "single",
        uploaded: [],
        errors: [{ label: targetItem?.filename ?? "Documento", error: msg }],
      });
    } finally {
      setCloudUploadModal(null);
    }
  };

  const handleBulkCloudUpload = async (providerId: string, asZip: boolean) => {
    const ids =
      selectedJobIds.size > 0
        ? Array.from(selectedJobIds)
        : downloadableResults.map((r) => r.job_id);
    if (ids.length === 0) return;
    const label = providerDisplayName(providerId);
    const selectedItems = results.filter((r) => ids.includes(r.job_id));
    setBulkCloudUploading(true);
    setZipError(null);
    setCleanupNotice(null);
    setCloudUploadStatus(
      asZip
        ? `Empaquetando y subiendo ZIP a ${label}...`
        : `Subiendo ${ids.length} archivo(s) a ${label}...`,
    );
    setCloudUploadLink(null);
    setCloudUploadModal({
      providerLabel: label,
      asZip,
      files: selectedItems.map((r) => ({ filename: r.filename, size: r.final_size })),
      totalBytes: selectedItems.reduce((acc, r) => acc + r.final_size, 0),
    });
    try {
      const res = await apiClient.uploadBatchToCloud(
        providerId,
        ids,
        asZip,
        actor,
        filenamePrefix,
      );
      const okCount = res.uploaded.length;
      if (okCount > 0) {
        const failedIds = new Set(res.errors.map((e) => e.job_id));
        const succeededIds = ids.filter((id) => !failedIds.has(id));
        markAsCloudSaved(succeededIds);
      }
      const dedupCount = res.uploaded.filter((u) => u.deduplicated).length;
      const errCount = res.errors.length;
      const firstLink = res.uploaded.find((u) => u.web_url)?.web_url ?? null;
      setCloudUploadLink(firstLink);
      setCloudUploadStatus(
        `${label}: ${okCount} guardado(s)` +
          (dedupCount > 0 ? ` (${dedupCount} ya existentes)` : "") +
          (errCount > 0 ? ` · ${errCount} error(es)` : ""),
      );
      setCloudOutcome({
        providerLabel: label,
        mode: asZip ? "zip" : "files",
        uploaded: res.uploaded,
        errors: res.errors.map((e) => ({
          label: results.find((r) => r.job_id === e.job_id)?.filename ?? e.job_id,
          error: e.error,
        })),
      });
      await loadCloudState();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Error subiendo lote a la nube.";
      setZipError(msg);
      setCloudUploadStatus(null);
      setCloudOutcome({
        providerLabel: label,
        mode: asZip ? "zip" : "files",
        uploaded: [],
        errors: [
          {
            label: asZip
              ? `Paquete ZIP (${ids.length} archivo${ids.length === 1 ? "" : "s"})`
              : `${ids.length} documento(s) seleccionado(s)`,
            error: msg,
          },
        ],
      });
    } finally {
      setBulkCloudUploading(false);
      setCloudUploadModal(null);
    }
  };

  const downloadableResults = useMemo(
    () => results.filter((r) => r.downloadable),
    [results],
  );

  // Solo elegibles para limpieza si ya fueron descargados localmente O guardados en la nube
  const isEligibleForCleanup = useCallback(
    (jobId: string) =>
      downloadedJobIds.has(jobId) ||
      cloudSavedJobIds.has(jobId) ||
      (cloudUploadsByJob[jobId]?.length ?? 0) > 0,
    [downloadedJobIds, cloudSavedJobIds, cloudUploadsByJob],
  );

  const cleanableJobIds = useMemo(
    () => results.filter((r) => isEligibleForCleanup(r.job_id)).map((r) => r.job_id),
    [results, isEligibleForCleanup],
  );

  const filteredResults = useMemo(() => {
    const q = listSearch.trim().toLowerCase();
    return results.filter((r) => {
      if (listFilter === "ready" && !r.downloadable) return false;
      if (listFilter === "delivered" && !isEligibleForCleanup(r.job_id)) return false;
      if (!q) return true;
      return (
        r.filename.toLowerCase().includes(q) ||
        r.detected_format.toLowerCase().includes(q) ||
        r.technique.toLowerCase().includes(q)
      );
    });
  }, [results, listSearch, listFilter, isEligibleForCleanup]);

  const totalSummary = useMemo(() => {
    const orig = downloadableResults.reduce((acc, r) => acc + r.original_size, 0);
    const fin = downloadableResults.reduce((acc, r) => acc + r.final_size, 0);
    const saved = Math.max(0, orig - fin);
    const pct = orig > 0 ? Math.round((saved / orig) * 1000) / 10 : 0;
    return { count: downloadableResults.length, orig, fin, saved, pct };
  }, [downloadableResults]);

  const toggleAll = () => {
    if (selectedJobIds.size === downloadableResults.length && downloadableResults.length > 0) {
      setSelectedJobIds(new Set());
    } else {
      setSelectedJobIds(new Set(downloadableResults.map((r) => r.job_id)));
    }
  };

  const toggleOne = (jobId: string) => {
    setSelectedJobIds((prev) => {
      const next = new Set(prev);
      if (next.has(jobId)) next.delete(jobId);
      else next.add(jobId);
      return next;
    });
  };

  const handleBulkZipDownload = async (explicitIds?: string[]) => {
    const ids = explicitIds ?? Array.from(selectedJobIds);
    if (ids.length === 0) return;
    setDownloadingZip(true);
    setZipError(null);
    try {
      const blob = await apiClient.downloadResultsZip(ids, filenamePrefix);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `resultados_optimizados_${ids.length}_archivos.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      markAsDownloaded(ids);
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "Error generando el archivo ZIP.");
    } finally {
      setDownloadingZip(false);
    }
  };

  const handleClearResults = async (jobIds: string[]) => {
    const eligible = jobIds.filter((id) => isEligibleForCleanup(id));
    if (eligible.length === 0) return;

    setConfirmClearTarget(null);
    setZipError(null);
    setCleanupNotice(null);
    setClearingIds((prev) => {
      const next = new Set(prev);
      for (const id of eligible) next.add(id);
      return next;
    });
    try {
      const res = await apiClient.clearResults(eligible, actor);
      setSelectedJobIds((prev) => {
        const next = new Set(prev);
        for (const id of res.cleared_job_ids) next.delete(id);
        return next;
      });
      setDownloadedJobIds((prev) => {
        const next = new Set(prev);
        for (const id of res.cleared_job_ids) next.delete(id);
        saveStoredJobIds(DOWNLOADED_STORAGE_KEY, next);
        return next;
      });
      setCloudSavedJobIds((prev) => {
        const next = new Set(prev);
        for (const id of res.cleared_job_ids) next.delete(id);
        saveStoredJobIds(CLOUD_SAVED_STORAGE_KEY, next);
        return next;
      });
      if (selectedDetail && res.cleared_job_ids.includes(selectedDetail.job_id)) {
        setSelectedDetail(null);
      }
      setCleanupNotice(
        `Se limpiaron ${res.cleared_count} registro(s) ya entregados` +
          (res.freed_bytes > 0 ? ` (${formatBytes(res.freed_bytes)} liberados en disco).` : "."),
      );
      onRefresh();
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "No se pudo limpiar el registro.");
    } finally {
      setClearingIds((prev) => {
        const next = new Set(prev);
        for (const id of eligible) next.delete(id);
        return next;
      });
    }
  };

  return (
    <>
      {totalSummary.count > 0 && (
        <section className="celebration-banner" aria-label="Resumen de ahorro real">
          <div>
            <div className="celebration-title">
              ¡Listo! {totalSummary.count} archivo{totalSummary.count === 1 ? "" : "s"} optimizado
              {totalSummary.count === 1 ? "" : "s"} y verificado
              {totalSummary.count === 1 ? "" : "s"}
            </div>
            <div className="celebration-sub">
              Pasaron de <strong className="mono">{formatBytes(totalSummary.orig)}</strong> a{" "}
              <strong className="mono">{formatBytes(totalSummary.fin)}</strong> — ahorraste{" "}
              <strong className="mono">
                {formatBytes(totalSummary.saved)} ({totalSummary.pct}%)
              </strong>
            </div>
          </div>
          <Button
            variant="primary"
            className="btn-lg"
            disabled={downloadingZip}
            onClick={() =>
              void handleBulkZipDownload(downloadableResults.map((r) => r.job_id))
            }
          >
            <IconDownload />
            <span>
              {downloadingZip
                ? "Empaquetando ZIP..."
                : `Descargar todo (${totalSummary.count}) en ZIP`}
            </span>
          </Button>
        </section>
      )}

      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              {uiMode === "simple"
                ? `Archivos listos para descargar (${results.length})`
                : `Resultados Procesados (${results.length})`}
            </h2>
            <p className="panel-subtitle">
              {uiMode === "simple"
                ? "Descarga tus archivos o guárdalos en tu nube. Una vez entregados, aparecerá la opción para limpiar el registro."
                : "Resultados validados listos para descarga o sincronización cloud. El botón Limpiar registro se habilita únicamente tras descarga local o respaldo en nube."}
            </p>
          </div>
          <div className="toolbar">
            <Button
              variant="primary"
              disabled={selectedJobIds.size === 0 || downloadingZip}
              onClick={() => void handleBulkZipDownload()}
            >
              <IconDownload />
              <span>
                {downloadingZip
                  ? "Empaquetando ZIP..."
                  : `Descargar seleccionados (${selectedJobIds.size}) .zip`}
              </span>
            </Button>
            {connectedClouds.map((cloud) => (
              <Button
                key={cloud.provider_id}
                variant="secondary"
                disabled={downloadableResults.length === 0 || bulkCloudUploading}
                onClick={() => void handleBulkCloudUpload(cloud.provider_id, false)}
                title={`Sube ${selectedJobIds.size > 0 ? selectedJobIds.size : downloadableResults.length} archivo(s) a ${cloud.display_name}`}
              >
                <span>
                  {bulkCloudUploading
                    ? "Subiendo..."
                    : `Subir a ${cloud.display_name}`}
                </span>
              </Button>
            ))}
            {connectedClouds.length > 0 && (
              <Button
                variant="ghost"
                disabled={downloadableResults.length === 0 || bulkCloudUploading}
                onClick={() =>
                  void handleBulkCloudUpload(connectedClouds[0].provider_id, true)
                }
              >
                <span>Subir ZIP a nube</span>
              </Button>
            )}
            {cleanableJobIds.length > 0 && (
              <button
                type="button"
                className="btn-clean-record"
                disabled={clearingIds.size > 0}
                onClick={() => setConfirmClearTarget(cleanableJobIds)}
                title="Elimina del listado los archivos que ya fueron descargados o guardados en la nube"
              >
                <TrashIcon />
                <span>
                  {clearingIds.size > 0
                    ? "Limpiando..."
                    : `Limpiar entregados (${cleanableJobIds.length})`}
                </span>
              </button>
            )}
            <Button variant="secondary" onClick={onRefresh} disabled={loading}>
              <IconRefresh />
              <span>{loading ? "Actualizando..." : "Actualizar"}</span>
            </Button>
          </div>
        </div>

        {cleanableJobIds.length > 0 && (
          <div className="cleanup-ready-banner" role="region" aria-label="Limpieza de registros entregados">
            <div className="cleanup-ready-text">
              <span className="cleanup-ready-dot" aria-hidden="true" />
              <span>
                Tienes <strong>{cleanableJobIds.length}</strong> documento
                {cleanableJobIds.length === 1 ? "" : "s"} ya descargado
                {cleanableJobIds.length === 1 ? "" : "s"} o guardado
                {cleanableJobIds.length === 1 ? "" : "s"} en la nube. Puedes limpiar el registro sin
                afectar tu historial de auditoría.
              </span>
            </div>
            <button
              type="button"
              className="btn-clean-record"
              disabled={clearingIds.size > 0}
              onClick={() => setConfirmClearTarget(cleanableJobIds)}
            >
              <TrashIcon />
              <span>
                {clearingIds.size > 0
                  ? "Limpiando..."
                  : `Limpiar registro (${cleanableJobIds.length})`}
              </span>
            </button>
          </div>
        )}

        {confirmClearTarget && confirmClearTarget.length > 0 && (
          <div style={{ padding: "12px 20px 0" }}>
            <div
              className="alert alert-warning"
              role="alert"
              style={{
                display: "flex",
                flexWrap: "wrap",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 10,
              }}
            >
              <span>
                <strong>Confirmar limpieza:</strong> se quitarán{" "}
                <strong>{confirmClearTarget.length} registro(s)</strong> ya entregados del listado y
                su copia procesada temporal. Tus archivos originales y la auditoría ISO permanecen
                intactos.
              </span>
              <div className="toolbar" style={{ gap: 8 }}>
                <button
                  type="button"
                  className="btn-clean-record"
                  disabled={clearingIds.size > 0}
                  onClick={() => void handleClearResults(confirmClearTarget)}
                >
                  <TrashIcon />
                  <span>Sí, limpiar ahora</span>
                </button>
                <Button variant="ghost" size="sm" onClick={() => setConfirmClearTarget(null)}>
                  Cancelar
                </Button>
              </div>
            </div>
          </div>
        )}

        {cleanupNotice && (
          <div style={{ padding: "12px 20px 0" }}>
            <div className="alert alert-info" role="status">
              {cleanupNotice}
            </div>
          </div>
        )}

        {cloudUploadStatus && (
          <div style={{ padding: "12px 20px 0" }}>
            <div
              className="alert alert-info"
              style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}
            >
              <span>{cloudUploadStatus}</span>
              {cloudUploadLink && (
                <a
                  href={cloudUploadLink}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  Abrir en la nube ↗
                </a>
              )}
            </div>
          </div>
        )}

        {zipError && (
          <div style={{ padding: "12px 20px 0" }}>
            <div className="alert alert-error" role="alert">
              {zipError}
            </div>
          </div>
        )}

        {results.length > 0 && (
          <div className="list-filter-strip" aria-label="Filtrar resultados">
            <div className="list-filter-pills" role="group" aria-label="Filtro rápido por estado">
              <button
                type="button"
                className={`list-filter-pill ${listFilter === "all" ? "active" : ""}`}
                onClick={() => setListFilter("all")}
              >
                Todos ({results.length})
              </button>
              <button
                type="button"
                className={`list-filter-pill ${listFilter === "ready" ? "active" : ""}`}
                onClick={() => setListFilter("ready")}
              >
                Listos para descargar ({downloadableResults.length})
              </button>
              {cleanableJobIds.length > 0 && (
                <button
                  type="button"
                  className={`list-filter-pill ${listFilter === "delivered" ? "active" : ""}`}
                  onClick={() => setListFilter("delivered")}
                >
                  Ya entregados ({cleanableJobIds.length})
                </button>
              )}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <input
                type="text"
                className="input"
                style={{ minWidth: 180, maxWidth: 220, minHeight: 34, fontSize: 12.5 }}
                placeholder="Prefijo opcional (ej. 2026-12_)"
                aria-label="Prefijo opcional al descargar o subir"
                value={filenamePrefix}
                onChange={(e) => setFilenamePrefix(e.target.value)}
              />
              <button
                type="button"
                className={`list-filter-pill ${filenamePrefix === monthPrefix ? "active" : ""}`}
                onClick={() =>
                  setFilenamePrefix((prev) => (prev === monthPrefix ? "" : monthPrefix))
                }
                title="Agregar año y mes al nombre del archivo"
              >
                + {monthPrefix}
              </button>
              <input
                type="search"
                className="input"
                style={{ minWidth: 210, maxWidth: 280, minHeight: 34, fontSize: 13 }}
                placeholder="Buscar archivo o formato..."
                aria-label="Buscar en resultados"
                value={listSearch}
                onChange={(e) => setListSearch(e.target.value)}
              />
            </div>
          </div>
        )}

        <div className="table-wrap">
          <table className="pro-list-table">
            <thead>
              <tr>
                <th style={{ width: 42 }}>
                  <input
                    type="checkbox"
                    aria-label="Seleccionar todos los resultados descargables"
                    checked={
                      downloadableResults.length > 0 &&
                      selectedJobIds.size === downloadableResults.length
                    }
                    onChange={toggleAll}
                  />
                </th>
                <th>{uiMode === "simple" ? "Archivo" : "Documento optimizado"}</th>
                <th>Fecha de creación</th>
                <th className="text-right">{uiMode === "simple" ? "Peso" : "Tamaño"}</th>
                <th className="text-right">Ahorro real</th>
                <th>{uiMode === "simple" ? "Verificación" : "Estado"}</th>
                {uiMode === "technical" && <th>Método</th>}
                <th style={{ width: 122, textAlign: "center" }}>Descarga</th>
                <th style={{ width: 96, textAlign: "center" }}>Detalles</th>
                <th style={{ width: 108, textAlign: "center" }}>Limpiar</th>
              </tr>
            </thead>
            <tbody>
              {filteredResults.length === 0 ? (
                <tr>
                  <td colSpan={uiMode === "technical" ? 10 : 9} className="empty-cell">
                    {results.length === 0
                      ? "No existen resultados procesados todavía."
                      : "Ningún archivo coincide con la búsqueda o filtro actual."}
                  </td>
                </tr>
              ) : (
                filteredResults.map((item) => {
                  const cloudUploads = cloudUploadsByJob[item.job_id] ?? [];
                  const isDownloaded = downloadedJobIds.has(item.job_id);
                  const isSavedInCloud = cloudUploads.length > 0 || cloudSavedJobIds.has(item.job_id);
                  const canClean = isDownloaded || isSavedInCloud;
                  const isClearing = clearingIds.has(item.job_id);
                  const created = splitCreationDate(item.completed_at);

                  return (
                    <tr
                      key={item.job_id}
                      className={canClean ? "result-row-delivered" : undefined}
                    >
                      <td>
                        <input
                          type="checkbox"
                          disabled={!item.downloadable}
                          checked={selectedJobIds.has(item.job_id)}
                          aria-label={`Seleccionar ${item.filename} para ZIP`}
                          onChange={() => toggleOne(item.job_id)}
                        />
                      </td>
                      <td>
                        <div className="file-cell-pro">
                          <span
                            className={`file-ext-badge ${formatToneClass(item.detected_format)}`}
                            aria-hidden="true"
                          >
                            {item.detected_format.slice(0, 4)}
                          </span>
                          <div className="file-meta-stack">
                            <span className="file-name-primary" title={item.filename}>
                              {item.filename}
                            </span>
                            <div className="file-submeta-row">
                              {isDownloaded && (
                                <span className="delivery-chip">✓ Descargado</span>
                              )}
                              {isSavedInCloud && cloudUploads.length === 0 && (
                                <span className="badge badge-success" style={{ fontSize: 11 }}>
                                  ✓ En la nube
                                </span>
                              )}
                              {cloudUploads.map((u) =>
                                u.web_url ? (
                                  <a
                                    key={`${item.job_id}-${u.provider_id}`}
                                    href={u.web_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="badge badge-success"
                                    style={{ textDecoration: "none", fontSize: 11 }}
                                    title={`Abrir ${u.remote_path}`}
                                  >
                                    En{" "}
                                    {u.provider_id === "gdrive"
                                      ? "Drive"
                                      : u.provider_id === "onedrive"
                                        ? "OneDrive"
                                        : "S3"}{" "}
                                    ↗
                                  </a>
                                ) : (
                                  <Badge key={`${item.job_id}-${u.provider_id}`} tone="success">
                                    En {u.provider_id.toUpperCase()}
                                  </Badge>
                                ),
                              )}
                              {item.warnings && item.warnings.length > 0 && !item.downloadable && (
                                <span style={{ fontSize: 11.5, color: "var(--color-warning)" }}>
                                  {uiMode === "simple"
                                    ? friendlyWarningMessage(item.warnings[0])
                                    : item.warnings[0]}
                                </span>
                              )}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <div className="date-cell-pro" title={formatDateTime(item.completed_at)}>
                          <span className="date-cell-day">{created.day}</span>
                          {created.time && (
                            <span className="date-cell-time mono">{created.time}</span>
                          )}
                        </div>
                      </td>
                      <td className="text-right">
                        <div className="size-transition-cell mono">
                          <span className="size-final-bold">{formatBytes(item.final_size)}</span>
                          <span className="size-orig-muted">
                            de {formatBytes(item.original_size)}
                          </span>
                        </div>
                      </td>
                      <td className="text-right">
                        <div className="savings-stack">
                          <span
                            className={`savings-pill mono ${item.saved_bytes <= 0 ? "neutral" : ""}`}
                          >
                            {item.saved_bytes > 0
                              ? `-${item.reduction_pct}% · ${formatBytes(item.saved_bytes)}`
                              : "0% (óptimo)"}
                          </span>
                          <div className="savings-bar-mini" aria-hidden="true">
                            <div
                              className="savings-bar-mini-fill"
                              style={{ width: `${Math.min(100, Math.max(0, item.reduction_pct))}%` }}
                            />
                          </div>
                        </div>
                      </td>
                      <td>
                        <Badge tone={item.validation_passed ? "success" : "error"}>
                          {item.validation_passed
                            ? uiMode === "simple"
                              ? "✓ Verificado"
                              : "Validado"
                            : "Fallido"}
                        </Badge>
                      </td>
                      {uiMode === "technical" && (
                        <td className="mono" style={{ fontSize: 11.5 }} title={item.technique}>
                          {item.technique}
                        </td>
                      )}
                      <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                        {item.downloadable ? (
                          <a
                            className="btn btn-primary btn-sm"
                            href={apiClient.getDownloadUrl(item.job_id, filenamePrefix)}
                            download
                            onClick={() => markAsDownloaded([item.job_id])}
                          >
                            <IconDownload />
                            <span>Descargar</span>
                          </a>
                        ) : (
                          <Badge tone={toneForStatus(item.status)}>
                            {statusLabel(item.status)}
                          </Badge>
                        )}
                      </td>
                      <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedDetail(item)}
                        >
                          {uiMode === "simple" ? "Detalles" : "Inspeccionar"}
                        </Button>
                      </td>
                      <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                        {canClean ? (
                          <button
                            type="button"
                            className="btn-clean-record"
                            disabled={isClearing}
                            onClick={() => setConfirmClearTarget([item.job_id])}
                            title="Limpiar este registro ya entregado"
                          >
                            <TrashIcon />
                            <span>{isClearing ? "Limpiando..." : "Limpiar"}</span>
                          </button>
                        ) : (
                          <span
                            style={{ color: "var(--color-border-strong)", fontSize: 13 }}
                            title="Disponible tras descargar o guardar en la nube"
                          >
                            —
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      <Modal
        open={selectedDetail !== null}
        title={selectedDetail ? `Verificación de Integridad — ${selectedDetail.filename}` : ""}
        onClose={() => {
          setSelectedDetail(null);
          setShowPdfPreview(false);
        }}
        footer={
          selectedDetail?.downloadable ? (
            <div className="toolbar" style={{ gap: 8 }}>
              <a
                className="btn btn-primary"
                href={apiClient.getDownloadUrl(selectedDetail.job_id, filenamePrefix)}
                download
                onClick={() => markAsDownloaded([selectedDetail.job_id])}
              >
                <IconDownload />
                <span>Descargar resultado validado</span>
              </a>
              {isEligibleForCleanup(selectedDetail.job_id) && (
                <button
                  type="button"
                  className="btn-clean-record"
                  disabled={clearingIds.has(selectedDetail.job_id)}
                  onClick={() => void handleClearResults([selectedDetail.job_id])}
                >
                  <TrashIcon />
                  <span>Limpiar registro</span>
                </button>
              )}
            </div>
          ) : (
            <Button variant="secondary" onClick={() => setSelectedDetail(null)}>
              Cerrar
            </Button>
          )
        }
      >
        {selectedDetail && (
          <>
            {selectedDetail.downloadable &&
              ["png", "jpeg", "webp", "gif"].includes(selectedDetail.detected_format) && (
                <ImageCompareSlider
                  originalUrl={apiClient.getPreviewImageUrl(selectedDetail.job_id, "original")}
                  processedUrl={apiClient.getPreviewImageUrl(selectedDetail.job_id, "processed")}
                  alt={selectedDetail.filename}
                />
              )}

            {selectedDetail.downloadable && selectedDetail.detected_format === "pdf" && (
              <div style={{ display: "grid", gap: 8 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <span style={{ fontSize: 13, fontWeight: 600, color: "var(--color-text)" }}>
                    Vista previa del PDF optimizado
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => setShowPdfPreview((v) => !v)}
                  >
                    {showPdfPreview ? "Ocultar PDF" : "Ver vista previa PDF"}
                  </Button>
                </div>
                {showPdfPreview && (
                  <iframe
                    src={apiClient.getPreviewPdfUrl(selectedDetail.job_id)}
                    title={`Vista previa de ${selectedDetail.filename}`}
                    style={{
                      width: "100%",
                      height: 380,
                      border: "1px solid var(--color-border)",
                      borderRadius: "var(--radius-md)",
                      background: "#f8fafc",
                    }}
                  />
                )}
              </div>
            )}

            <ComparisonBar
              originalBytes={selectedDetail.original_size}
              finalBytes={selectedDetail.final_size}
              labelOriginal="Peso original (intacto)"
              labelFinal={`Peso final (-${selectedDetail.reduction_pct}%)`}
            />

            {selectedDetail.downloadable && connectedClouds.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                <div className="toolbar">
                  {connectedClouds.map((cloud) => (
                    <Button
                      key={cloud.provider_id}
                      variant="secondary"
                      size="sm"
                      onClick={() =>
                        void handleUploadToCloud(cloud.provider_id, selectedDetail.job_id)
                      }
                    >
                      Guardar en {cloud.display_name}
                    </Button>
                  ))}
                </div>
                {cloudUploadStatus && (
                  <div className="alert alert-info">{cloudUploadStatus}</div>
                )}
              </div>
            )}

            <dl className="detail-kv">
              <dt>Fecha de creación</dt>
              <dd className="mono">{formatDateTime(selectedDetail.completed_at)}</dd>
              <dt>Estado</dt>
              <dd>
                <Badge tone={toneForStatus(selectedDetail.status)}>
                  {statusLabel(selectedDetail.status)}
                </Badge>
              </dd>
              <dt>Integridad</dt>
              <dd>
                <Badge tone={selectedDetail.validation_passed ? "success" : "error"}>
                  {selectedDetail.validation_passed
                    ? "Estructural y semántica verificada"
                    : "Validación rechazada"}
                </Badge>
              </dd>
              <dt>Algoritmo</dt>
              <dd className="mono">{selectedDetail.technique}</dd>
              <dt>SHA-256 Original</dt>
              <dd className="mono" title={selectedDetail.sha256_original}>
                {selectedDetail.sha256_original}
              </dd>
              <dt>SHA-256 Salida</dt>
              <dd className="mono" title={selectedDetail.sha256_output ?? ""}>
                {selectedDetail.sha256_output ?? shortHash(null)}
              </dd>
              {selectedDetail.warnings && selectedDetail.warnings.length > 0 && (
                <>
                  <dt>Observaciones</dt>
                  <dd style={{ color: "var(--color-warning)" }}>
                    {selectedDetail.warnings.join(" | ")}
                  </dd>
                </>
              )}
              {selectedDetail.error && (
                <>
                  <dt>Error</dt>
                  <dd style={{ color: "var(--color-error)" }}>{selectedDetail.error}</dd>
                </>
              )}
            </dl>
          </>
        )}
      </Modal>
      {/* Pantalla de carga profesional mientras se suben documentos a la nube */}
      {cloudUploadModal && (
        <div
          className="cloud-upload-overlay"
          role="dialog"
          aria-modal="true"
          aria-busy="true"
          aria-label={`Subiendo documentos a ${cloudUploadModal.providerLabel}`}
        >
          <div className="cloud-upload-card">
            <div className="cloud-upload-spinner-wrap" aria-hidden="true">
              <div className="cloud-upload-ring" />
              <div className="cloud-upload-icon-core">
                <CloudUploadIcon />
              </div>
            </div>

            <div>
              <h3 className="cloud-upload-title">
                {cloudUploadModal.asZip
                  ? `Empaquetando y subiendo ZIP a ${cloudUploadModal.providerLabel}`
                  : `Subiendo a ${cloudUploadModal.providerLabel}...`}
              </h3>
              <p className="cloud-upload-subtitle">
                {cloudUploadModal.files.length} documento
                {cloudUploadModal.files.length === 1 ? "" : "s"} seleccionado
                {cloudUploadModal.files.length === 1 ? "" : "s"}
                {cloudUploadModal.totalBytes > 0
                  ? ` · ${formatBytes(cloudUploadModal.totalBytes)}`
                  : ""}
              </p>
            </div>

            <div className="cloud-upload-progress-track" aria-hidden="true">
              <div className="cloud-upload-progress-indeterminate" />
            </div>

            {cloudUploadModal.files.length > 0 && (
              <div className="cloud-upload-files-preview">
                {cloudUploadModal.files.slice(0, 6).map((f, idx) => (
                  <div key={`${f.filename}-${idx}`} className="cloud-upload-file-row">
                    <span className="cloud-upload-file-name" title={f.filename}>
                      {f.filename}
                    </span>
                    {f.size > 0 && (
                      <span className="mono" style={{ color: "#64748b", flexShrink: 0 }}>
                        {formatBytes(f.size)}
                      </span>
                    )}
                  </div>
                ))}
                {cloudUploadModal.files.length > 6 && (
                  <div style={{ fontSize: 11.5, color: "#64748b", textAlign: "center" }}>
                    +{cloudUploadModal.files.length - 6} archivo(s) más...
                  </div>
                )}
              </div>
            )}

            <div className="cloud-upload-hint">
              <span>Transferencia cifrada · Verificando integridad SHA-256 · No cierres esta ventana</span>
            </div>
          </div>
        </div>
      )}
      {/* Modal detallado de resultado (éxito, parcial o fallo) */}
      <CloudUploadResultModal outcome={cloudOutcome} onClose={() => setCloudOutcome(null)} />
    </>
  );
}
