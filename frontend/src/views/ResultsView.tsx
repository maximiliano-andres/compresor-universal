import { useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { ProcessingResultItem } from "../types/api";
import {
  formatBytes,
  formatDateTime,
  shortHash,
  statusLabel,
} from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ComparisonBar } from "../components/ui/ComparisonBar";
import { IconDownload, IconRefresh } from "../components/ui/Icons";
import { Modal } from "../components/ui/Modal";

interface ResultsViewProps {
  results: ProcessingResultItem[];
  loading: boolean;
  onRefresh: () => void;
}

export function ResultsView({ results, loading, onRefresh }: ResultsViewProps) {
  const [selectedDetail, setSelectedDetail] = useState<ProcessingResultItem | null>(null);
  const [selectedJobIds, setSelectedJobIds] = useState<Set<string>>(new Set());
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [zipError, setZipError] = useState<string | null>(null);

  const downloadableResults = useMemo(
    () => results.filter((r) => r.downloadable),
    [results],
  );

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

  const handleBulkZipDownload = async () => {
    const ids = Array.from(selectedJobIds);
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
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Resultados Procesados ({results.length})</h2>
            <p className="panel-subtitle">
              Solo los archivos que superaron la validación binaria, estructural y semántica están
              habilitados para descarga individual o en paquete ZIP con manifiesto SHA-256.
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
            <Button variant="secondary" onClick={onRefresh} disabled={loading}>
              <IconRefresh />
              <span>{loading ? "Actualizando..." : "Actualizar"}</span>
            </Button>
          </div>
        </div>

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
                <th>Método</th>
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
                          {item.warnings[0]}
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
                    <td className="mono" style={{ fontSize: 12 }}>
                      {item.technique}
                    </td>
                    <td>
                      <div className="toolbar" style={{ gap: 6 }}>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => setSelectedDetail(item)}
                        >
                          Detalles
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
            <ComparisonBar
              originalBytes={selectedDetail.original_size}
              finalBytes={selectedDetail.final_size}
              labelOriginal="Peso original (intacto)"
              labelFinal={`Peso final (-${selectedDetail.reduction_pct}%)`}
            />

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
