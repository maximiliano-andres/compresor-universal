import { useCallback, useEffect, useState } from "react";
import { apiClient } from "../api/client";
import type { DiagnosticLogsResponse } from "../types/api";
import { formatDateTime } from "../utils/format";
import { Badge, type BadgeTone } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { IconRefresh } from "../components/ui/Icons";

type DocTab = "guide" | "security" | "logs";

function toneForResultado(resultado?: string): BadgeTone {
  switch (resultado) {
    case "OK":
      return "success";
    case "OMITIDO":
    case "ADVERTENCIA":
      return "warning";
    case "BLOQUEADO":
    case "ERROR":
      return "error";
    default:
      return "neutral";
  }
}

export function DocsAndLogsView() {
  const [activeTab, setActiveTab] = useState<DocTab>("guide");
  const [logSource, setLogSource] = useState<"errors" | "all">("errors");
  const [logs, setLogs] = useState<DiagnosticLogsResponse | null>(null);
  const [loadingLogs, setLoadingLogs] = useState(false);

  const loadLogs = useCallback(async () => {
    setLoadingLogs(true);
    try {
      const data = await apiClient.getLogs(logSource, 150);
      setLogs(data);
    } catch {
      setLogs(null);
    } finally {
      setLoadingLogs(false);
    }
  }, [logSource]);

  useEffect(() => {
    if (activeTab === "logs") {
      void loadLogs();
    }
  }, [activeTab, loadLogs]);

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Documentación Operativa, Seguridad y Diagnóstico</h2>
          <p className="panel-subtitle">
            Guía de operación en pocos clics, garantías criptográficas y visor de logs en vivo
          </p>
        </div>
      </div>

      <div className="tabs-bar" role="tablist" aria-label="Secciones de documentación">
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "guide"}
          className={`tab-btn ${activeTab === "guide" ? "active" : ""}`}
          onClick={() => setActiveTab("guide")}
        >
          Guía rápida (3 pasos)
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "security"}
          className={`tab-btn ${activeTab === "security" ? "active" : ""}`}
          onClick={() => setActiveTab("security")}
        >
          Seguridad e Integridad
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeTab === "logs"}
          className={`tab-btn ${activeTab === "logs" ? "active" : ""}`}
          onClick={() => setActiveTab("logs")}
        >
          Visor de Logs en vivo
        </button>
      </div>

      <div className="panel-body">
        {activeTab === "guide" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <div className="docs-grid">
              <article className="doc-card">
                <Badge tone="info">Paso 1 · Carga inmediata</Badge>
                <h3>Arrastra archivos o carpetas</h3>
                <p>
                  Suelta tus documentos en el Dashboard o en el Compresor. El motor lee los{" "}
                  <strong>Magic Bytes</strong> reales (sin confiar en la extensión) y preselecciona
                  automáticamente los compatibles.
                </p>
              </article>

              <article className="doc-card">
                <Badge tone="info">Paso 2 · 1 clic para optimizar</Badge>
                <h3>Simula o comprime con validación</h3>
                <p>
                  Pulsa <strong>Optimizar y Validar</strong> en la barra inferior (o{" "}
                  <strong>Simular ahorro</strong> primero). Cada archivo se procesa en un área
                  temporal aislada y pasa validación estructural y semántica.
                </p>
              </article>

              <article className="doc-card">
                <Badge tone="success">Paso 3 · Descarga en ZIP</Badge>
                <h3>Descarga el lote con manifiesto SHA-256</h3>
                <p>
                  Al terminar, pulsa <strong>Descargar lote validado (.zip)</strong> directamente
                  en la barra inferior o selecciona archivos en <strong>Resultados</strong>. El ZIP
                  incluye <code>manifest_integridad.json</code> con todas las huellas SHA-256.
                </p>
              </article>
            </div>

            <div className="alert alert-info">
              <span>
                <strong>¿Por qué un archivo dice "Ya óptimo" u "Omitido"?</strong> Si un documento
                ya estaba al mínimo tamaño lossless (por ejemplo, un Excel ya comprimido o un WebP
                con pérdida en modo Lossless estricto), el sistema descarta la copia para no
                empeorar el peso y muestra el motivo exacto en <strong>Resultados → Detalles</strong>{" "}
                y en la pestaña <strong>Visor de Logs en vivo</strong>.
              </span>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tipo de documento</th>
                    <th>Motor aplicado (Lossless por defecto)</th>
                    <th>Validación post-compresión</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>PDF</strong> (Finanzas, contratos)</td>
                    <td className="mono">pikepdf (qpdf C++) + MozJPEG para imágenes embebidas</td>
                    <td>Doble apertura independiente (pikepdf + pypdf), conteo de páginas y texto.</td>
                  </tr>
                  <tr>
                    <td><strong>DOCX / XLSX / XLSM / PPTX / ODF</strong></td>
                    <td className="mono">DEFLATE nivel 9 + oxipng (Rust) en media incrustada</td>
                    <td>CRC32, preservación de macros VBA y lectura semántica (python-calamine Rust / docx / pptx).</td>
                  </tr>
                  <tr>
                    <td><strong>PNG / JPG / TIFF / GIF / WebP</strong></td>
                    <td className="mono">pyoxipng (Rust) · MozJPEG lossless · Pillow</td>
                    <td>Decodificación completa y comparación exacta píxel a píxel en modo Lossless.</td>
                  </tr>
                  <tr>
                    <td><strong>ZIP / GZ / BZ2 / XZ / ZST / JSON / GLB</strong></td>
                    <td className="mono">Streaming nativo · Zstd · orjson (Rust)</td>
                    <td>SHA-256 idéntico del flujo descomprimido, CRC32 y equivalencia semántica JSON/BIN.</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}

        {activeTab === "security" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Control de seguridad</th>
                    <th>Estado</th>
                    <th>Cómo protege tus documentos</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>Originales inmutables</strong></td>
                    <td><Badge tone="success">Obligatorio</Badge></td>
                    <td>Los originales en <code>data/originals/</code> jamás se sobrescriben ni borran automáticamente. Se verifica su SHA-256 antes y después.</td>
                  </tr>
                  <tr>
                    <td><strong>Publicación atómica y rollback</strong></td>
                    <td><Badge tone="success">Activo</Badge></td>
                    <td>Solo se publica en <code>data/processed/</code> mediante <code>os.replace</code> si el 100% de las validaciones aprueban. Si falla, el temporal se destruye.</td>
                  </tr>
                  <tr>
                    <td><strong>Defensa ZIP-Bomb y Path Traversal</strong></td>
                    <td><Badge tone="success">Activo</Badge></td>
                    <td>Bloquea rutas <code>../</code>, rutas absolutas, symlinks escapados, profundidad &gt; 5 y ratios extremos antes de extraer.</td>
                  </tr>
                  <tr>
                    <td><strong>Protección XML XXE / Billion Laughs</strong></td>
                    <td><Badge tone="success">Activo</Badge></td>
                    <td>Todo XML, SVG y OOXML se parsea con <code>defusedxml</code> rechazando DTDs y entidades externas.</td>
                  </tr>
                  <tr>
                    <td><strong>Firmas digitales, cifrado y propietarios</strong></td>
                    <td><Badge tone="success">Bloqueo automático</Badge></td>
                    <td>PDFs firmados (<code>/Sig</code>) o cifrados, PFX/P12, ejecutables disfrazados (<code>MZ/ELF</code>) y DWG/RVT/PST se bloquean sin modificarse.</td>
                  </tr>
                  <tr>
                    <td><strong>Headers HTTP y Rate Limiting</strong></td>
                    <td><Badge tone="success">Activo</Badge></td>
                    <td>CSP estricta, <code>nosniff</code>, <code>DENY</code> y límite por minuto en cargas (HTTP 429).</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        )}

        {activeTab === "logs" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div className="toolbar" style={{ justifyContent: "space-between" }}>
              <div className="toolbar">
                <Button
                  variant={logSource === "errors" ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setLogSource("errors")}
                >
                  Errores y advertencias
                </Button>
                <Button
                  variant={logSource === "all" ? "primary" : "secondary"}
                  size="sm"
                  onClick={() => setLogSource("all")}
                >
                  Todos los eventos
                </Button>
              </div>
              <div className="toolbar">
                {logs && (
                  <span className="mono" style={{ fontSize: 12, color: "var(--color-text-muted)" }}>
                    {logs.log_file}
                  </span>
                )}
                <Button variant="secondary" size="sm" onClick={() => void loadLogs()} disabled={loadingLogs}>
                  <IconRefresh />
                  <span>{loadingLogs ? "Cargando..." : "Actualizar"}</span>
                </Button>
              </div>
            </div>

            <div className="table-wrap" style={{ maxHeight: 460 }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Fecha</th>
                    <th>Resultado</th>
                    <th>Resumen (qué pasó y por qué)</th>
                    <th>Ubicación exacta</th>
                  </tr>
                </thead>
                <tbody>
                  {!logs || logs.entries.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="empty-cell">
                        No hay registros en este nivel todavía.
                      </td>
                    </tr>
                  ) : (
                    logs.entries.map((entry, idx) => (
                      <tr key={`${entry.timestamp ?? "ts"}-${idx}`}>
                        <td className="mono" style={{ fontSize: 12, whiteSpace: "nowrap" }}>
                          {formatDateTime(entry.timestamp)}
                        </td>
                        <td>
                          <Badge tone={toneForResultado(entry.resultado)}>
                            {entry.resultado ?? entry.level ?? "INFO"}
                          </Badge>
                        </td>
                        <td style={{ fontSize: 13 }}>
                          {entry.resumen ?? entry.raw ?? entry.event ?? "—"}
                        </td>
                        <td className="mono" style={{ fontSize: 11, color: "var(--color-text-muted)" }}>
                          {entry.ubicacion ?? entry.module_folder ?? "—"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
