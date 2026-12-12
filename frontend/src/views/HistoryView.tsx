import { useCallback, useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { AuditRecord, RegisteredDocument } from "../types/api";
import { formatBytes, formatDateTime, shortHash, statusLabel } from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { IconDownload, IconRefresh } from "../components/ui/Icons";

const PAGE_SIZE = 20;

interface HistoryViewProps {
  documents: RegisteredDocument[];
  actor: string;
  onDocumentsChanged: () => Promise<void>;
}

export function HistoryView({ documents, actor: activeActor, onDocumentsChanged }: HistoryViewProps) {
  const [activeTab, setActiveTab] = useState<"audit" | "documents">("audit");
  const [records, setRecords] = useState<AuditRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [actor, setActor] = useState("");
  const [format, setFormat] = useState("");
  const [outcome, setOutcome] = useState("");
  const [page, setPage] = useState(1);

  // Estado de la pestaña permanente de Documentos Cargados
  const [docSearch, setDocSearch] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<Set<string>>(new Set());
  const [confirmDeleteIds, setConfirmDeleteIds] = useState<string[] | null>(null);
  const [deletingDocs, setDeletingDocs] = useState(false);
  const [docNotice, setDocNotice] = useState<string | null>(null);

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

  const filteredDocs = useMemo(() => {
    const q = docSearch.trim().toLowerCase();
    if (!q) return documents;
    return documents.filter(
      (d) =>
        d.filename.toLowerCase().includes(q) ||
        d.detected_format.toLowerCase().includes(q) ||
        d.sha256_original.toLowerCase().includes(q),
    );
  }, [documents, docSearch]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pageRows = filtered.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  const exportFilters = {
    actor: actor.trim() || undefined,
    detected_format: format.trim() || undefined,
    outcome: outcome.trim() || undefined,
  };

  const toggleAllDocs = () => {
    if (selectedDocIds.size === filteredDocs.length && filteredDocs.length > 0) {
      setSelectedDocIds(new Set());
    } else {
      setSelectedDocIds(new Set(filteredDocs.map((d) => d.document_id)));
    }
  };

  const toggleOneDoc = (docId: string) => {
    setSelectedDocIds((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  };

  const handleConfirmDeleteDocs = async (ids: string[]) => {
    if (ids.length === 0) return;
    setDeletingDocs(true);
    setConfirmDeleteIds(null);
    setError(null);
    setDocNotice(null);
    try {
      const res = await apiClient.deleteDocuments(ids, activeActor);
      setSelectedDocIds((prev) => {
        const next = new Set(prev);
        for (const id of res.deleted_document_ids) next.delete(id);
        return next;
      });
      setDocNotice(
        `Se eliminaron ${res.deleted_count} registro(s) del historial de documentos cargados (la auditoría inmutable permanece intacta).`,
      );
      await onDocumentsChanged();
      await fetchAudit();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudieron eliminar los registros.");
    } finally {
      setDeletingDocs(false);
    }
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">
            {activeTab === "audit"
              ? `Historial de Operaciones y Auditoría (${filtered.length})`
              : `Historial Permanente de Documentos Cargados (${filteredDocs.length})`}
          </h2>
          <p className="panel-subtitle">
            {activeTab === "audit"
              ? "Registro inmutable (append-only) con trazabilidad completa de hashes y validaciones"
              : "Todos los documentos ingresados al sistema permanecen aquí hasta que decidas eliminarlos manualmente"}
          </p>
        </div>
        <div className="toolbar" style={{ gap: 10 }}>
          <div className="cloud-segmented" role="tablist" aria-label="Secciones de historial">
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "audit"}
              className={`cloud-seg-btn ${activeTab === "audit" ? "active" : ""}`}
              onClick={() => setActiveTab("audit")}
            >
              Auditoría ({records.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === "documents"}
              className={`cloud-seg-btn ${activeTab === "documents" ? "active" : ""}`}
              onClick={() => setActiveTab("documents")}
            >
              Documentos cargados ({documents.length})
            </button>
          </div>

          {activeTab === "audit" ? (
            <>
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
              <Button
                variant="secondary"
                size="sm"
                onClick={() => void fetchAudit()}
                disabled={loading}
              >
                <IconRefresh />
                <span>Actualizar</span>
              </Button>
            </>
          ) : (
            selectedDocIds.size > 0 && (
              <button
                type="button"
                className="btn-clean-record"
                disabled={deletingDocs}
                onClick={() => setConfirmDeleteIds(Array.from(selectedDocIds))}
              >
                <span>
                  {deletingDocs
                    ? "Eliminando..."
                    : `Eliminar seleccionados (${selectedDocIds.size})`}
                </span>
              </button>
            )
          )}
        </div>
      </div>

      {activeTab === "audit" ? (
        <>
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
            <table className="pro-list-table">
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
                        <Badge tone={toneForStatus(row.outcome)}>
                          {statusLabel(row.outcome)}
                        </Badge>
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
              Página <strong>{safePage}</strong> de <strong>{totalPages}</strong> (
              {filtered.length} registros)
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
        </>
      ) : (
        <>
          <div className="panel-body" style={{ paddingBottom: 0, display: "grid", gap: 12 }}>
            <input
              className="input"
              type="search"
              placeholder="Buscar documento por nombre, formato o SHA-256..."
              value={docSearch}
              onChange={(e) => setDocSearch(e.target.value)}
            />

            {docNotice && (
              <div className="alert alert-info" role="status">
                {docNotice}
              </div>
            )}

            {error && (
              <div className="alert alert-error" role="alert">
                {error}
              </div>
            )}

            {confirmDeleteIds && confirmDeleteIds.length > 0 && (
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
                  <strong>Confirmar eliminación:</strong> se eliminarán{" "}
                  <strong>{confirmDeleteIds.length} registro(s)</strong> del historial de
                  documentos cargados. Tus archivos originales en disco y la auditoría ISO se
                  mantienen intactos.
                </span>
                <div className="toolbar" style={{ gap: 8 }}>
                  <button
                    type="button"
                    className="btn-clean-record"
                    disabled={deletingDocs}
                    onClick={() => void handleConfirmDeleteDocs(confirmDeleteIds)}
                  >
                    <span>Sí, eliminar</span>
                  </button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setConfirmDeleteIds(null)}
                  >
                    Cancelar
                  </Button>
                </div>
              </div>
            )}
          </div>

          <div className="table-wrap" style={{ marginTop: 12 }}>
            <table className="pro-list-table">
              <thead>
                <tr>
                  <th style={{ width: 42 }}>
                    <input
                      type="checkbox"
                      aria-label="Seleccionar todos los documentos cargados"
                      checked={
                        filteredDocs.length > 0 && selectedDocIds.size === filteredDocs.length
                      }
                      onChange={toggleAllDocs}
                    />
                  </th>
                  <th>Documento</th>
                  <th>Fecha de carga</th>
                  <th>Formato</th>
                  <th className="text-right">Peso original</th>
                  <th>SHA-256</th>
                  <th>Acción</th>
                </tr>
              </thead>
              <tbody>
                {filteredDocs.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="empty-cell">
                      No hay documentos cargados en el historial.
                    </td>
                  </tr>
                ) : (
                  filteredDocs.map((doc) => (
                    <tr key={doc.document_id}>
                      <td>
                        <input
                          type="checkbox"
                          checked={selectedDocIds.has(doc.document_id)}
                          aria-label={`Seleccionar ${doc.filename}`}
                          onChange={() => toggleOneDoc(doc.document_id)}
                        />
                      </td>
                      <td>
                        <span style={{ fontWeight: 600 }}>{doc.filename}</span>
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {doc.registered_at ? formatDateTime(doc.registered_at) : "—"}
                      </td>
                      <td>
                        <Badge tone="neutral">{doc.detected_format.toUpperCase()}</Badge>
                      </td>
                      <td className="text-right mono">{formatBytes(doc.original_size)}</td>
                      <td className="mono" style={{ fontSize: 12 }} title={doc.sha256_original}>
                        {shortHash(doc.sha256_original)}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-clean-record"
                          disabled={deletingDocs}
                          onClick={() => setConfirmDeleteIds([doc.document_id])}
                        >
                          <span>Eliminar</span>
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}
