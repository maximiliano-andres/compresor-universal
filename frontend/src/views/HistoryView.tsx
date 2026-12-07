import { useCallback, useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { AuditRecord } from "../types/api";
import { formatDateTime, shortHash, statusLabel } from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { IconDownload, IconRefresh } from "../components/ui/Icons";

const PAGE_SIZE = 20;

export function HistoryView() {
  const [records, setRecords] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [actor, setActor] = useState("");
  const [format, setFormat] = useState("");
  const [outcome, setOutcome] = useState("");
  const [page, setPage] = useState(1);

  const fetchAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await apiClient.getAudit({
        actor: actor.trim() || undefined,
        detected_format: format.trim() || undefined,
        outcome: outcome.trim() || undefined,
        limit: 500,
      });
      setRecords(rows);
      setPage(1);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Error cargando historial.");
    } finally {
      setLoading(false);
    }
  }, [actor, format, outcome]);

  useEffect(() => {
    void fetchAudit();
  }, [fetchAudit]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return records;
    return records.filter(
      (r) =>
        (r.file_path ?? "").toLowerCase().includes(q) ||
        (r.detected_format ?? "").toLowerCase().includes(q) ||
        (r.technique ?? "").toLowerCase().includes(q) ||
        r.actor.toLowerCase().includes(q) ||
        r.action.toLowerCase().includes(q) ||
        r.outcome.toLowerCase().includes(q),
    );
  }, [records, search]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const exportFilters = {
    actor: actor.trim() || undefined,
    detected_format: format.trim() || undefined,
    outcome: outcome.trim() || undefined,
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Historial de Operaciones y Auditoría ({filtered.length})</h2>
          <p className="panel-subtitle">
            Registro inmutable (append-only) con trazabilidad completa de hashes y validaciones
          </p>
        </div>
        <div className="toolbar">
          <a
            className="btn btn-secondary btn-sm"
            href={apiClient.getAuditExportUrl("csv", exportFilters)}
            download
          >
            <IconDownload />
            <span>Exportar CSV</span>
          </a>
          <a
            className="btn btn-secondary btn-sm"
            href={apiClient.getAuditExportUrl("json", exportFilters)}
            download
          >
            <IconDownload />
            <span>Exportar JSON</span>
          </a>
          <Button variant="secondary" size="sm" onClick={() => void fetchAudit()} disabled={loading}>
            <IconRefresh />
            <span>Actualizar</span>
          </Button>
        </div>
      </div>

      <div className="panel-body" style={{ paddingBottom: 0 }}>
        <div className="filters-bar">
          <input
            className="input"
            type="search"
            placeholder="Buscar archivo, técnica o acción..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
          />
          <input
            className="input"
            type="text"
            placeholder="Usuario (ej. local_user)"
            value={actor}
            onChange={(e) => setActor(e.target.value)}
          />
          <input
            className="input"
            type="text"
            placeholder="Formato (ej. pdf, docx)"
            value={format}
            onChange={(e) => setFormat(e.target.value)}
          />
          <select
            className="select"
            aria-label="Filtrar por estado"
            value={outcome}
            onChange={(e) => setOutcome(e.target.value)}
          >
            <option value="">Todos los estados</option>
            <option value="published">Publicado</option>
            <option value="ready">Listo</option>
            <option value="simulated">Simulado</option>
            <option value="skipped_already_optimal">Ya óptimo</option>
            <option value="blocked">Bloqueado</option>
            <option value="rejected_validation">Rechazado</option>
            <option value="cancelled">Cancelado</option>
            <option value="failed">Error</option>
          </select>
          <Button variant="primary" onClick={() => void fetchAudit()}>
            Aplicar
          </Button>
        </div>

        {error && (
          <div className="alert alert-error" role="alert" style={{ marginBottom: 16 }}>
            {error}
          </div>
        )}
      </div>

      <div className="table-wrap">
        <table className="data-table">
          <thead>
            <tr>
              <th>Fecha</th>
              <th>Usuario</th>
              <th>Acción</th>
              <th>Formato</th>
              <th>Técnica</th>
              <th>Estado</th>
              <th>SHA-256 Original</th>
            </tr>
          </thead>
          <tbody>
            {pageRows.length === 0 ? (
              <tr>
                <td colSpan={7} className="empty-cell">
                  No se encontraron registros para los filtros seleccionados.
                </td>
              </tr>
            ) : (
              pageRows.map((row) => (
                <tr key={row.operation_id}>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {formatDateTime(row.timestamp_utc)}
                  </td>
                  <td>{row.actor}</td>
                  <td>
                    <span className="mono" style={{ fontSize: 12 }}>
                      {row.action}
                    </span>
                  </td>
                  <td className="mono" style={{ textTransform: "uppercase", fontSize: 12 }}>
                    {row.detected_format ?? "—"}
                  </td>
                  <td className="mono" style={{ fontSize: 12 }}>
                    {row.technique ?? "—"}
                  </td>
                  <td>
                    <Badge tone={toneForStatus(row.outcome)}>{statusLabel(row.outcome)}</Badge>
                  </td>
                  <td className="mono" style={{ fontSize: 12 }} title={row.hash_before ?? ""}>
                    {shortHash(row.hash_before)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="pagination">
        <span>
          Página <strong>{safePage}</strong> de <strong>{totalPages}</strong> ({filtered.length}{" "}
          registros)
        </span>
        <div className="toolbar">
          <Button
            variant="secondary"
            size="sm"
            disabled={safePage <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
          >
            Anterior
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={safePage >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
          >
            Siguiente
          </Button>
        </div>
      </div>
    </section>
  );
}
