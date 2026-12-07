import { useRef, useState, type DragEvent } from "react";
import type { DashboardSummary } from "../types/api";
import { formatBytes, formatDateTime, statusLabel } from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ComparisonBar } from "../components/ui/ComparisonBar";
import { IconCompress, IconRefresh, IconShield } from "../components/ui/Icons";
import { KpiCard } from "../components/ui/KpiCard";

interface DashboardViewProps {
  summary: DashboardSummary | null;
  loading: boolean;
  onRefresh: () => void;
  onQuickUpload: (files: FileList) => Promise<void>;
  onGoToCompressor: () => void;
  onGoToDocs: () => void;
}

export function DashboardView({
  summary,
  loading,
  onRefresh,
  onQuickUpload,
  onGoToCompressor,
  onGoToDocs,
}: DashboardViewProps) {
  const [dragActive, setDragActive] = useState(false);
  const [quickUploading, setQuickUploading] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const totalJobs = summary?.total_processed_jobs ?? 0;
  const okOps = summary?.successful_operations ?? 0;
  const failOps = summary?.failed_operations ?? 0;
  const successRate = totalJobs > 0 ? Math.round((okOps / totalJobs) * 100) : 100;
  const pct = summary?.average_reduction_pct ?? 0;

  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (Math.min(100, pct) / 100) * circumference;

  const handleQuickFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setQuickUploading(true);
    try {
      await onQuickUpload(fileList);
    } finally {
      setQuickUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    void handleQuickFiles(event.dataTransfer.files);
  };

  return (
    <>
      {/* Banda de Controles de Seguridad Fintech */}
      <section className="trust-strip" aria-label="Controles de seguridad activos">
        <div className="trust-item">
          <IconShield style={{ color: "var(--color-success)", flexShrink: 0 }} />
          <div>
            <div className="trust-item-title">Originales intocables</div>
            <div className="trust-item-sub">Aislamiento en originals/</div>
          </div>
        </div>
        <div className="trust-item">
          <IconShield style={{ color: "var(--color-success)", flexShrink: 0 }} />
          <div>
            <div className="trust-item-title">Verificación SHA-256</div>
            <div className="trust-item-sub">Integridad estructural y semántica</div>
          </div>
        </div>
        <div className="trust-item">
          <IconShield style={{ color: "var(--color-success)", flexShrink: 0 }} />
          <div>
            <div className="trust-item-title">Ejecución 100% local</div>
            <div className="trust-item-sub">Cero envíos a servidores externos</div>
          </div>
        </div>
        <div className="trust-item">
          <IconShield style={{ color: "var(--color-success)", flexShrink: 0 }} />
          <div>
            <div className="trust-item-title">Auditoría inmutable</div>
            <div className="trust-item-sub">Trazabilidad y logs en data/logs/</div>
          </div>
        </div>
      </section>

      {/* Dropzone de inicio rápido (Ley de Fitts: 0 clics de navegación) */}
      <section
        className={`quick-dropzone ${dragActive ? "dragover" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
        aria-label="Inicio rápido de compresión"
      >
        <div>
          <h2 className="panel-title">Inicio rápido: arrastra tus documentos aquí</h2>
          <p className="panel-subtitle">
            Detecta formatos reales por Magic Bytes y te lleva directo al flujo de compresión y
            descarga en ZIP.
          </p>
        </div>
        <div className="toolbar">
          <Button
            variant="primary"
            className="btn-lg"
            disabled={quickUploading}
            onClick={() => fileInputRef.current?.click()}
          >
            <IconCompress />
            <span>{quickUploading ? "Analizando..." : "Cargar y optimizar"}</span>
          </Button>
          <Button variant="secondary" onClick={onGoToCompressor}>
            Abrir Compresor
          </Button>
          <Button variant="ghost" onClick={onGoToDocs}>
            Guía y Logs
          </Button>
          <Button variant="ghost" onClick={onRefresh} disabled={loading} aria-label="Actualizar">
            <IconRefresh />
          </Button>
        </div>
        <input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          onChange={(e) => void handleQuickFiles(e.target.files)}
        />
      </section>

      <section className="kpi-grid" aria-label="Indicadores principales">
        <KpiCard
          label="Documentos registrados"
          value={summary?.total_documents_registered ?? 0}
          meta={`${totalJobs} operaciones ejecutadas`}
        />
        <KpiCard
          label="Espacio total ahorrado"
          value={formatBytes(summary?.saved_bytes ?? 0)}
          meta={`${summary?.saved_gb ?? 0} GB recuperados`}
          highlight
        />
        <KpiCard
          label="Reducción promedio"
          value={`${pct}%`}
          meta="Sobre resultados validados"
        />
        <KpiCard
          label="Operaciones exitosas"
          value={okOps}
          tone="success"
          meta={`Tasa de verificación: ${totalJobs > 0 ? `${successRate}%` : "Sin datos"}`}
        />
        <KpiCard
          label="Operaciones fallidas"
          value={failOps}
          tone={failOps > 0 ? "error" : "default"}
          meta="Originales preservados"
        />
      </section>

      <section className="dashboard-split">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Balance de Almacenamiento Verificado</h2>
              <p className="panel-subtitle">
                Volumen original frente a volumen final validado
              </p>
            </div>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 20, flexWrap: "wrap" }}>
              <svg
                width="96"
                height="96"
                viewBox="0 0 96 96"
                aria-label={`Reducción promedio ${pct}%`}
              >
                <circle cx="48" cy="48" r={radius} fill="none" stroke="#e2e8f0" strokeWidth="8" />
                <circle
                  cx="48"
                  cy="48"
                  r={radius}
                  fill="none"
                  stroke="#1d4ed8"
                  strokeWidth="8"
                  strokeLinecap="round"
                  strokeDasharray={circumference}
                  strokeDashoffset={strokeDashoffset}
                  transform="rotate(-90 48 48)"
                />
                <text
                  x="48"
                  y="52"
                  textAnchor="middle"
                  fontSize="16"
                  fontWeight="700"
                  fill="#0b1324"
                >
                  {pct}%
                </text>
              </svg>
              <div style={{ flex: 1, minWidth: 200 }}>
                <ComparisonBar
                  originalBytes={summary?.original_bytes ?? 0}
                  finalBytes={summary?.final_bytes ?? 0}
                  labelOriginal={`Original (${summary?.original_gb ?? 0} GB)`}
                  labelFinal={`Optimizado (${summary?.final_gb ?? 0} GB)`}
                />
              </div>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Registro Reciente de Operaciones (Ledger)</h2>
              <p className="panel-subtitle">Últimos eventos verificables en auditoría</p>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Fecha</th>
                  <th>Acción</th>
                  <th>Formato</th>
                  <th>Estado</th>
                </tr>
              </thead>
              <tbody>
                {!summary || summary.recent_activity.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="empty-cell">
                      Sin movimientos registrados. Arrastra documentos arriba para iniciar.
                    </td>
                  </tr>
                ) : (
                  summary.recent_activity.slice(0, 8).map((item) => (
                    <tr key={item.operation_id}>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {formatDateTime(item.timestamp_utc)}
                      </td>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {item.action}
                      </td>
                      <td>
                        <span className="mono" style={{ textTransform: "uppercase", fontSize: 12 }}>
                          {item.detected_format ?? "—"}
                        </span>
                      </td>
                      <td>
                        <Badge tone={toneForStatus(item.outcome)}>
                          {statusLabel(item.outcome)}
                        </Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </>
  );
}
