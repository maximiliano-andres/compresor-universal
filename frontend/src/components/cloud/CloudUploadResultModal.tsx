import type { CloudUploadResult } from "../../types/api";
import { useAccessibleDialog } from "../../hooks/useAccessibleDialog";
import { formatBytes } from "../../utils/format";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";

export interface CloudUploadFailureDetail {
  label: string;
  error: string;
}

export interface CloudUploadOutcome {
  providerLabel: string;
  mode: "single" | "files" | "zip" | "auto_sync";
  uploaded: CloudUploadResult[];
  errors: CloudUploadFailureDetail[];
}

interface CloudUploadResultModalProps {
  outcome: CloudUploadOutcome | null;
  onClose: () => void;
}

function StatusGlyph({ kind }: { kind: "success" | "partial" | "error" }) {
  if (kind === "success") {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
        <circle cx="12" cy="12" r="10" />
        <path d="M8 12.5l2.5 2.5 5.5-5.5" />
      </svg>
    );
  }
  if (kind === "partial") {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
        <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
        <line x1="12" y1="9" x2="12" y2="13" />
        <line x1="12" y1="17" x2="12.01" y2="17" />
      </svg>
    );
  }
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
      <circle cx="12" cy="12" r="10" />
      <line x1="15" y1="9" x2="9" y2="15" />
      <line x1="9" y1="9" x2="15" y2="15" />
    </svg>
  );
}

export function CloudUploadResultModal({ outcome, onClose }: CloudUploadResultModalProps) {
  const dialogRef = useAccessibleDialog(outcome !== null, onClose);
  if (!outcome) return null;

  const okCount = outcome.uploaded.length;
  const errCount = outcome.errors.length;
  const dedupCount = outcome.uploaded.filter((u) => u.deduplicated).length;
  const totalBytes = outcome.uploaded.reduce((acc, u) => acc + (u.uploaded_bytes || 0), 0);
  const firstLink = outcome.uploaded.find((u) => u.web_url)?.web_url ?? null;

  const statusKind: "success" | "partial" | "error" =
    okCount > 0 && errCount === 0
      ? "success"
      : okCount > 0 && errCount > 0
        ? "partial"
        : "error";

  const title =
    statusKind === "success"
      ? outcome.mode === "zip"
        ? `Paquete ZIP guardado en ${outcome.providerLabel}`
        : `Subida exitosa a ${outcome.providerLabel}`
      : statusKind === "partial"
        ? `Subida completada con observaciones en ${outcome.providerLabel}`
        : `No se pudo subir a ${outcome.providerLabel}`;

  const subtitle =
    statusKind === "success"
      ? `${okCount} archivo${okCount === 1 ? "" : "s"} respaldado${okCount === 1 ? "" : "s"} correctamente` +
        (totalBytes > 0 ? ` (${formatBytes(totalBytes)})` : "") +
        (dedupCount > 0 ? ` · ${dedupCount} ya existía(n) sin duplicar` : "")
      : statusKind === "partial"
        ? `${okCount} archivo(s) se guardaron correctamente, pero ${errCount} presentaron error.`
        : `La transferencia falló (${errCount} error${errCount === 1 ? "" : "es"}). Tus documentos locales siguen intactos y disponibles para descarga.`;

  return (
    <div
      className="cloud-result-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div ref={dialogRef} tabIndex={-1} className="cloud-result-card">
        <div className="cloud-result-head">
          <div className="cloud-result-head-left">
            <div className={`cloud-result-icon ${statusKind}`} aria-hidden="true">
              <StatusGlyph kind={statusKind} />
            </div>
            <div>
              <h3 className="cloud-result-title">{title}</h3>
              <p className="cloud-result-subtitle">{subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            className="post-comp-close"
            onClick={onClose}
            aria-label="Cerrar aviso"
          >
            ✕
          </button>
        </div>

        {/* Detalles de archivos subidos exitosamente */}
        {okCount > 0 && (
          <div className="cloud-result-section">
            <div className="cloud-result-section-label">
              <span>Documentos guardados en {outcome.providerLabel}</span>
              <Badge tone="success">{okCount} OK</Badge>
            </div>
            <div className="cloud-result-list">
              {outcome.uploaded.map((item, idx) => (
                <div key={`${item.remote_id}-${idx}`} className="cloud-result-row ok">
                  <div className="cloud-result-row-main">
                    <span className="cloud-result-filename" title={item.filename}>
                      {item.filename}
                    </span>
                    <span className="cloud-result-meta mono" title={item.remote_path}>
                      {item.remote_path} · {formatBytes(item.uploaded_bytes)}
                      {item.duration_ms > 0 ? ` · ${Math.round(item.duration_ms)} ms` : ""}
                    </span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                    {item.deduplicated && <Badge tone="info">Sin duplicar</Badge>}
                    {item.web_url && (
                      <a
                        href={item.web_url}
                        target="_blank"
                        rel="noreferrer"
                        className="btn btn-secondary btn-sm"
                      >
                        Abrir ↗
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Detalles de errores si existieron */}
        {errCount > 0 && (
          <div className="cloud-result-section">
            <div className="cloud-result-section-label">
              <span>Detalle del fallo</span>
              <Badge tone="error">
                {errCount} error{errCount === 1 ? "" : "es"}
              </Badge>
            </div>
            <div className="cloud-result-list">
              {outcome.errors.map((err, idx) => (
                <div key={`${err.label}-${idx}`} className="cloud-result-row err">
                  <div className="cloud-result-row-main">
                    <span className="cloud-result-filename">{err.label}</span>
                    <span className="cloud-result-error-text">{err.error}</span>
                  </div>
                </div>
              ))}
            </div>
            <p className="cloud-result-tip">
              Sugerencia: verifica tu conexión a internet o reconecta tu cuenta de{" "}
              <strong>{outcome.providerLabel}</strong> desde Ajustes si el permiso venció.
            </p>
          </div>
        )}

        <div className="cloud-result-footer">
          {firstLink ? (
            <a
              href={firstLink}
              target="_blank"
              rel="noreferrer"
              className="btn btn-secondary"
            >
              Ver en {outcome.providerLabel} ↗
            </a>
          ) : (
            <span />
          )}
          <Button variant="primary" onClick={onClose}>
            Entendido
          </Button>
        </div>
      </div>
    </div>
  );
}
