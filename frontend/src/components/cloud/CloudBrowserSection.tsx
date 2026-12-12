import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { apiClient } from "../../api/client";
import type {
  CloudBrowseResult,
  CloudProviderStatus,
  CloudQuotaInfo,
  CloudRemoteItem,
  RegisteredDocument,
} from "../../types/api";
import { formatBytes, formatDateTime } from "../../utils/format";
import type { UiMode } from "../layout/Sidebar";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { IconRefresh } from "../ui/Icons";

interface CloudBrowserSectionProps {
  actor: string;
  uiMode?: UiMode;
  onDocumentImported?: (doc: RegisteredDocument) => void;
}

interface Crumb {
  id: string | null;
  name: string;
}

type FilterKind = "all" | "folders" | "pdf" | "images" | "office" | "other";

function classifyItem(item: CloudRemoteItem): {
  kind: Exclude<FilterKind, "all">;
  tileClass: string;
  badgeText: string;
} {
  if (item.is_folder) {
    return { kind: "folders", tileClass: "folder", badgeText: "DIR" };
  }
  const mime = item.mime_type.toLowerCase();
  const ext = item.name.toLowerCase().split(".").pop() ?? "";
  if (mime.includes("pdf") || ext === "pdf") {
    return { kind: "pdf", tileClass: "pdf", badgeText: "PDF" };
  }
  if (
    mime.startsWith("image/") ||
    ["png", "jpg", "jpeg", "webp", "gif", "tiff", "bmp", "svg"].includes(ext)
  ) {
    return { kind: "images", tileClass: "image", badgeText: ext.toUpperCase().slice(0, 4) || "IMG" };
  }
  if (
    mime.includes("spreadsheet") ||
    mime.includes("excel") ||
    ["xlsx", "xls", "xlsm", "csv", "ods"].includes(ext)
  ) {
    return { kind: "office", tileClass: "excel", badgeText: "XLS" };
  }
  if (
    mime.includes("word") ||
    mime.includes("document") ||
    mime.includes("presentation") ||
    ["docx", "doc", "pptx", "ppt", "odt"].includes(ext)
  ) {
    return { kind: "office", tileClass: "word", badgeText: ext === "pptx" ? "PPT" : "DOC" };
  }
  if (["zip", "rar", "7z", "tar", "gz", "zst"].includes(ext)) {
    return { kind: "other", tileClass: "archive", badgeText: "ZIP" };
  }
  return {
    kind: "other",
    tileClass: "other",
    badgeText: ext ? ext.toUpperCase().slice(0, 4) : "FILE",
  };
}

function FolderGlyph() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M3 6.5A2.5 2.5 0 0 1 5.5 4h4.2l2 2.2H18.5A2.5 2.5 0 0 1 21 8.7v8.8a2.5 2.5 0 0 1-2.5 2.5h-13A2.5 2.5 0 0 1 3 17.5V6.5Z"
        fill="currentColor"
        fillOpacity="0.2"
        stroke="currentColor"
        strokeWidth="1.8"
      />
    </svg>
  );
}

export function CloudBrowserSection({
  actor,
  uiMode = "simple",
  onDocumentImported,
}: CloudBrowserSectionProps) {
  const [provider, setProvider] = useState<"gdrive" | "onedrive">("gdrive");
  const [crumbs, setCrumbs] = useState<Crumb[]>([{ id: null, name: "Mi unidad" }]);
  const [searchInput, setSearchInput] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [filterKind, setFilterKind] = useState<FilterKind>("all");
  const [viewMode, setViewMode] = useState<"grid" | "list">(() => {
    try {
      const saved = window.localStorage.getItem("compresor_cloud_view_mode_v1");
      return saved === "list" ? "list" : "grid";
    } catch {
      return "grid";
    }
  });

  const handleChangeViewMode = (mode: "grid" | "list") => {
    setViewMode(mode);
    try {
      window.localStorage.setItem("compresor_cloud_view_mode_v1", mode);
    } catch {
      // ignore storage errors
    }
  };

  const [data, setData] = useState<CloudBrowseResult | null>(null);
  const [providerStatus, setProviderStatus] = useState<CloudProviderStatus | null>(null);
  const [quota, setQuota] = useState<CloudQuotaInfo | null>(null);
  const [loading, setLoading] = useState(false);
  const [importingId, setImportingId] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const currentFolderId = crumbs[crumbs.length - 1]?.id ?? null;

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [browseRes, statuses, quotas] = await Promise.all([
        apiClient.browseCloudProvider(
          provider,
          activeSearch ? undefined : (currentFolderId ?? undefined),
          activeSearch || undefined,
          actor,
        ),
        apiClient.getCloudProviders(actor).catch(() => [] as CloudProviderStatus[]),
        apiClient.getCloudQuotas(actor).catch(() => [] as CloudQuotaInfo[]),
      ]);
      setData(browseRes);
      setProviderStatus(statuses.find((s) => s.provider_id === provider) ?? null);
      setQuota(quotas.find((q) => q.provider_id === provider) ?? null);
    } catch (err) {
      setData({
        provider_id: provider,
        accessible: false,
        folder_id: currentFolderId,
        folder_name: "",
        items: [],
        scope_note: "",
        error_message:
          err instanceof Error
            ? err.message
            : "No se puede acceder a las carpetas de Google Drive o OneDrive.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeSearch, actor, currentFolderId, provider]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const filteredItems = useMemo(() => {
    const items = data?.items ?? [];
    if (filterKind === "all") return items;
    return items.filter((it) => classifyItem(it).kind === filterKind);
  }, [data?.items, filterKind]);

  const counts = useMemo(() => {
    const items = data?.items ?? [];
    let folders = 0;
    let files = 0;
    for (const it of items) {
      if (it.is_folder) folders += 1;
      else files += 1;
    }
    return { total: items.length, folders, files };
  }, [data?.items]);

  const handleSwitchProvider = (next: "gdrive" | "onedrive") => {
    setProvider(next);
    setSearchInput("");
    setActiveSearch("");
    setFilterKind("all");
    setActionMessage(null);
    setActionError(null);
    setCrumbs([{ id: null, name: next === "gdrive" ? "Mi unidad" : "Mi OneDrive" }]);
  };

  const handleOpenFolder = (item: CloudRemoteItem) => {
    if (!item.is_folder) return;
    setActiveSearch("");
    setSearchInput("");
    setFilterKind("all");
    setCrumbs((prev) => [...prev, { id: item.id, name: item.name }]);
  };

  const handleJumpCrumb = (idx: number) => {
    setActiveSearch("");
    setCrumbs((prev) => prev.slice(0, idx + 1));
  };

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    setActiveSearch(searchInput.trim());
  };

  const handleReconnect = async () => {
    setActionError(null);
    try {
      const { auth_url } = await apiClient.getCloudAuthUrl(
        provider,
        actor.includes("@") ? actor : undefined,
        actor,
      );
      window.location.href = auth_url;
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "No se pudo iniciar la reconexión OAuth.",
      );
    }
  };

  const handleImport = async (item: CloudRemoteItem) => {
    setImportingId(item.id);
    setActionError(null);
    setActionMessage(null);
    try {
      const res = await apiClient.importCloudDocument(provider, item.id, actor);
      setActionMessage(`"${item.name}" importado localmente y listo para comprimir.`);
      if (onDocumentImported) {
        onDocumentImported(res.document);
      }
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : `No se pudo importar "${item.name}".`,
      );
    } finally {
      setImportingId(null);
    }
  };

  const providerTitle = provider === "gdrive" ? "Google Drive" : "Microsoft OneDrive";

  return (
    <section className="panel" aria-label="Explorador de carpetas y documentos en la nube">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Explorador de Documentos en la Nube</h2>
          <p className="panel-subtitle">
            Navega tus carpetas, filtra por tipo de archivo e importa documentos en 1 clic para
            comprimirlos localmente sin alterar tu nube.
          </p>
        </div>
        <div className="toolbar" style={{ gap: 10 }}>
          <div className="cloud-segmented" role="group" aria-label="Seleccionar nube a explorar">
            <button
              type="button"
              className={`cloud-seg-btn ${provider === "gdrive" ? "active" : ""}`}
              onClick={() => handleSwitchProvider("gdrive")}
            >
              Google Drive
            </button>
            <button
              type="button"
              className={`cloud-seg-btn ${provider === "onedrive" ? "active" : ""}`}
              onClick={() => handleSwitchProvider("onedrive")}
            >
              OneDrive
            </button>
          </div>
          <Button variant="secondary" size="sm" disabled={loading} onClick={() => void loadAll()}>
            <IconRefresh />
            <span>{loading ? "Cargando..." : "Actualizar"}</span>
          </Button>
        </div>
      </div>

      <div className="panel-body" style={{ display: "grid", gap: 16 }}>
        {/* Banda superior de estado de cuenta + cuota en la nube */}
        <div className="cloud-summary-strip">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <Badge tone={data?.accessible ? "success" : "warning"}>
              {data?.accessible ? `${providerTitle} conectado` : `${providerTitle} sin acceso`}
            </Badge>
            {providerStatus?.account_label && (
              <span style={{ fontSize: 13, fontWeight: 600, color: "#0f172a" }}>
                {providerStatus.account_label}
              </span>
            )}
            {data?.accessible && (
              <span style={{ fontSize: 12, color: "#64748b" }}>
                · {counts.folders} carpeta{counts.folders === 1 ? "" : "s"} · {counts.files}{" "}
                documento{counts.files === 1 ? "" : "s"}
              </span>
            )}
          </div>

          {quota?.available && (
            <div className="cloud-quota-mini">
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  fontSize: 11.5,
                  color: "#475569",
                }}
              >
                <span>
                  Cuota: <strong>{formatBytes(quota.used_bytes)}</strong> /{" "}
                  {formatBytes(quota.total_bytes)}
                </span>
                <span className="mono">{quota.used_pct}%</span>
              </div>
              <div className="progress-track" style={{ height: 6 }}>
                <div
                  className="progress-fill"
                  style={{
                    width: `${Math.min(100, quota.used_pct)}%`,
                    background: quota.used_pct >= 90 ? "var(--color-error)" : undefined,
                  }}
                />
              </div>
            </div>
          )}
        </div>

        {actionError && (
          <div className="alert alert-error" role="alert">
            {actionError}
          </div>
        )}
        {actionMessage && (
          <div className="alert alert-info" role="status">
            {actionMessage}
          </div>
        )}

        {/* Breadcrumbs + Buscador */}
        <div className="cloud-toolbar-row">
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            {activeSearch ? (
              <span style={{ fontSize: 13 }}>
                Resultados para <strong>“{activeSearch}”</strong>{" "}
                <button
                  type="button"
                  onClick={() => {
                    setActiveSearch("");
                    setSearchInput("");
                  }}
                  style={{
                    border: "none",
                    background: "none",
                    color: "var(--color-primary)",
                    cursor: "pointer",
                    fontSize: 12,
                    fontWeight: 600,
                  }}
                >
                  (Limpiar)
                </button>
              </span>
            ) : (
              crumbs.map((c, idx) => (
                <span key={`${c.id ?? "root"}-${idx}`} style={{ display: "inline-flex", gap: 6 }}>
                  {idx > 0 && <span style={{ color: "var(--color-text-muted)" }}>/</span>}
                  <button
                    type="button"
                    onClick={() => handleJumpCrumb(idx)}
                    style={{
                      border: "none",
                      background: "none",
                      padding: 0,
                      cursor: "pointer",
                      fontSize: 13.5,
                      fontWeight: idx === crumbs.length - 1 ? 700 : 500,
                      color:
                        idx === crumbs.length - 1
                          ? "var(--color-text)"
                          : "var(--color-primary)",
                    }}
                  >
                    {c.name}
                  </button>
                </span>
              ))
            )}
            {crumbs.length > 1 && !activeSearch && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => handleJumpCrumb(crumbs.length - 2)}
              >
                ← Volver
              </Button>
            )}
          </div>

          <form
            onSubmit={handleSearchSubmit}
            style={{ display: "flex", alignItems: "center", gap: 6 }}
          >
            <input
              type="search"
              className="input"
              style={{ width: 240 }}
              placeholder={`Buscar en ${providerTitle}...`}
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              aria-label={`Buscar documentos en ${providerTitle}`}
            />
            <Button type="submit" variant="secondary" size="sm" disabled={loading}>
              Buscar
            </Button>
          </form>
        </div>

        {/* Filtros rápidos + Selector Cuadrícula / Lista */}
        {data?.accessible && counts.total > 0 && (
          <div className="cloud-toolbar-row">
            <div className="cloud-filter-pills" role="group" aria-label="Filtrar por tipo">
              {(
                [
                  ["all", "Todos"],
                  ["folders", "Carpetas"],
                  ["pdf", "PDF"],
                  ["images", "Imágenes"],
                  ["office", "Office / Excel"],
                  ["other", "ZIP / Otros"],
                ] as Array<[FilterKind, string]>
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`cloud-pill ${filterKind === key ? "active" : ""}`}
                  onClick={() => setFilterKind(key)}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="cloud-segmented" role="group" aria-label="Modo de vista">
              <button
                type="button"
                className={`cloud-seg-btn ${viewMode === "grid" ? "active" : ""}`}
                onClick={() => handleChangeViewMode("grid")}
              >
                Tarjetas
              </button>
              <button
                type="button"
                className={`cloud-seg-btn ${viewMode === "list" ? "active" : ""}`}
                onClick={() => handleChangeViewMode("list")}
              >
                Lista
              </button>
            </div>
          </div>
        )}

        {/* Contenido principal */}
        {data && !data.accessible ? (
          <div
            className="alert alert-warning"
            role="alert"
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 12,
            }}
          >
            <div style={{ display: "grid", gap: 4 }}>
              <strong>No se puede acceder a las carpetas de {providerTitle}</strong>
              <span>
                {uiMode === "simple" && providerStatus?.configured === false
                  ? `${providerTitle} todavía no está habilitado en este equipo.`
                  : data.error_message ||
                    `No se pudo obtener el listado de carpetas de ${providerTitle}.`}
              </span>
            </div>
            {providerStatus?.configured !== false && (
              <Button variant="primary" size="sm" onClick={() => void handleReconnect()}>
                Conectar / Autorizar {providerTitle}
              </Button>
            )}
          </div>
        ) : loading && !data ? (
          <div style={{ padding: 28, textAlign: "center", color: "var(--color-text-muted)" }}>
            Consultando carpetas en {providerTitle}...
          </div>
        ) : filteredItems.length === 0 ? (
          <div
            style={{
              padding: 28,
              textAlign: "center",
              borderRadius: "var(--radius-md)",
              border: "1px dashed var(--color-border)",
              color: "var(--color-text-muted)",
              fontSize: 13,
              display: "grid",
              gap: 10,
              justifyItems: "center",
            }}
          >
            <span>
              {activeSearch || filterKind !== "all"
                ? "No hay archivos que coincidan con este filtro o búsqueda."
                : `No se ven carpetas ni documentos aquí en ${providerTitle}.`}
            </span>
            {!activeSearch && filterKind === "all" && (
              <Button variant="secondary" size="sm" onClick={() => void handleReconnect()}>
                Actualizar permisos de lectura en {providerTitle}
              </Button>
            )}
          </div>
        ) : viewMode === "grid" ? (
          /* Vista de Tarjetas moderna */
          <div className="cloud-grid">
            {filteredItems.map((item) => {
              const meta = classifyItem(item);
              const isGoogleNative = item.mime_type.startsWith("application/vnd.google-apps.");
              return (
                <article
                  key={item.id}
                  className={`cloud-item-card ${item.is_folder ? "is-folder" : ""}`}
                  onClick={item.is_folder ? () => handleOpenFolder(item) : undefined}
                >
                  <div className="cloud-item-head">
                    <div className={`cloud-type-tile ${meta.tileClass}`} aria-hidden="true">
                      {item.is_folder ? <FolderGlyph /> : meta.badgeText}
                    </div>
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div className="cloud-item-name" title={item.name}>
                        {item.name}
                      </div>
                      <div className="cloud-item-meta">
                        <span>{item.is_folder ? "Carpeta" : formatBytes(item.size_bytes)}</span>
                        {item.modified_at && <span>· {formatDateTime(item.modified_at)}</span>}
                      </div>
                    </div>
                  </div>

                  <div
                    className="cloud-item-footer"
                    onClick={(e) => e.stopPropagation()}
                  >
                    {item.is_folder ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => handleOpenFolder(item)}
                      >
                        Abrir carpeta →
                      </Button>
                    ) : isGoogleNative ? (
                      <Badge tone="neutral">Google Doc</Badge>
                    ) : (
                      <Button
                        variant="primary"
                        size="sm"
                        disabled={importingId === item.id}
                        onClick={() => void handleImport(item)}
                      >
                        {importingId === item.id ? "Importando..." : "Importar y comprimir"}
                      </Button>
                    )}

                    {item.web_url && (
                      <a
                        href={item.web_url}
                        target="_blank"
                        rel="noreferrer"
                        className="btn btn-ghost btn-sm"
                        title="Abrir en nueva pestaña"
                      >
                        Abrir ↗
                      </a>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        ) : (
          /* Vista de Lista empresarial */
          <div className="table-wrap">
            <table className="pro-list-table">
              <thead>
                <tr>
                  <th>Nombre del documento</th>
                  <th>Tipo</th>
                  <th className="text-right">Tamaño</th>
                  <th>Fecha de modificación</th>
                  <th style={{ width: 170, textAlign: "center" }}>Acción</th>
                  <th style={{ width: 96, textAlign: "center" }}>En la nube</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => {
                  const meta = classifyItem(item);
                  const isGoogleNative = item.mime_type.startsWith(
                    "application/vnd.google-apps.",
                  );
                  return (
                    <tr key={item.id}>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <span
                            className={`cloud-type-tile ${meta.tileClass}`}
                            style={{ width: 30, height: 30, fontSize: 10, borderRadius: 8 }}
                            aria-hidden="true"
                          >
                            {item.is_folder ? <FolderGlyph /> : meta.badgeText}
                          </span>
                          {item.is_folder ? (
                            <button
                              type="button"
                              onClick={() => handleOpenFolder(item)}
                              style={{
                                border: "none",
                                background: "none",
                                padding: 0,
                                cursor: "pointer",
                                fontWeight: 600,
                                color: "var(--color-primary)",
                              }}
                            >
                              {item.name}
                            </button>
                          ) : (
                            <span style={{ fontWeight: 500 }}>{item.name}</span>
                          )}
                        </div>
                      </td>
                      <td>
                        <Badge tone={item.is_folder ? "info" : "neutral"}>
                          {item.is_folder ? "Carpeta" : meta.badgeText}
                        </Badge>
                      </td>
                      <td className="text-right mono">
                        {item.is_folder ? "—" : formatBytes(item.size_bytes)}
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {item.modified_at ? formatDateTime(item.modified_at) : "—"}
                      </td>
                      <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                        {item.is_folder ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => handleOpenFolder(item)}
                          >
                            Abrir carpeta
                          </Button>
                        ) : isGoogleNative ? (
                          <Badge tone="neutral">Google Doc</Badge>
                        ) : (
                          <Button
                            variant="primary"
                            size="sm"
                            disabled={importingId === item.id}
                            onClick={() => void handleImport(item)}
                          >
                            {importingId === item.id
                              ? "Importando..."
                              : "Importar y comprimir"}
                          </Button>
                        )}
                      </td>
                      <td style={{ textAlign: "center", whiteSpace: "nowrap" }}>
                        {item.web_url ? (
                          <a
                            href={item.web_url}
                            target="_blank"
                            rel="noreferrer"
                            className="btn btn-ghost btn-sm"
                          >
                            Abrir ↗
                          </a>
                        ) : (
                          <span style={{ color: "var(--color-border-strong)" }}>—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {data?.scope_note && (
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 8,
            }}
          >
            <p className="panel-subtitle" style={{ margin: 0, fontSize: 12 }}>
              🔒{" "}
              {uiMode === "simple"
                ? "Solo leemos tus carpetas para mostrártelas; nunca borramos ni modificamos tus archivos en la nube."
                : data.scope_note}
            </p>
            {providerStatus?.configured !== false && (
              <Button variant="ghost" size="sm" onClick={() => void handleReconnect()}>
                Actualizar permisos de {providerTitle}
              </Button>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
