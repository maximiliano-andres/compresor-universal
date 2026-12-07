import type { DashboardSummary } from "../types/api";
import { formatBytes, formatDateTime, statusLabel } from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ComparisonBar } from "../components/ui/ComparisonBar";
import { IconCompress, IconRefresh } from "../components/ui/Icons";
import { KpiCard } from "../components/ui/KpiCard";

interface DashboardViewProps {
  summary: DashboardSummary | null;
  loading: boolean;
  onRefresh: () => void;
  onGoToCompressor: () => void;
}

export function DashboardView({
  summary,
  loading,
  onRefresh,
  onGoToCompressor,
}: DashboardViewProps) {
  const totalJobs = summary?.total_processed_jobs ?? 0;
  const okOps = summary?.successful_operations ?? 0;
  const failOps = summary?.failed_operations ?? 0;
  const successRate = totalJobs > 0 ? Math.round((okOps / totalJobs) * 100) : 100;
  const pct = summary?.average_reduction_pct ?? 0;

  // Anillo SVG ligero basado en el porcentaje real de reducción
  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (Math.min(100, pct) / 100) * circumference;

  return (
    <>
      <div className="toolbar" style={{ justifyContent: "space-between" }}>
        <div className="alert alert-info" style={{ flex: 1, minWidth: 260 }}>
          <span>
            <strong>Protección documental activa:</strong> Todos los archivos se procesan
            localmente. Los originales nunca se sobrescriben ni eliminan.
          </span>
        </div>
        <div className="toolbar">
          <Button variant="secondary" onClick={onRefresh} disabled={loading}>
            <IconRefresh />
            <span>{loading ? "Actualizando..." : "Actualizar"}</span>
          </Button>
          <Button variant="primary" onClick={onGoToCompressor}>
            <IconCompress />
            <span>Comprimir documentos</span>
          </Button>
        </div>
      </div>

      <section className="kpi-grid" aria-label="Indicadores principales">
        <KpiCard
          label="Documentos registrados"
          value={summary?.total_documents_registered ?? 0}
          meta={`${totalJobs} tareas procesadas`}
        />
        <KpiCard
          label="Espacio total ahorrado"
          value={formatBytes(summary?.saved_bytes ?? 0)}
          meta={`${summary?.saved_gb ?? 0} GB acumulados`}
          highlight
        />
        <KpiCard
          label="Reducción promedio"
          value={`${pct}%`}
          meta="Calculado sobre resultados reales"
        />
        <KpiCard
          label="Procesamientos exitosos"
          value={okOps}
          tone="success"
          meta={`Tasa de éxito: ${totalJobs > 0 ? `${successRate}%` : "Sin datos"}`}
        />
        <KpiCard
          label="Procesamientos fallidos"
          value={failOps}
          tone={failOps > 0 ? "error" : "default"}
          meta="Originales protegidos ante fallos"
        />
      </section>

      <section className="dashboard-split">
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Comparativa de Almacenamiento Real</h2>
              <p className="panel-subtitle">
                Volumen original frente a volumen final validado
              </p>
            </div>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 20, flexWrap: "wrap" }}>
              <svg width="96" height="96" viewBox="0 0 96 96" aria-label={`Reducción promedio ${pct}%`}>
                <circle
                  cx="48"
                  cy="48"
                  r={radius}
                  fill="none"
                  stroke="#e2e8f0"
                  strokeWidth="8"
                />
                <circle
                  cx="48"
                  cy="48"
                  r={radius}
                  fill="none"
                  stroke="#2563eb"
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
                  fill="#0f172a"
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
              <h2 className="panel-title">Actividad Reciente</h2>
              <p className="panel-subtitle">Últimos eventos registrados en auditoría</p>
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
                      Aún no hay operaciones registradas. Carga documentos en el Compresor para
                      comenzar.
                    </td>
                  </tr>
                ) : (
                  summary.recent_activity.slice(0, 8).map((item) => (
                    <tr key={item.operation_id}>
                      <td className="mono" style={{ fontSize: 12 }}>
                        {formatDateTime(item.timestamp_utc)}
                      </td>
                      <td>{item.action}</td>
                      <td>
                        <span className="mono">{item.detected_format ?? "—"}</span>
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
