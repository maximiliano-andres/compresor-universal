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

interface ResultsViewProps {
  results: ProcessingResultItem[];
  uiMode: UiMode;
  actor: string;
  loading: boolean;
  onRefresh: () => void;
}

const DOWNLOADED_STORAGE_KEY = "compresor_downloaded_jobs_v1";

function loadDownloadedJobIds(): Set<string> {
  try {
    const raw = window.localStorage.getItem(DOWNLOADED_STORAGE_KEY);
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

function saveDownloadedJobIds(ids: Set<string>): void {
  try {
    window.localStorage.setItem(DOWNLOADED_STORAGE_KEY, JSON.stringify(Array.from(ids).slice(-500)));
  } catch {
    // ignore storage errors
  }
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
    loadDownloadedJobIds(),
  );
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [clearingIds, setClearingIds] = useState<Set<string>>(new Set());
  const [zipError, setZipError] = useState<string | null>(null);
  const [cleanupNotice, setCleanupNotice] = useState<string | null>(null);
  const [connectedClouds, setConnectedClouds] = useState<CloudProviderStatus[]>([]);
  const [cloudUploadsByJob, setCloudUploadsByJob] = useState<
    Record<string, CloudUploadHistoryEntry[]>
  >({});
  const [cloudUploadStatus, setCloudUploadStatus] = useState<string | null>(null);
  const [cloudUploadLink, setCloudUploadLink] = useState<string | null>(null);
  const [bulkCloudUploading, setBulkCloudUploading] = useState(false);

  const markAsDownloaded = useCallback((ids: string[]) => {
    if (ids.length === 0) return;
    setDownloadedJobIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      saveDownloadedJobIds(next);
      return next;
    });
  }, []);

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
    setCloudUploadStatus(`Subiendo a ${providerId}...`);
    setCloudUploadLink(null);
    setCleanupNotice(null);
    try {
      const res = await apiClient.uploadResultToCloud(providerId, jobId, actor);
      setCloudUploadStatus(
        res.deduplicated
          ? `Ya existía en la nube (sin duplicar): ${res.remote_path}`
          : `Guardado en ${res.remote_path}`,
      );
      setCloudUploadLink(res.web_url ?? null);
      await loadCloudState();
    } catch (err) {
      setCloudUploadStatus(err instanceof Error ? err.message : "Error subiendo a la nube.");
    }
  };

  const handleBulkCloudUpload = async (providerId: string, asZip: boolean) => {
    const ids =
      selectedJobIds.size > 0
        ? Array.from(selectedJobIds)
        : downloadableResults.map((r) => r.job_id);
    if (ids.length === 0) return;
    setBulkCloudUploading(true);
    setZipError(null);
    setCleanupNotice(null);
    setCloudUploadStatus(
      asZip
        ? `Empaquetando y subiendo ZIP a ${providerId}...`
        : `Subiendo ${ids.length} archivo(s) a ${providerId}...`,
    );
    setCloudUploadLink(null);
    try {
      const res = await apiClient.uploadBatchToCloud(providerId, ids, asZip, actor);
      const okCount = res.uploaded.length;
      const dedupCount = res.uploaded.filter((u) => u.deduplicated).length;
      const errCount = res.errors.length;
      const firstLink = res.uploaded.find((u) => u.web_url)?.web_url ?? null;
      setCloudUploadLink(firstLink);
      setCloudUploadStatus(
        `Nube (${providerId}): ${okCount} guardado(s)` +
          (dedupCount > 0 ? ` (${dedupCount} ya existentes)` : "") +
          (errCount > 0 ? ` · ${errCount} error(es)` : ""),
      );
      await loadCloudState();
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "Error subiendo lote a la nube.");
      setCloudUploadStatus(null);
    } finally {
      setBulkCloudUploading(false);
    }
  };

  const downloadableResults = useMemo(
    () => results.filter((r) => r.downloadable),
    [results],
  );

  // Solo elegibles para limpieza si ya fueron descargados localmente O guardados en la nube
  const isEligibleForCleanup = useCallback(
    (jobId: string) =>
      downloadedJobIds.has(jobId) || (cloudUploadsByJob[jobId]?.length ?? 0) > 0,
    [downloadedJobIds, cloudUploadsByJob],
  );

  const cleanableJobIds = useMemo(
    () => results.filter((r) => isEligibleForCleanup(r.job_id)).map((r) => r.job_id),
    [results, isEligibleForCleanup],
  );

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
      const blob = await apiClient.downloadResultsZip(ids);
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
        saveDownloadedJobIds(next);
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
                onClick={() => void handleClearResults(cleanableJobIds)}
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
                <th>Documento optimizado</th>
                <th>Fecha de creación</th>
                <th className="text-right">Tamaño</th>
                <th className="text-right">Ahorro real</th>
                <th>Estado</th>
                {uiMode === "technical" && <th>Método</th>}
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {results.length === 0 ? (
                <tr>
                  <td colSpan={uiMode === "technical" ? 8 : 7} className="empty-cell">
                    No existen resultados procesados todavía.
                  </td>
                </tr>
              ) : (
                results.map((item) => {
                  const cloudUploads = cloudUploadsByJob[item.job_id] ?? [];
                  const isDownloaded = downloadedJobIds.has(item.job_id);
                  const isSavedInCloud = cloudUploads.length > 0;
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
                          {item.validation_passed ? "Validado" : "Fallido"}
                        </Badge>
                      </td>
                      {uiMode === "technical" && (
                        <td className="mono" style={{ fontSize: 11.5 }} title={item.technique}>
                          {item.technique}
                        </td>
                      )}
                      <td>
                        <div className="toolbar" style={{ gap: 6, flexWrap: "wrap" }}>
                          {item.downloadable ? (
                            <a
                              className="btn btn-secondary btn-sm"
                              href={apiClient.getDownloadUrl(item.job_id)}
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
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setSelectedDetail(item)}
                          >
                            {uiMode === "simple" ? "Detalles" : "Inspeccionar"}
                          </Button>
                          {canClean && (
                            <button
                              type="button"
                              className="btn-clean-record"
                              disabled={isClearing}
                              onClick={() => void handleClearResults([item.job_id])}
                              title="Limpiar este registro ya entregado"
                            >
                              <TrashIcon />
                              <span>{isClearing ? "Limpiando..." : "Limpiar registro"}</span>
                            </button>
                          )}
                        </div>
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
        onClose={() => setSelectedDetail(null)}
        footer={
          selectedDetail?.downloadable ? (
            <div className="toolbar" style={{ gap: 8 }}>
              <a
                className="btn btn-primary"
                href={apiClient.getDownloadUrl(selectedDetail.job_id)}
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
    </>
  );
}
