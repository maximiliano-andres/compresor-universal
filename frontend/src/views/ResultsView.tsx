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

export function ResultsView({ results, uiMode, actor, loading, onRefresh }: ResultsViewProps) {
  const [selectedDetail, setSelectedDetail] = useState<ProcessingResultItem | null>(null);
  const [selectedJobIds, setSelectedJobIds] = useState<Set<string>>(new Set());
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [zipError, setZipError] = useState<string | null>(null);
  const [connectedClouds, setConnectedClouds] = useState<CloudProviderStatus[]>([]);
  const [cloudUploadsByJob, setCloudUploadsByJob] = useState<
    Record<string, CloudUploadHistoryEntry[]>
  >({});
  const [cloudUploadStatus, setCloudUploadStatus] = useState<string | null>(null);
  const [cloudUploadLink, setCloudUploadLink] = useState<string | null>(null);
  const [bulkCloudUploading, setBulkCloudUploading] = useState(false);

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
    try {
      const res = await apiClient.uploadResultToCloud(providerId, jobId, actor);
      setCloudUploadStatus(
        res.deduplicated
          ? `Ya existía en la nube (sin duplicar): ${res.remote_path}`
          : `Guardado en ${res.remote_path}`,
      );
      setCloudUploadLink(res.web_url ?? null);
      void loadCloudState();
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
      void loadCloudState();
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
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "Error generando el archivo ZIP.");
    } finally {
      setDownloadingZip(false);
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
                ? "Todos estos archivos fueron revisados automáticamente para asegurar que abran sin errores."
                : "Solo los archivos que superaron la validación binaria, estructural y semántica están habilitados para descarga individual o en paquete ZIP con manifiesto SHA-256."}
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
            <Button variant="secondary" onClick={onRefresh} disabled={loading}>
              <IconRefresh />
              <span>{loading ? "Actualizando..." : "Actualizar"}</span>
            </Button>
          </div>
        </div>

        {cloudUploadStatus && (
          <div style={{ padding: "12px 20px 0" }}>
            <div className="alert alert-info" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12 }}>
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
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 40 }}>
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
                <th>Documento</th>
                <th>Formato</th>
                <th className="text-right">Original</th>
                <th className="text-right">Final</th>
                <th className="text-right">Ahorro real</th>
                <th>Integridad</th>
                {uiMode === "technical" && <th>Método</th>}
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {results.length === 0 ? (
                <tr>
                  <td colSpan={9} className="empty-cell">
                    No existen resultados procesados todavía.
                  </td>
                </tr>
              ) : (
                results.map((item) => (
                  <tr key={item.job_id}>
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
                      <div style={{ fontWeight: 600 }}>{item.filename}</div>
                      <div className="mono" style={{ fontSize: 11, color: "var(--color-text-muted)" }}>
                        {formatDateTime(item.completed_at)}
                      </div>
                      {item.warnings && item.warnings.length > 0 && !item.downloadable && (
                        <div style={{ fontSize: 12, color: "var(--color-warning)", marginTop: 2 }}>
                          {uiMode === "simple"
                            ? friendlyWarningMessage(item.warnings[0])
                            : item.warnings[0]}
                        </div>
                      )}
                    </td>
                    <td>
                      <span className="mono" style={{ textTransform: "uppercase", fontSize: 12 }}>
                        {item.detected_format}
                      </span>
                    </td>
                    <td className="text-right mono">{formatBytes(item.original_size)}</td>
                    <td className="text-right mono">{formatBytes(item.final_size)}</td>
                    <td className="text-right mono">
                      <strong>{formatBytes(item.saved_bytes)}</strong>{" "}
                      <span style={{ color: "var(--color-text-muted)" }}>
                        ({item.reduction_pct}%)
                      </span>
                    </td>
                    <td>
                      <Badge tone={item.validation_passed ? "success" : "error"}>
                        {item.validation_passed ? "Validado" : "Fallido"}
                      </Badge>
                    </td>
                    {uiMode === "technical" && (
                      <td className="mono" style={{ fontSize: 12 }} title={item.technique}>
                        {item.technique}
                      </td>
                    )}
                    <td>
                      <div className="toolbar" style={{ gap: 6 }}>
                        {(cloudUploadsByJob[item.job_id] ?? []).map((u) =>
                          u.web_url ? (
                            <a
                              key={`${item.job_id}-${u.provider_id}`}
                              href={u.web_url}
                              target="_blank"
                              rel="noreferrer"
                              className="badge badge-success"
                              style={{ textDecoration: "none" }}
                              title={`Abrir ${u.remote_path}`}
                            >
                              En {u.provider_id === "gdrive" ? "Drive" : u.provider_id === "onedrive" ? "OneDrive" : "S3"} ↗
                            </a>
                          ) : (
                            <Badge key={`${item.job_id}-${u.provider_id}`} tone="success">
                              En {u.provider_id.toUpperCase()}
                            </Badge>
                          ),
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedDetail(item)}
                        >
                          {uiMode === "simple" ? "Detalles técnicos" : "Detalles"}
                        </Button>
                        {item.downloadable ? (
                          <a
                            className="btn btn-secondary btn-sm"
                            href={apiClient.getDownloadUrl(item.job_id)}
                            download
                          >
                            <IconDownload />
                            <span>Descargar</span>
                          </a>
                        ) : (
                          <Badge tone={toneForStatus(item.status)}>
                            {statusLabel(item.status)}
                          </Badge>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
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
            <a
              className="btn btn-primary"
              href={apiClient.getDownloadUrl(selectedDetail.job_id)}
              download
            >
              <IconDownload />
              <span>Descargar resultado validado</span>
            </a>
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
              <dt>Completado</dt>
              <dd className="mono">{formatDateTime(selectedDetail.completed_at)}</dd>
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
