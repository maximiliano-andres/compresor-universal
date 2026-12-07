import { useEffect, useMemo, useState } from "react";
import { apiClient } from "../api/client";
import type { FormatsResponse, SessionPreferences } from "../types/api";
import { supportLabel } from "../utils/format";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Modal } from "../components/ui/Modal";

interface SettingsViewProps {
  preferences: SessionPreferences;
  onUpdatePreferences: (next: SessionPreferences) => void;
}

export function SettingsView({ preferences, onUpdatePreferences }: SettingsViewProps) {
  const [formatsData, setFormatsData] = useState<FormatsResponse | null>(null);
  const [searchFmt, setSearchFmt] = useState("");
  const [confirmLossyOpen, setConfirmLossyOpen] = useState(false);

  useEffect(() => {
    void apiClient.getFormats().then(setFormatsData).catch(() => setFormatsData(null));
  }, []);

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
                  Identificador guardado en cada entrada del registro inmutable.
                </p>
              </div>
              <input
                className="input"
                style={{ width: 180 }}
                value={preferences.actor}
                onChange={(e) =>
                  onUpdatePreferences({ ...preferences, actor: e.target.value || "local_user" })
                }
              />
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
