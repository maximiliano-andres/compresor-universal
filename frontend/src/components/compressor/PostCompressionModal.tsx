import { useEffect, useMemo, useState } from "react";
import { apiClient } from "../../api/client";
import type { BatchProgress, CloudProviderStatus, ProcessingResultItem } from "../../types/api";
import { formatBytes } from "../../utils/format";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { IconDownload } from "../ui/Icons";
import {
  CloudUploadResultModal,
  type CloudUploadOutcome,
} from "../cloud/CloudUploadResultModal";
import { useAccessibleDialog } from "../../hooks/useAccessibleDialog";

interface PostCompressionModalProps {
  open: boolean;
  progress: BatchProgress | null;
  connectedClouds: CloudProviderStatus[];
  actor: string;
  autoCloudStatus: string | null;
  autoCloudLink: string | null;
  onClose: () => void;
  onGoToResults: () => void;
  onAfterClear: () => void;
}

const DOWNLOADED_STORAGE_KEY = "compresor_downloaded_jobs_v1";
const CLOUD_SAVED_STORAGE_KEY = "compresor_cloud_saved_jobs_v1";

function persistJobIds(storageKey: string, ids: string[]): void {
  try {
    const raw = window.localStorage.getItem(storageKey);
    const existing: string[] = raw ? (JSON.parse(raw) as string[]) : [];
    const merged = Array.from(new Set([...existing, ...ids])).slice(-500);
    window.localStorage.setItem(storageKey, JSON.stringify(merged));
  } catch {
    // ignore storage errors
  }
}

function CheckCircleIcon() {
  return (
    <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
      <circle cx="12" cy="12" r="10" />
      <path d="M8 12.5l2.5 2.5 5.5-5.5" />
    </svg>
  );
}

function CloudUploadIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M16 16l-4-4-4 4" />
      <path d="M12 12v9" />
      <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3" />
    </svg>
  );
}

function TrashIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <polyline points="3 6 5 6 21 6" />
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
    </svg>
  );
}

export function PostCompressionModal({
  open,
  progress,
  connectedClouds,
  actor,
  autoCloudStatus,
  autoCloudLink,
  onClose,
  onGoToResults,
  onAfterClear,
}: PostCompressionModalProps) {
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [uploadingCloudLabel, setUploadingCloudLabel] = useState<string | null>(null);
  const [uploadingAsZip, setUploadingAsZip] = useState(false);
  const [cloudOutcome, setCloudOutcome] = useState<CloudUploadOutcome | null>(null);
  const [actionFeedback, setActionFeedback] = useState<string | null>(null);
  const [actionLink, setActionLink] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [deliveredLocal, setDeliveredLocal] = useState(false);
  const [deliveredCloud, setDeliveredCloud] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearedDone, setClearedDone] = useState(false);
  const [filenamePrefix, setFilenamePrefix] = useState("");
  const [resultsByJob, setResultsByJob] = useState<Record<string, ProcessingResultItem>>({});

  const monthPrefix = useMemo(() => {
    const now = new Date();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    return `${now.getFullYear()}-${m}_`;
  }, []);
  const dialogRef = useAccessibleDialog(open && !uploadingCloudLabel && !cloudOutcome, onClose, {
    closeOnEscape: !uploadingCloudLabel && !cloudOutcome,
  });

  useEffect(() => {
    if (!open || !progress) return;
    let cancelled = false;
    const jobIdSet = new Set(progress.jobs.map((j) => j.job_id));
    void apiClient
      .getResults(200)
      .then((list) => {
        if (cancelled) return;
        const map: Record<string, ProcessingResultItem> = {};
        for (const item of list) {
          if (jobIdSet.has(item.job_id)) {
            map[item.job_id] = item;
          }
        }
        setResultsByJob(map);
      })
      .catch(() => {
        // fallback gracefully without size breakdown
      });
    return () => {
      cancelled = true;
    };
  }, [open, progress]);

  const summary = useMemo(() => {
    if (!progress) {
      return {
        downloadableJobs: [],
        skippedCount: 0,
        failedCount: 0,
        totalOrig: 0,
        totalFinal: 0,
        totalSaved: 0,
        reductionPct: 0,
      };
    }
    const downloadableJobs = progress.jobs.filter((j) => j.status === "completed");
    const skippedCount = progress.jobs.filter((j) => j.status === "skipped").length;
    const failedCount = progress.jobs.filter((j) => j.status === "failed").length;
    const totalOrig = progress.jobs.reduce(
      (acc, j) => acc + (resultsByJob[j.job_id]?.original_size ?? 0),
      0,
    );
    const totalFinal = progress.jobs.reduce(
      (acc, j) => acc + (resultsByJob[j.job_id]?.final_size ?? 0),
      0,
    );
    const totalSaved = Math.max(0, totalOrig - totalFinal);
    const reductionPct = totalOrig > 0 ? Math.round((totalSaved / totalOrig) * 1000) / 10 : 0;
    return {
      downloadableJobs,
      skippedCount,
      failedCount,
      totalOrig,
      totalFinal,
      totalSaved,
      reductionPct,
    };
  }, [progress, resultsByJob]);

  if (!open || !progress) return null;

  const downloadableIds = summary.downloadableJobs.map((j) => j.job_id);
  const isSingleFile = summary.downloadableJobs.length === 1;
  const singleJob = isSingleFile ? summary.downloadableJobs[0] : null;
  const canClean =
    !clearedDone &&
    downloadableIds.length > 0 &&
    (deliveredLocal || deliveredCloud || Boolean(autoCloudLink));

  const handleDownloadAll = async () => {
    if (downloadableIds.length === 0) return;
    setActionError(null);
    if (singleJob) {
      const link = document.createElement("a");
      link.href = apiClient.getDownloadUrl(singleJob.job_id, filenamePrefix);
      link.download = singleJob.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      persistJobIds(DOWNLOADED_STORAGE_KEY, [singleJob.job_id]);
      setDeliveredLocal(true);
      setActionFeedback(`Descarga iniciada: ${singleJob.filename}`);
      return;
    }

    setDownloadingZip(true);
    try {
      const blob = await apiClient.downloadResultsZip(downloadableIds, filenamePrefix);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `archivos_optimizados_${downloadableIds.length}.zip`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      persistJobIds(DOWNLOADED_STORAGE_KEY, downloadableIds);
      setDeliveredLocal(true);
      setActionFeedback(`ZIP descargado con ${downloadableIds.length} archivo(s) verificado(s).`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "No se pudo descargar el paquete ZIP.");
    } finally {
      setDownloadingZip(false);
    }
  };

  const handleCloudUpload = async (cloud: CloudProviderStatus, asZip: boolean) => {
    if (downloadableIds.length === 0) return;
    setActionError(null);
    setActionFeedback(null);
    setActionLink(null);
    setUploadingCloudLabel(cloud.display_name);
    setUploadingAsZip(asZip);
    try {
      const res = await apiClient.uploadBatchToCloud(
        cloud.provider_id,
        downloadableIds,
        asZip,
        actor,
        filenamePrefix,
      );
      const okCount = res.uploaded.length;
      if (okCount > 0) {
        const failedSet = new Set(res.errors.map((e) => e.job_id));
        const okIds = downloadableIds.filter((id) => !failedSet.has(id));
        persistJobIds(CLOUD_SAVED_STORAGE_KEY, okIds);
        setDeliveredCloud(true);
      }
      const firstLink = res.uploaded.find((u) => u.web_url)?.web_url ?? null;
      setActionLink(firstLink);
      setActionFeedback(
        asZip
          ? `Paquete ZIP guardado en ${cloud.display_name}.`
          : `${okCount} documento(s) guardado(s) en ${cloud.display_name}.`,
      );
      setCloudOutcome({
        providerLabel: cloud.display_name,
        mode: asZip ? "zip" : "files",
        uploaded: res.uploaded,
        errors: res.errors.map((e) => ({
          label: progress.jobs.find((j) => j.job_id === e.job_id)?.filename ?? e.job_id,
          error: e.error,
        })),
      });
    } catch (err) {
      const msg =
        err instanceof Error ? err.message : `No se pudo subir a ${cloud.display_name}.`;
      setActionError(msg);
      setCloudOutcome({
        providerLabel: cloud.display_name,
        mode: asZip ? "zip" : "files",
        uploaded: [],
        errors: [
          {
            label: asZip
              ? `Paquete ZIP (${downloadableIds.length} archivo${downloadableIds.length === 1 ? "" : "s"})`
              : `${downloadableIds.length} documento(s)`,
            error: msg,
          },
        ],
      });
    } finally {
      setUploadingCloudLabel(null);
      setUploadingAsZip(false);
    }
  };

  const handleClearBatch = async () => {
    if (!canClean) return;
    setClearing(true);
    setActionError(null);
    try {
      const res = await apiClient.clearResults(downloadableIds, actor);
      setClearedDone(true);
      setActionFeedback(
        `Registro limpiado (${res.cleared_count} archivo(s) removidos del listado · auditoría intacta).`,
      );
      onAfterClear();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "No se pudo limpiar el registro.");
    } finally {
      setClearing(false);
    }
  };

  return (
    <>
      <div
        className="post-comp-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label="Resumen y acciones tras compresión"
      >
        <div ref={dialogRef} tabIndex={-1} className="post-comp-card">
          {/* Cabecera visual limpia */}
          <div className="post-comp-head">
            <div className="post-comp-head-left">
              <div
                className={`post-comp-status-icon ${summary.failedCount > 0 && downloadableIds.length === 0 ? "err" : "ok"}`}
                aria-hidden="true"
              >
                <CheckCircleIcon />
              </div>
              <div>
                <h2 className="post-comp-title">
                  {downloadableIds.length > 0
                    ? "¡Compresión completada!"
                    : summary.skippedCount > 0
                      ? "Tus archivos ya estaban optimizados"
                      : "Proceso finalizado con alertas"}
                </h2>
                <p className="post-comp-subtitle">
                  {downloadableIds.length > 0
                    ? "Elige qué quieres hacer ahora con tus documentos verificados:"
                    : "No fue necesario crear copias adicionales. Tus originales siguen intactos."}
                </p>
              </div>
            </div>
            <button
              type="button"
              className="post-comp-close"
              onClick={onClose}
              aria-label="Cerrar ventana"
            >
              ✕
            </button>
          </div>

          {/* 3 KPIs rápidos */}
          <div className="post-comp-kpis">
            <div className="post-comp-kpi">
              <span className="post-comp-kpi-label">Archivos listos</span>
              <strong className="post-comp-kpi-value">
                {downloadableIds.length}{" "}
                <span className="post-comp-kpi-sub">de {progress.total_files}</span>
              </strong>
            </div>
            <div className="post-comp-kpi highlight">
              <span className="post-comp-kpi-label">Ahorro real</span>
              <strong className="post-comp-kpi-value mono">
                {formatBytes(summary.totalSaved)}{" "}
                <span className="post-comp-kpi-pill">-{summary.reductionPct}%</span>
              </strong>
            </div>
            <div className="post-comp-kpi">
              <span className="post-comp-kpi-label">Peso final</span>
              <strong className="post-comp-kpi-value mono">
                {formatBytes(summary.totalFinal)}
              </strong>
              <span className="post-comp-kpi-sub mono">
                Antes {formatBytes(summary.totalOrig)}
              </span>
            </div>
          </div>

          {/* Lista compacta de archivos procesados */}
          <div className="post-comp-files">
            {progress.jobs.map((job) => {
              const resItem = resultsByJob[job.job_id];
              return (
                <div key={job.job_id} className="post-comp-file-row">
                  <div className="post-comp-file-info">
                    <span className="post-comp-file-name" title={job.filename}>
                      {job.filename}
                    </span>
                    <span className="post-comp-file-sizes mono">
                      {resItem
                        ? `${formatBytes(resItem.original_size)} → ${formatBytes(resItem.final_size)}${resItem.saved_bytes > 0 ? ` (-${resItem.reduction_pct}%)` : ""}`
                        : job.technique || "Verificado"}
                    </span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                    {job.status === "completed" ? (
                      <>
                        <Badge tone="success">Listo</Badge>
                        {!clearedDone && (
                          <a
                            href={apiClient.getDownloadUrl(job.job_id)}
                            download={job.filename}
                            className="btn btn-ghost btn-sm"
                            onClick={() => {
                              persistJobIds(DOWNLOADED_STORAGE_KEY, [job.job_id]);
                              setDeliveredLocal(true);
                            }}
                          >
                            <IconDownload />
                          </a>
                        )}
                      </>
                    ) : job.status === "skipped" ? (
                      <Badge tone="info">Ya óptimo</Badge>
                    ) : (
                      <Badge tone="error">Error</Badge>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Avisos de estado */}
          {(actionFeedback || autoCloudStatus) && (
            <div
              className="alert alert-info"
              role="status"
              style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}
            >
              <span>{actionFeedback ?? autoCloudStatus}</span>
              {(actionLink ?? autoCloudLink) && (
                <a
                  href={(actionLink ?? autoCloudLink) ?? undefined}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  Abrir en nube ↗
                </a>
              )}
            </div>
          )}

          {actionError && (
            <div className="alert alert-error" role="alert">
              {actionError}
            </div>
          )}

          {/* Renombrado opcional en lote (prefijo / fecha) */}
          {downloadableIds.length > 0 && !clearedDone && (
            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: 8,
                padding: "10px 12px",
                background: "#f8fafc",
                border: "1px solid var(--color-border)",
                borderRadius: "var(--radius-md)",
              }}
            >
              <span style={{ fontSize: 12, fontWeight: 600, color: "var(--color-text-secondary)" }}>
                Prefijo opcional:
              </span>
              <input
                type="text"
                className="input"
                style={{ flex: "1 1 150px", minHeight: 32, fontSize: 12.5 }}
                placeholder="Ej. Facturas_ o 2026-12_"
                aria-label="Prefijo opcional para renombrar archivos"
                value={filenamePrefix}
                onChange={(e) => setFilenamePrefix(e.target.value)}
              />
              <button
                type="button"
                className={`list-filter-pill ${filenamePrefix === monthPrefix ? "active" : ""}`}
                onClick={() =>
                  setFilenamePrefix((prev) => (prev === monthPrefix ? "" : monthPrefix))
                }
              >
                + {monthPrefix}
              </button>
              <button
                type="button"
                className={`list-filter-pill ${filenamePrefix === "Final_" ? "active" : ""}`}
                onClick={() => setFilenamePrefix((prev) => (prev === "Final_" ? "" : "Final_"))}
              >
                + Final_
              </button>
            </div>
          )}

          {/* Centro de acciones principales (Ley de Fitts: botones grandes y claros) */}
          {downloadableIds.length > 0 && !clearedDone && (
            <div className="post-comp-actions-grid">
              <button
                type="button"
                className="post-comp-action-btn primary"
                disabled={downloadingZip || Boolean(uploadingCloudLabel)}
                onClick={() => void handleDownloadAll()}
              >
                <IconDownload />
                <div className="post-comp-action-text">
                  <strong>
                    {downloadingZip
                      ? "Empaquetando ZIP..."
                      : isSingleFile
                        ? "Descargar archivo ahora"
                        : `Descargar todo en ZIP (${downloadableIds.length})`}
                  </strong>
                  <span>
                    {deliveredLocal
                      ? "✓ Descargado en este equipo"
                      : isSingleFile
                        ? "Guarda el archivo optimizado en tu PC"
                        : "Incluye todos los archivos + manifiesto SHA-256"}
                  </span>
                </div>
              </button>

              {connectedClouds.map((cloud) => (
                <button
                  key={cloud.provider_id}
                  type="button"
                  className="post-comp-action-btn cloud"
                  disabled={Boolean(uploadingCloudLabel) || downloadingZip}
                  onClick={() => void handleCloudUpload(cloud, false)}
                >
                  <CloudUploadIcon />
                  <div className="post-comp-action-text">
                    <strong>Guardar en {cloud.display_name}</strong>
                    <span>
                      {deliveredCloud
                        ? "✓ Respaldado en tu nube"
                        : `Carpeta mensual automática (${downloadableIds.length} archivo${downloadableIds.length === 1 ? "" : "s"})`}
                    </span>
                  </div>
                </button>
              ))}

              {connectedClouds.length > 0 && downloadableIds.length > 1 && (
                <button
                  type="button"
                  className="post-comp-action-btn subtle"
                  disabled={Boolean(uploadingCloudLabel) || downloadingZip}
                  onClick={() => void handleCloudUpload(connectedClouds[0], true)}
                >
                  <CloudUploadIcon />
                  <div className="post-comp-action-text">
                    <strong>Subir como ZIP a {connectedClouds[0].display_name}</strong>
                    <span>Empaqueta todo en un único .zip y lo respalda en la nube</span>
                  </div>
                </button>
              )}
            </div>
          )}

          {/* Pie de ventana: limpieza (solo si ya entregó) + navegación rápida */}
          <div className="post-comp-footer">
            <div>
              {canClean && (
                <button
                  type="button"
                  className="btn-clean-record"
                  disabled={clearing}
                  onClick={() => void handleClearBatch()}
                >
                  <TrashIcon />
                  <span>{clearing ? "Limpiando..." : "Limpiar registro"}</span>
                </button>
              )}
            </div>
            <div className="toolbar" style={{ gap: 8 }}>
              <Button variant="ghost" onClick={onClose}>
                Comprimir más archivos
              </Button>
              <Button
                variant="secondary"
                onClick={() => {
                  onClose();
                  onGoToResults();
                }}
              >
                Ir a Resultados →
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* Pantalla de carga profesional si el usuario sube a la nube desde esta ventana */}
      {uploadingCloudLabel && (
        <div
          className="cloud-upload-overlay"
          role="dialog"
          aria-modal="true"
          aria-busy="true"
          aria-label={`Subiendo documentos a ${uploadingCloudLabel}`}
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
                {uploadingAsZip
                  ? `Empaquetando y subiendo ZIP a ${uploadingCloudLabel}`
                  : `Subiendo a ${uploadingCloudLabel}...`}
              </h3>
              <p className="cloud-upload-subtitle">
                {downloadableIds.length} documento{downloadableIds.length === 1 ? "" : "s"} ·{" "}
                {formatBytes(summary.totalFinal)}
              </p>
            </div>
            <div className="cloud-upload-progress-track" aria-hidden="true">
              <div className="cloud-upload-progress-indeterminate" />
            </div>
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
