import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { apiClient } from "../api/client";
import type { DashboardSummary, StorageStats, User2FAStatus } from "../types/api";
import { formatBytes, formatDateTime, statusLabel } from "../utils/format";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { ComparisonBar } from "../components/ui/ComparisonBar";
import { IconCompress, IconRefresh, IconShield } from "../components/ui/Icons";
import { KpiCard } from "../components/ui/KpiCard";
import { Modal } from "../components/ui/Modal";

interface DashboardViewProps {
  summary: DashboardSummary | null;
  userEmail?: string | null;
  loading: boolean;
  onRefresh: () => void;
  onQuickUpload: (files: FileList) => Promise<void>;
  onGoToCompressor: () => void;
  onGoToDocs: () => void;
  on2FAStatusChanged?: (status: User2FAStatus) => void;
}

export function DashboardView({
  summary,
  userEmail = null,
  loading,
  onRefresh,
  onQuickUpload,
  onGoToCompressor,
  onGoToDocs,
  on2FAStatusChanged,
}: DashboardViewProps) {
  const [dragActive, setDragActive] = useState(false);
  const [quickUploading, setQuickUploading] = useState(false);
  const [mfaStatus, setMfaStatus] = useState<User2FAStatus | null>(null);
  const [storageStats, setStorageStats] = useState<StorageStats | null>(null);
  const [confirmCleanupOpen, setConfirmCleanupOpen] = useState(false);
  const [cleaningSpace, setCleaningSpace] = useState(false);
  const [cleanupFeedback, setCleanupFeedback] = useState<string | null>(null);
  const [mfaBusy, setMfaBusy] = useState(false);
  const [mfaFeedback, setMfaFeedback] = useState<string | null>(null);
  const [mfaError, setMfaError] = useState<string | null>(null);
  const [generatedCodes, setGeneratedCodes] = useState<string[] | null>(null);
  const [copiedCodes, setCopiedCodes] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const load2FAStatus = useCallback(async () => {
    try {
      const st = await apiClient.get2FAStatus(userEmail || undefined);
      setMfaStatus(st);
    } catch {
      setMfaStatus(null);
    }
  }, [userEmail]);

  useEffect(() => {
    void load2FAStatus();
    void apiClient.getStorageStats().then(setStorageStats).catch(() => setStorageStats(null));
  }, [load2FAStatus]);

  const handleQuickCleanup = async () => {
    setCleaningSpace(true);
    setConfirmCleanupOpen(false);
    try {
      const res = await apiClient.cleanupStorage("staging", userEmail ?? "local_user");
      setStorageStats(res.stats);
      setCleanupFeedback(
        res.removed_files > 0
          ? `Listo: se liberaron ${formatBytes(res.freed_bytes)} de archivos temporales.`
          : "No había archivos temporales acumulados.",
      );
    } catch {
      setCleanupFeedback("No se pudo limpiar el espacio temporal en este momento.");
    } finally {
      setCleaningSpace(false);
    }
  };

  const handleEnable2FA = async (regenerate = false) => {
    setMfaBusy(true);
    setMfaError(null);
    setMfaFeedback(null);
    try {
      const res = regenerate
        ? await apiClient.regenerate2FABackupCodes(userEmail || undefined)
        : await apiClient.enable2FA(userEmail || undefined);
      setMfaStatus(res.status);
      on2FAStatusChanged?.(res.status);
      setGeneratedCodes(res.backup_codes);
      setCopiedCodes(false);
      setMfaFeedback(
        regenerate
          ? `Se generaron y enviaron ${res.backup_codes.length} nuevos códigos de respaldo a ${res.status.email}.`
          : `Doble factor (2FA) activado. Enviamos un correo con tus ${res.backup_codes.length} códigos de respaldo a ${res.status.email}.`,
      );
    } catch (err) {
      setMfaError(err instanceof Error ? err.message : "No se pudo activar el doble factor (2FA).");
    } finally {
      setMfaBusy(false);
    }
  };

  const handleDisable2FA = async () => {
    setMfaBusy(true);
    setMfaError(null);
    setMfaFeedback(null);
    try {
      const res = await apiClient.disable2FA(userEmail || undefined);
      setMfaStatus(res.status);
      on2FAStatusChanged?.(res.status);
      setMfaFeedback("Doble factor de seguridad (2FA) desactivado para tu cuenta.");
    } catch (err) {
      setMfaError(
        err instanceof Error ? err.message : "No se pudo desactivar el doble factor (2FA).",
      );
    } finally {
      setMfaBusy(false);
    }
  };

  const handleCopyBackupCodes = async () => {
    if (!generatedCodes) return;
    try {
      await navigator.clipboard.writeText(generatedCodes.join("\n"));
      setCopiedCodes(true);
    } catch {
      setCopiedCodes(false);
    }
  };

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

      {/* Panel Ejecutivo de Estado de Doble Factor de Seguridad (2FA) */}
      <section className="panel" aria-label="Estado del doble factor de seguridad 2FA">
        <div className="panel-header">
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <div
              style={{
                width: 42,
                height: 42,
                borderRadius: 12,
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                background: mfaStatus?.enabled
                  ? "rgba(22, 163, 74, 0.12)"
                  : "rgba(217, 119, 6, 0.12)",
                color: mfaStatus?.enabled ? "var(--color-success)" : "var(--color-warning)",
              }}
            >
              <IconShield />
            </div>
            <div>
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                <h2 className="panel-title" style={{ margin: 0 }}>
                  Doble Factor de Seguridad (2FA)
                </h2>
                <Badge tone={mfaStatus?.enabled ? "success" : "warning"}>
                  {mfaStatus?.enabled ? "Activado y Protegido" : "Desactivado"}
                </Badge>
                {mfaStatus && !mfaStatus.smtp_configured && (
                  <Badge tone="neutral">SMTP pendiente en .env</Badge>
                )}
              </div>
              <p className="panel-subtitle" style={{ marginTop: 2 }}>
                {mfaStatus?.enabled
                  ? `Verificación en 2 pasos activa para ${mfaStatus.email || userEmail || "tu cuenta"} · ${mfaStatus.backup_codes_remaining} de ${mfaStatus.backup_codes_total} códigos de respaldo disponibles.`
                  : "Protege el acceso con código de 6 dígitos por correo y 8 códigos de respaldo de un solo uso enviados automáticamente."}
              </p>
            </div>
          </div>

          <div className="toolbar" style={{ gap: 8 }}>
            {mfaStatus?.enabled ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={mfaBusy || !mfaStatus.smtp_configured}
                  onClick={() => void handleEnable2FA(true)}
                >
                  {mfaBusy ? "Generando..." : "Regenerar códigos de respaldo"}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={mfaBusy}
                  onClick={() => void handleDisable2FA()}
                >
                  Desactivar 2FA
                </Button>
              </>
            ) : (
              <Button
                variant="primary"
                size="sm"
                disabled={mfaBusy || !mfaStatus?.smtp_configured || !(mfaStatus?.email || userEmail)}
                onClick={() => void handleEnable2FA(false)}
                title={
                  !mfaStatus?.smtp_configured
                    ? "Configura COMPRESOR_SMTP_USERNAME y COMPRESOR_SMTP_PASSWORD en .env"
                    : "Activa 2FA y envía 8 códigos de respaldo a tu correo"
                }
              >
                {mfaBusy ? "Activando y enviando correo..." : "Activar 2FA y enviar respaldos"}
              </Button>
            )}
          </div>
        </div>

        {(mfaFeedback || mfaError) && (
          <div className="panel-body" style={{ paddingTop: 0 }}>
            {mfaError && (
              <div className="alert alert-error" role="alert">
                {mfaError}
              </div>
            )}
            {mfaFeedback && (
              <div className="alert alert-info" role="status">
                {mfaFeedback}
              </div>
            )}
          </div>
        )}
      </section>

      <Modal
        open={generatedCodes !== null}
        title="Tus 8 códigos de respaldo 2FA (un solo uso)"
        onClose={() => setGeneratedCodes(null)}
        footer={
          <div className="toolbar" style={{ justifyContent: "space-between", width: "100%" }}>
            <Button variant="secondary" onClick={() => void handleCopyBackupCodes()}>
              {copiedCodes ? "✓ Códigos copiados" : "Copiar todos los códigos"}
            </Button>
            <Button variant="primary" onClick={() => setGeneratedCodes(null)}>
              Ya los guardé
            </Button>
          </div>
        }
      >
        <p className="panel-subtitle" style={{ marginTop: 0 }}>
          También enviamos una copia oficial a tu correo electrónico. Cada código sirve una sola vez
          si no tienes acceso temporal a tu bandeja de entrada.
        </p>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 8,
            marginTop: 12,
          }}
        >
          {(generatedCodes ?? []).map((code) => (
            <div
              key={code}
              className="mono"
              style={{
                padding: "10px 12px",
                textAlign: "center",
                borderRadius: 8,
                border: "1px solid var(--color-border)",
                background: "var(--color-surface-subtle)",
                fontWeight: 700,
                fontSize: 15,
                letterSpacing: "0.08em",
              }}
            >
              {code}
            </div>
          ))}
        </div>
      </Modal>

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

      {/* Equivalencias cotidianas de ahorro + liberación rápida de temporales */}
      {(summary?.saved_bytes ?? 0) > 0 && (() => {
        const saved = summary?.saved_bytes ?? 0;
        const equivPhotos = Math.max(1, Math.round(saved / (2.5 * 1024 * 1024)));
        const equivPdfs = Math.max(1, Math.round(saved / (300 * 1024)));
        const tempBytes = storageStats?.staging_temp.bytes ?? 0;
        const tempFiles = storageStats?.staging_temp.files ?? 0;
        return (
          <section
            className="panel"
            style={{
              padding: "14px 20px",
              display: "flex",
              flexWrap: "wrap",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 12,
            }}
            aria-label="Resumen de ahorro en lenguaje cotidiano"
          >
            <div style={{ display: "grid", gap: 3 }}>
              <strong style={{ fontSize: 14, color: "var(--color-text)" }}>
                Has recuperado {formatBytes(saved)} de espacio real en tu equipo
              </strong>
              <span style={{ fontSize: 13, color: "var(--color-text-secondary)" }}>
                Equivale aproximadamente a{" "}
                <strong>
                  ~{equivPhotos} foto{equivPhotos === 1 ? "" : "s"} de celular
                </strong>{" "}
                o{" "}
                <strong>
                  ~{equivPdfs} documento{equivPdfs === 1 ? "" : "s"} PDF
                </strong>{" "}
                menos ocupando tu disco o nube.
              </span>
              {cleanupFeedback && (
                <span style={{ fontSize: 12, color: "var(--color-success)", fontWeight: 600 }}>
                  {cleanupFeedback}
                </span>
              )}
            </div>
            {tempFiles > 0 && !confirmCleanupOpen && (
              <Button
                variant="secondary"
                size="sm"
                disabled={cleaningSpace}
                onClick={() => setConfirmCleanupOpen(true)}
              >
                Liberar temporales ({formatBytes(tempBytes)})
              </Button>
            )}
            {confirmCleanupOpen && (
              <div className="toolbar" style={{ gap: 8 }}>
                <Button
                  variant="primary"
                  size="sm"
                  disabled={cleaningSpace}
                  onClick={() => void handleQuickCleanup()}
                >
                  Confirmar limpieza
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setConfirmCleanupOpen(false)}
                >
                  Cancelar
                </Button>
              </div>
            )}
          </section>
        );
      })()}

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
