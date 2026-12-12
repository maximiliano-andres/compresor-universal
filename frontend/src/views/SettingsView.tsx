import { useCallback, useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type {
  CloudProviderStatus,
  CloudQuotaInfo,
  FormatsResponse,
  SessionPreferences,
  StorageStats,
} from "../types/api";
import { formatBytes, supportLabel } from "../utils/format";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Modal } from "../components/ui/Modal";
import { CloudBrowserSection } from "../components/cloud/CloudBrowserSection";

interface SettingsViewProps {
  preferences: SessionPreferences;
  authenticatedEmail?: string | null;
  smtpConfigured?: boolean;
  onUpdatePreferences: (next: SessionPreferences) => void;
}

export function SettingsView({
  preferences,
  authenticatedEmail = null,
  smtpConfigured = false,
  onUpdatePreferences,
}: SettingsViewProps) {
  const [formatsData, setFormatsData] = useState<FormatsResponse | null>(null);
  const [storageStats, setStorageStats] = useState<StorageStats | null>(null);
  const [cloudProviders, setCloudProviders] = useState<CloudProviderStatus[]>([]);
  const [cloudQuotas, setCloudQuotas] = useState<Record<string, CloudQuotaInfo>>({});
  const [cloudMessage, setCloudMessage] = useState<string | null>(null);
  const [cloudEmail, setCloudEmail] = useState("");
  const [cloudLoginProvider, setCloudLoginProvider] = useState<"gdrive" | "onedrive">("gdrive");
  const [cloudConnecting, setCloudConnecting] = useState(false);
  const [smtpTesting, setSmtpTesting] = useState(false);
  const [smtpTestMessage, setSmtpTestMessage] = useState<string | null>(null);
  const [cleanupTarget, setCleanupTarget] = useState<"staging" | "processed" | null>(null);
  const [cleanupMessage, setCleanupMessage] = useState<string | null>(null);
  const [searchFmt, setSearchFmt] = useState("");
  const [confirmLossyOpen, setConfirmLossyOpen] = useState(false);

  const loadStorageStats = useCallback(async () => {
    try {
      setStorageStats(await apiClient.getStorageStats());
    } catch {
      setStorageStats(null);
    }
  }, []);

  const loadCloudProviders = useCallback(async () => {
    try {
      const [providers, quotas] = await Promise.all([
        apiClient.getCloudProviders(preferences.actor),
        apiClient.getCloudQuotas(preferences.actor).catch(() => [] as CloudQuotaInfo[]),
      ]);
      setCloudProviders(providers);
      const qMap: Record<string, CloudQuotaInfo> = {};
      for (const q of quotas) qMap[q.provider_id] = q;
      setCloudQuotas(qMap);
    } catch {
      setCloudProviders([]);
      setCloudQuotas({});
    }
  }, [preferences.actor]);

  useEffect(() => {
    void apiClient.getFormats().then(setFormatsData).catch(() => setFormatsData(null));
    void loadStorageStats();
    void loadCloudProviders();

    const params = new URLSearchParams(window.location.search);
    const connectedProv = params.get("cloud_connected");
    if (connectedProv) {
      setCloudMessage(`¡Conexión autorizada correctamente con ${connectedProv}!`);
      window.dispatchEvent(new CustomEvent("compresor:cloud-changed"));
      params.delete("cloud_connected");
      const nextUrl = `${window.location.pathname}${params.toString() ? `?${params.toString()}` : ""}`;
      window.history.replaceState({}, "", nextUrl);
    }
  }, [loadStorageStats, loadCloudProviders]);

  const handleEmailChange = (value: string) => {
    setCloudEmail(value);
    const domain = value.trim().toLowerCase().split("@")[1] ?? "";
    if (domain === "gmail.com" || domain === "googlemail.com") {
      setCloudLoginProvider("gdrive");
    } else if (
      domain.startsWith("outlook.") ||
      domain.startsWith("hotmail.") ||
      domain.startsWith("live.") ||
      domain === "msn.com"
    ) {
      setCloudLoginProvider("onedrive");
    }
  };

  const handleCloudConnect = async (providerId: string, emailHint?: string) => {
    setCloudMessage(null);
    setCloudConnecting(true);
    try {
      const { auth_url } = await apiClient.getCloudAuthUrl(
        providerId,
        emailHint,
        preferences.actor,
      );
      window.location.href = auth_url;
    } catch (err) {
      setCloudMessage(err instanceof Error ? err.message : "No se pudo iniciar la conexión.");
    } finally {
      setCloudConnecting(false);
    }
  };

  const handleEmailLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = cloudEmail.trim();
    if (!clean || !clean.includes("@") || !clean.includes(".")) {
      setCloudMessage("Ingresa un correo electrónico válido (ej. finanzas@empresa.cl).");
      return;
    }
    await handleCloudConnect(cloudLoginProvider, clean);
  };

  const handleCloudDisconnect = async (providerId: string) => {
    setCloudMessage(null);
    try {
      await apiClient.disconnectCloudProvider(providerId, preferences.actor);
      await loadCloudProviders();
      window.dispatchEvent(new CustomEvent("compresor:cloud-changed"));
      setCloudMessage(`Proveedor ${providerId} desconectado correctamente.`);
    } catch (err) {
      setCloudMessage(err instanceof Error ? err.message : "Error desconectando proveedor.");
    }
  };

  const handleSendSmtpTest = async () => {
    setSmtpTesting(true);
    setSmtpTestMessage(null);
    try {
      const res = await apiClient.sendSmtpTest(authenticatedEmail || cloudEmail || undefined);
      setSmtpTestMessage(`Correo de prueba enviado correctamente a ${res.recipient}.`);
    } catch (err) {
      setSmtpTestMessage(
        err instanceof Error ? err.message : "No se pudo enviar el correo de prueba SMTP.",
      );
    } finally {
      setSmtpTesting(false);
    }
  };

  const handleConfirmCleanup = async () => {
    if (!cleanupTarget) return;
    const res = await apiClient.cleanupStorage(cleanupTarget, preferences.actor);
    setStorageStats(res.stats);
    setCleanupMessage(
      `Limpieza completada: ${res.removed_files} archivo(s) eliminados (${formatBytes(res.freed_bytes)} liberados). Tus originales permanecen intactos.`,
    );
    setCleanupTarget(null);
  };

  const filteredFormats = useMemo(() => {
    if (!formatsData) return [];
    const q = searchFmt.trim().toLowerCase();
    if (!q) return formatsData.formats;
    return formatsData.formats.filter(
      (f) =>
        f.format_id.toLowerCase().includes(q) ||
        f.category.toLowerCase().includes(q) ||
        f.description.toLowerCase().includes(q),
    );
  }, [formatsData, searchFmt]);

  return (
    <>
      <div className="settings-grid">
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Preferencias de Procesamiento (Sesión)</h2>
              <p className="panel-subtitle">
                Parámetros reales enviados al motor en cada solicitud de compresión
              </p>
            </div>
          </div>
          <div className="panel-body">
            <div className="setting-row">
              <div>
                <strong>Preservar metadatos</strong>
                <p className="panel-subtitle">
                  Mantiene perfiles ICC, EXIF y propiedades documentales cuando aplica.
                </p>
              </div>
              <input
                type="checkbox"
                checked={preferences.preserveMetadata}
                aria-label="Preservar metadatos"
                onChange={(e) =>
                  onUpdatePreferences({ ...preferences, preserveMetadata: e.target.checked })
                }
              />
            </div>

            <div className="setting-row">
              <div>
                <strong>Autorizar modo Lossy</strong>
                <p className="panel-subtitle">
                  Deshabilitado por defecto. Requiere confirmación explícita para evitar pérdida
                  involuntaria.
                </p>
              </div>
              <input
                type="checkbox"
                checked={preferences.allowLossy}
                aria-label="Autorizar modo Lossy"
                onChange={(e) => {
                  if (e.target.checked) setConfirmLossyOpen(true);
                  else onUpdatePreferences({ ...preferences, allowLossy: false });
                }}
              />
            </div>

            <div className="setting-row">
              <div>
                <strong>Usuario registrado en auditoría</strong>
                <p className="panel-subtitle">
                  {authenticatedEmail
                    ? "Vinculado automáticamente a tu correo verificado de sesión."
                    : "Identificador guardado en cada entrada del registro inmutable."}
                </p>
              </div>
              <input
                className="input"
                style={{ width: 210 }}
                value={authenticatedEmail ?? preferences.actor}
                readOnly={Boolean(authenticatedEmail)}
                disabled={Boolean(authenticatedEmail)}
                onChange={(e) =>
                  onUpdatePreferences({ ...preferences, actor: e.target.value || "local_user" })
                }
              />
            </div>

            <div className="setting-row">
              <div>
                <strong>Correo automático y 2FA (SMTP)</strong>
                <p className="panel-subtitle">
                  {smtpConfigured
                    ? "SMTP configurado: envía códigos 2FA de 6 dígitos y alertas de inicio de sesión."
                    : "Pendiente en .env: define COMPRESOR_SMTP_USERNAME y COMPRESOR_SMTP_PASSWORD."}
                </p>
                {smtpTestMessage && (
                  <p style={{ fontSize: 12, marginTop: 4, color: "var(--color-info)" }}>
                    {smtpTestMessage}
                  </p>
                )}
              </div>
              <Button
                variant="secondary"
                size="sm"
                disabled={!smtpConfigured || smtpTesting}
                onClick={() => void handleSendSmtpTest()}
              >
                {smtpTesting ? "Enviando..." : "Probar correo SMTP"}
              </Button>
            </div>
          </div>
        </section>

        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">Políticas de Seguridad e Infraestructura</h2>
              <p className="panel-subtitle">
                Configuración de servidor controlada mediante variables de entorno COMPRESOR_*
              </p>
            </div>
          </div>
          <div className="panel-body">
            <div className="setting-row">
              <div>
                <strong>Protección de archivos originales</strong>
                <p className="panel-subtitle">
                  Los originales en <code>originals/</code> nunca se modifican ni eliminan.
                </p>
              </div>
              <Badge tone="success">Obligatorio</Badge>
            </div>

            <div className="setting-row">
              <div>
                <strong>Limpieza automática de temporales</strong>
                <p className="panel-subtitle">
                  Cada tarea usa un directorio aislado en <code>staging_temp/</code> y se limpia al
                  finalizar o reiniciar.
                </p>
              </div>
              <Badge tone="success">Activo</Badge>
            </div>

            <div className="setting-row">
              <div>
                <strong>Herramienta externa ffmpeg (Audio/Video)</strong>
                <p className="panel-subtitle">
                  Detectada automáticamente en el entorno local sin usar shell.
                </p>
              </div>
              <Badge tone={formatsData?.ffmpeg_available ? "success" : "warning"}>
                {formatsData?.ffmpeg_available ? "Disponible" : "No instalada"}
              </Badge>
            </div>

            <div className="alert alert-info" style={{ marginTop: 12 }}>
              <span>
                Límites de CPU, RAM y tamaño máximo (<code>COMPRESOR_MAX_WORKERS</code>,{" "}
                <code>COMPRESOR_MAX_RAM_PER_WORKER_MB</code>,{" "}
                <code>COMPRESOR_DATABASE_URL</code>) se configuran al iniciar el servidor para
                garantizar estabilidad multiusuario.
              </span>
            </div>
          </div>
        </section>
      </div>

      {/* Conectores independientes de almacenamiento en la nube */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Almacenamiento en la Nube (Conectores Independientes)</h2>
            <p className="panel-subtitle">
              La compresión y validación siguen siendo 100% locales; la nube solo recibe resultados
              aprobados.
            </p>
          </div>
        </div>
        <div className="panel-body">
          {cloudMessage && (
            <div className="alert alert-info" style={{ marginBottom: 14 }}>
              {cloudMessage}
            </div>
          )}

          {/* Inicio de sesión por correo electrónico con solicitud oficial de permisos OAuth 2.0 */}
          <form
            onSubmit={(e) => void handleEmailLoginSubmit(e)}
            style={{
              padding: 16,
              borderRadius: "var(--radius-md)",
              border: "1px solid var(--color-border)",
              background: "var(--color-surface-subtle)",
              marginBottom: 18,
              display: "grid",
              gap: 12,
            }}
          >
            <div>
              <strong style={{ fontSize: 14 }}>Conectar con tu correo electrónico</strong>
              <p className="panel-subtitle" style={{ marginTop: 2 }}>
                Ingresa tu correo para abrir la pantalla oficial de permisos de Google o Microsoft.
                Nunca te pediremos ni guardaremos tu contraseña.
              </p>
            </div>

            <div
              style={{
                display: "flex",
                flexWrap: "wrap",
                gap: 10,
                alignItems: "center",
              }}
            >
              <input
                type="email"
                className="input"
                style={{ flex: "1 1 240px", minWidth: 220 }}
                placeholder="ej. finanzas@empresa.cl o usuario@gmail.com"
                value={cloudEmail}
                onChange={(e) => handleEmailChange(e.target.value)}
                aria-label="Correo electrónico para conectar a la nube"
                required
              />

              <div className="cloud-segmented" role="group" aria-label="Servicio de nube">
                <button
                  type="button"
                  className={`cloud-seg-btn ${cloudLoginProvider === "gdrive" ? "active" : ""}`}
                  onClick={() => setCloudLoginProvider("gdrive")}
                >
                  Google Drive
                </button>
                <button
                  type="button"
                  className={`cloud-seg-btn ${cloudLoginProvider === "onedrive" ? "active" : ""}`}
                  onClick={() => setCloudLoginProvider("onedrive")}
                >
                  OneDrive
                </button>
              </div>

              <Button type="submit" variant="primary" disabled={cloudConnecting}>
                {cloudConnecting ? "Abriendo permisos..." : "Continuar y autorizar permisos"}
              </Button>
            </div>

            <div style={{ fontSize: 12, color: "var(--color-text-muted)" }}>
              {cloudLoginProvider === "gdrive" ? (
                <>
                  <strong>Permisos que solicitará Google:</strong> solo acceso a archivos subidos
                  por Compresor Pro (<code>drive.file</code>) y tu dirección de correo para
                  identificar la cuenta.
                </>
              ) : (
                <>
                  <strong>Permisos que solicitará Microsoft:</strong> solo la carpeta aislada de la
                  aplicación (<code>Files.ReadWrite.AppFolder</code>) y tu correo de cuenta.
                </>
              )}
            </div>
          </form>

          <div className="docs-grid">
            {cloudProviders.map((prov) => (
              <article key={prov.provider_id} className="doc-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                  <h3>{prov.display_name}</h3>
                  <Badge
                    tone={
                      prov.connected ? "success" : prov.configured ? "info" : "neutral"
                    }
                  >
                    {prov.connected
                      ? "Conectado"
                      : prov.configured
                        ? "Listo para conectar"
                        : "Sin configurar"}
                  </Badge>
                </div>
                <p>{prov.notes}</p>
                <div className="mono" style={{ fontSize: 11, color: "var(--color-text-muted)" }}>
                  Destino: {prov.target_location}
                </div>
                {prov.account_label && (
                  <div style={{ fontSize: 12, fontWeight: 600, color: "var(--color-success)" }}>
                    Cuenta: {prov.account_label}
                  </div>
                )}
                {prov.connected && cloudQuotas[prov.provider_id]?.available && (
                  <div style={{ marginTop: 6 }}>
                    <div
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        fontSize: 11,
                        color: "var(--color-text-muted)",
                        marginBottom: 4,
                      }}
                    >
                      <span>
                        Espacio en nube:{" "}
                        <strong>{formatBytes(cloudQuotas[prov.provider_id].used_bytes)}</strong> /{" "}
                        {formatBytes(cloudQuotas[prov.provider_id].total_bytes)}
                      </span>
                      <span className="mono">{cloudQuotas[prov.provider_id].used_pct}%</span>
                    </div>
                    <div className="progress-track" style={{ height: 6 }}>
                      <div
                        className="progress-fill"
                        style={{
                          width: `${Math.min(100, cloudQuotas[prov.provider_id].used_pct)}%`,
                          background:
                            cloudQuotas[prov.provider_id].used_pct >= 90
                              ? "var(--color-error)"
                              : undefined,
                        }}
                      />
                    </div>
                  </div>
                )}
                {!prov.configured && prov.required_env_vars.length > 0 && (
                  <div className="mono" style={{ fontSize: 11, color: "var(--color-text-muted)" }}>
                    Variables: {prov.required_env_vars.join(", ")}
                  </div>
                )}
                <div className="toolbar" style={{ marginTop: 6 }}>
                  {prov.auth_type === "oauth2" && !prov.connected && (
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={!prov.configured}
                      onClick={() =>
                        void handleCloudConnect(prov.provider_id, cloudEmail.trim() || undefined)
                      }
                    >
                      Conectar con correo
                    </Button>
                  )}
                  {prov.auth_type === "oauth2" && prov.connected && (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void handleCloudDisconnect(prov.provider_id)}
                    >
                      Desconectar
                    </Button>
                  )}
                </div>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* Explorador de carpetas y documentos en Google Drive / OneDrive */}
      <CloudBrowserSection actor={authenticatedEmail ?? preferences.actor} />

      {/* Gestión segura de espacio en disco */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">Gestión Manual de Espacio en Disco</h2>
            <p className="panel-subtitle">
              Limpia archivos temporales o resultados ya descargados (nunca borra tus originales)
            </p>
          </div>
          <div className="toolbar">
            <Button variant="secondary" size="sm" onClick={() => setCleanupTarget("staging")}>
              Limpiar temporales
            </Button>
            <Button variant="danger" size="sm" onClick={() => setCleanupTarget("processed")}>
              Vaciar procesados
            </Button>
          </div>
        </div>
        <div className="panel-body">
          {cleanupMessage && (
            <div className="alert alert-success" style={{ marginBottom: 14 }}>
              {cleanupMessage}
            </div>
          )}
          <div className="kpi-grid">
            <div className="kpi-card" style={{ padding: 14 }}>
              <span className="kpi-head">Originales (protegidos)</span>
              <strong className="kpi-value" style={{ fontSize: 18 }}>
                {formatBytes(storageStats?.originals.bytes ?? 0)}
              </strong>
              <span className="kpi-meta">{storageStats?.originals.files ?? 0} archivos</span>
            </div>
            <div className="kpi-card" style={{ padding: 14 }}>
              <span className="kpi-head">Procesados</span>
              <strong className="kpi-value" style={{ fontSize: 18 }}>
                {formatBytes(storageStats?.processed.bytes ?? 0)}
              </strong>
              <span className="kpi-meta">{storageStats?.processed.files ?? 0} archivos</span>
            </div>
            <div className="kpi-card" style={{ padding: 14 }}>
              <span className="kpi-head">Temporales (staging)</span>
              <strong className="kpi-value" style={{ fontSize: 18 }}>
                {formatBytes(storageStats?.staging_temp.bytes ?? 0)}
              </strong>
              <span className="kpi-meta">{storageStats?.staging_temp.files ?? 0} archivos</span>
            </div>
            <div className="kpi-card" style={{ padding: 14 }}>
              <span className="kpi-head">Logs de diagnóstico</span>
              <strong className="kpi-value" style={{ fontSize: 18 }}>
                {formatBytes(storageStats?.logs.bytes ?? 0)}
              </strong>
              <span className="kpi-meta">{storageStats?.logs.files ?? 0} archivos</span>
            </div>
          </div>
        </div>
      </section>

      {/* Matriz real de compatibilidad desde GET /api/formats */}
      <section className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Matriz de Compatibilidad Documental ({formatsData?.total_formats ?? 0} formatos)
            </h2>
            <p className="panel-subtitle">
              Capacidades reales registradas en el motor backend (sin compatibilidad simulada)
            </p>
          </div>
          <input
            className="input"
            type="search"
            style={{ width: 260 }}
            placeholder="Filtrar formato o categoría..."
            value={searchFmt}
            onChange={(e) => setSearchFmt(e.target.value)}
          />
        </div>
        <div className="table-wrap" style={{ maxHeight: 420 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Formato</th>
                <th>Categoría</th>
                <th>Estado de soporte</th>
                <th>Adaptador</th>
                <th>Descripción</th>
              </tr>
            </thead>
            <tbody>
              {filteredFormats.map((fmt) => (
                <tr key={fmt.format_id}>
                  <td className="mono" style={{ textTransform: "uppercase", fontWeight: 600 }}>
                    {fmt.format_id}
                  </td>
                  <td>{fmt.category}</td>
                  <td>
                    <Badge
                      tone={
                        fmt.support_status === "supported_lossless"
                          ? "success"
                          : fmt.support_status === "crypto_protected" ||
                              fmt.support_status === "proprietary_readonly"
                            ? "error"
                            : "warning"
                      }
                    >
                      {supportLabel(fmt.support_status)}
                    </Badge>
                  </td>
                  <td>
                    <Badge tone={fmt.adapter_registered ? "info" : "neutral"}>
                      {fmt.adapter_registered ? "Activo" : "Solo detección"}
                    </Badge>
                  </td>
                  <td style={{ color: "var(--color-text-secondary)", fontSize: 13 }}>
                    {fmt.description}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <Modal
        open={cleanupTarget !== null}
        title="Confirmar limpieza manual de espacio"
        onClose={() => setCleanupTarget(null)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setCleanupTarget(null)}>
              Cancelar
            </Button>
            <Button variant="danger" onClick={() => void handleConfirmCleanup()}>
              Confirmar limpieza
            </Button>
          </>
        }
      >
        <p style={{ fontSize: 14, color: "var(--color-text-secondary)" }}>
          {cleanupTarget === "processed"
            ? "Se eliminarán los archivos optimizados en la carpeta processed/. Tus archivos originales en originals/ permanecerán 100% intactos y la acción quedará registrada en auditoría."
            : "Se eliminarán únicamente los archivos temporales residuales de staging_temp/."}
        </p>
      </Modal>

      <Modal
        open={confirmLossyOpen}
        title="Confirmar habilitación de modo Lossy"
        onClose={() => setConfirmLossyOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmLossyOpen(false)}>
              Cancelar
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                onUpdatePreferences({ ...preferences, allowLossy: true });
                setConfirmLossyOpen(false);
              }}
            >
              Confirmar Lossy
            </Button>
          </>
        }
      >
        <p style={{ fontSize: 14, color: "var(--color-text-secondary)" }}>
          Habilitar el modo Lossy permite optimizaciones con pérdida en formatos multimedia
          compatibles. Los originales nunca se alteran, pero el resultado optimizado no será
          idéntico píxel a píxel.
        </p>
      </Modal>
    </>
  );
}
