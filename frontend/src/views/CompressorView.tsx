import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { apiClient } from "../api/client";
import type {
  BatchProgress,
  CloudProviderStatus,
  RegisteredDocument,
  SessionPreferences,
} from "../types/api";
import {
  confidenceLabel,
  formatBytes,
  friendlyTechniqueLabel,
  friendlyWarningMessage,
  riskLabel,
  statusLabel,
} from "../utils/format";
import type { UiMode } from "../components/layout/Sidebar";
import { Badge, toneForStatus } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { IconCompress, IconDownload, IconRefresh } from "../components/ui/Icons";
import { Modal } from "../components/ui/Modal";
import { PostCompressionModal } from "../components/compressor/PostCompressionModal";
import {
  CloudUploadResultModal,
  type CloudUploadOutcome,
} from "../components/cloud/CloudUploadResultModal";

interface CompressorViewProps {
  documents: RegisteredDocument[];
  preselectedIds?: string[];
  uiMode: UiMode;
  preferences: SessionPreferences;
  onUpdatePreferences: (next: SessionPreferences) => void;
  onDocumentsChanged: () => Promise<void>;
  onBatchCompleted: () => Promise<void>;
  onGoToResults: () => void;
}

const MAX_FILES_PER_UPLOAD = 100;
const MAX_BATCH_UPLOAD_BYTES = 1024 * 1024 * 1024; // 1 GB
const RECENT_WINDOW_MS = 24 * 60 * 60 * 1000; // 24 horas en el Compresor
const DISMISSED_QUEUE_KEY = "compresor_dismissed_queue_v1";
const GOAL_STORAGE_KEY = "compresor_goal_v1";
const EMAIL_LIMIT_BYTES = 25 * 1024 * 1024; // 25 MB Gmail / Outlook
const PORTAL_LIMIT_BYTES = 5 * 1024 * 1024; // 5 MB portales web / trámites

type CompressionGoal = "legal" | "email" | "portal" | "whatsapp";

function loadDismissedIds(): Set<string> {
  try {
    const raw = window.sessionStorage.getItem(DISMISSED_QUEUE_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((v): v is string => typeof v === "string"));
    }
  } catch {
    // ignore storage errors
  }
  return new Set();
}

function saveDismissedIds(ids: Set<string>): void {
  try {
    window.sessionStorage.setItem(DISMISSED_QUEUE_KEY, JSON.stringify(Array.from(ids).slice(-500)));
  } catch {
    // ignore storage errors
  }
}

interface UploadLimitOverflow {
  totalCount: number;
  totalBytes: number;
  allowedFiles: File[];
  allowedBytes: number;
}

export function CompressorView({
  documents,
  preselectedIds,
  uiMode,
  preferences,
  onUpdatePreferences,
  onDocumentsChanged,
  onBatchCompleted,
  onGoToResults,
}: CompressorViewProps) {
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadFeedback, setUploadFeedback] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [limitOverflow, setLimitOverflow] = useState<UploadLimitOverflow | null>(null);

  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [simulatingId, setSimulatingId] = useState<string | null>(null);
  const [simulatingBulk, setSimulatingBulk] = useState(false);

  const [showAdvanced, setShowAdvanced] = useState(false);
  const [confirmLossyOpen, setConfirmLossyOpen] = useState(false);
  const [useGoal, setUseGoal] = useState<CompressionGoal>(() => {
    try {
      const saved = window.localStorage.getItem(GOAL_STORAGE_KEY);
      if (saved === "legal" || saved === "email" || saved === "portal" || saved === "whatsapp") {
        return saved;
      }
    } catch {
      // ignore
    }
    return "legal";
  });

  const handleSelectGoal = (goal: CompressionGoal) => {
    if (goal === "whatsapp") {
      if (!preferences.allowLossy) {
        setConfirmLossyOpen(true);
      } else {
        setUseGoal("whatsapp");
        try {
          window.localStorage.setItem(GOAL_STORAGE_KEY, "whatsapp");
        } catch {
          // ignore
        }
      }
      return;
    }
    setUseGoal(goal);
    try {
      window.localStorage.setItem(GOAL_STORAGE_KEY, goal);
    } catch {
      // ignore
    }
    onUpdatePreferences({ ...preferences, allowLossy: false, preserveMetadata: true });
  };

  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);
  const [batchProgress, setBatchProgress] = useState<BatchProgress | null>(null);
  const [batchStartTime, setBatchStartTime] = useState<number | null>(null);
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const [batchError, setBatchError] = useState<string | null>(null);
  const [connectedClouds, setConnectedClouds] = useState<CloudProviderStatus[]>([]);
  const [autoCloudProvider, setAutoCloudProvider] = useState<string>("");
  const [autoCloudStatus, setAutoCloudStatus] = useState<string | null>(null);
  const [autoCloudLink, setAutoCloudLink] = useState<string | null>(null);
  const [postModalOpen, setPostModalOpen] = useState(false);
  const [autoCloudOutcome, setAutoCloudOutcome] = useState<CloudUploadOutcome | null>(null);
  const autoCloudProviderRef = useRef<string>("");
  autoCloudProviderRef.current = autoCloudProvider;

  useEffect(() => {
    void apiClient
      .getCloudProviders(preferences.actor)
      .then((list) => setConnectedClouds(list.filter((p) => p.connected)))
      .catch(() => setConnectedClouds([]));
  }, [preferences.actor]);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const folderInputRef = useRef<HTMLInputElement | null>(null);
  const [dismissedIds, setDismissedIds] = useState<Set<string>>(() => loadDismissedIds());

  const dismissFromQueue = (ids: string[]) => {
    if (ids.length === 0) return;
    setDismissedIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.add(id);
      saveDismissedIds(next);
      return next;
    });
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) next.delete(id);
      return next;
    });
  };

  // En el Compresor solo mostramos documentos cargados en las últimas 24 h (no historial viejo)
  const recentDocuments = useMemo(() => {
    const now = Date.now();
    return documents.filter((d) => {
      if (dismissedIds.has(d.document_id)) return false;
      if (!d.registered_at) return true;
      const ts = Date.parse(d.registered_at);
      if (Number.isNaN(ts)) return true;
      return now - ts <= RECENT_WINDOW_MS;
    });
  }, [documents, dismissedIds]);

  const selectableDocs = useMemo(
    () => recentDocuments.filter((d) => d.lossless_supported),
    [recentDocuments],
  );

  // Sincronizar preselección desde inicio rápido del Dashboard
  useEffect(() => {
    if (!preselectedIds || preselectedIds.length === 0) return;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of preselectedIds) next.add(id);
      return next;
    });
  }, [preselectedIds]);

  // Mantener selección limpia si cambia la lista de documentos
  useEffect(() => {
    const validIds = new Set(selectableDocs.map((d) => d.document_id));
    setSelectedIds((prev) => {
      const next = new Set<string>();
      for (const id of prev) {
        if (validIds.has(id)) next.add(id);
      }
      return next;
    });
  }, [selectableDocs]);

  // Streaming SSE en vivo con fallback automático a polling HTTP
  useEffect(() => {
    if (!activeBatchId) return;
    let cancelled = false;
    let pollInterval: number | null = null;
    const terminal = new Set([
      "completed",
      "completed_with_errors",
      "failed",
      "cancelled",
    ]);

    const handleProgress = (progress: BatchProgress) => {
      if (cancelled) return;
      setBatchProgress(progress);
      if (terminal.has(progress.status)) {
        setActiveBatchId(null);
        void onBatchCompleted();
        if (progress.status !== "cancelled") {
          setPostModalOpen(true);
        }
        const targetCloud = autoCloudProviderRef.current;
        if (targetCloud) {
          const downloadableIds = progress.jobs
            .filter((j) => j.status === "completed")
            .map((j) => j.job_id);
          if (downloadableIds.length > 0) {
            setAutoCloudStatus(
              `Auto-Sync: subiendo ${downloadableIds.length} archivo(s) a ${targetCloud}...`,
            );
            setAutoCloudLink(null);
            void apiClient
              .uploadBatchToCloud(targetCloud, downloadableIds, false, preferences.actor)
              .then((res) => {
                const firstUrl = res.uploaded.find((u) => u.web_url)?.web_url ?? null;
                setAutoCloudLink(firstUrl);
                setAutoCloudStatus(
                  `Auto-Sync completado en ${targetCloud}: ${res.uploaded.length} archivo(s) guardado(s).`,
                );
                setAutoCloudOutcome({
                  providerLabel:
                    targetCloud === "gdrive"
                      ? "Google Drive"
                      : targetCloud === "onedrive"
                        ? "Microsoft OneDrive"
                        : targetCloud.toUpperCase(),
                  mode: "auto_sync",
                  uploaded: res.uploaded,
                  errors: res.errors.map((e) => ({
                    label: progress.jobs.find((j) => j.job_id === e.job_id)?.filename ?? e.job_id,
                    error: e.error,
                  })),
                });
              })
              .catch((err: unknown) => {
                const msg = err instanceof Error ? err.message : "error de nube";
                setAutoCloudStatus(
                  `Auto-Sync falló (${msg}). Tus archivos locales siguen listos.`,
                );
                setAutoCloudOutcome({
                  providerLabel:
                    targetCloud === "gdrive"
                      ? "Google Drive"
                      : targetCloud === "onedrive"
                        ? "Microsoft OneDrive"
                        : targetCloud.toUpperCase(),
                  mode: "auto_sync",
                  uploaded: [],
                  errors: [{ label: "Auto-Sync a la nube", error: msg }],
                });
              });
          }
        }
      }
    };

    const startPollingFallback = () => {
      if (pollInterval !== null || cancelled) return;
      const poll = async () => {
        try {
          const progress = await apiClient.getBatchProgress(activeBatchId);
          handleProgress(progress);
        } catch (err) {
          if (!cancelled) {
            setBatchError(err instanceof Error ? err.message : "Error consultando el lote.");
            setActiveBatchId(null);
          }
        }
      };
      void poll();
      pollInterval = window.setInterval(() => {
        void poll();
      }, 700);
    };

    let eventSource: EventSource | null = null;
    if (typeof EventSource !== "undefined") {
      eventSource = new EventSource(apiClient.getBatchStreamUrl(activeBatchId));
      eventSource.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as BatchProgress;
          handleProgress(parsed);
          if (terminal.has(parsed.status)) {
            eventSource?.close();
          }
        } catch {
          // ignore malformed event
        }
      };
      eventSource.onerror = () => {
        eventSource?.close();
        startPollingFallback();
      };
    } else {
      startPollingFallback();
    }

    return () => {
      cancelled = true;
      eventSource?.close();
      if (pollInterval !== null) window.clearInterval(pollInterval);
    };
  }, [activeBatchId, onBatchCompleted]);

  // Contador real de tiempo transcurrido mientras el lote está activo
  useEffect(() => {
    if (!activeBatchId || !batchStartTime) return;
    const timer = window.setInterval(() => {
      setElapsedSec((Date.now() - batchStartTime) / 1000);
    }, 200);
    return () => window.clearInterval(timer);
  }, [activeBatchId, batchStartTime]);

  const uploadValidatedBatch = async (files: File[]) => {
    if (files.length === 0) return;
    setLimitOverflow(null);
    setUploading(true);
    setUploadError(null);
    setUploadFeedback(`Analizando cabeceras y estructura de ${files.length} archivo(s)...`);

    try {
      const res = await apiClient.uploadFiles(files, preferences.actor);
      const newlySelectable = res.registered
        .filter((d) => d.lossless_supported)
        .map((d) => d.document_id);

      setUploadFeedback(
        `Registrados: ${res.registered.length} archivo(s)` +
          (res.errors.length > 0 ? ` · Con errores: ${res.errors.length}` : ""),
      );
      if (res.errors.length > 0) {
        setUploadError(res.errors.map((e) => `${e.filename}: ${e.error}`).join(" | "));
      }
      await onDocumentsChanged();

      if (newlySelectable.length > 0) {
        setSelectedIds((prev) => {
          const next = new Set(prev);
          for (const id of newlySelectable) next.add(id);
          return next;
        });
      }
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Error al cargar archivos.");
      setUploadFeedback(null);
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
      if (folderInputRef.current) folderInputRef.current.value = "";
    }
  };

  const handleFilesSelected = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    const totalBytes = files.reduce((acc, f) => acc + f.size, 0);

    if (files.length > MAX_FILES_PER_UPLOAD || totalBytes > MAX_BATCH_UPLOAD_BYTES) {
      const allowedFiles: File[] = [];
      let allowedBytes = 0;
      for (const f of files) {
        if (allowedFiles.length >= MAX_FILES_PER_UPLOAD) break;
        if (allowedBytes + f.size > MAX_BATCH_UPLOAD_BYTES) continue;
        allowedFiles.push(f);
        allowedBytes += f.size;
      }
      setLimitOverflow({
        totalCount: files.length,
        totalBytes,
        allowedFiles,
        allowedBytes,
      });
      setUploadError(null);
      setUploadFeedback(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      if (folderInputRef.current) folderInputRef.current.value = "";
      return;
    }

    await uploadValidatedBatch(files);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    void handleFilesSelected(event.dataTransfer.files);
  };

  const toggleSelectAll = () => {
    if (selectedIds.size === selectableDocs.length && selectableDocs.length > 0) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(selectableDocs.map((d) => d.document_id)));
    }
  };

  const toggleOne = (docId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  };

  const handleSimulateSelected = async () => {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    setSimulatingBulk(true);
    setUploadError(null);
    try {
      for (const id of ids) {
        setSimulatingId(id);
        await apiClient.simulateDocument(id, preferences.actor);
      }
      await onDocumentsChanged();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Error durante la simulación.");
    } finally {
      setSimulatingId(null);
      setSimulatingBulk(false);
    }
  };

  const handleStartCompression = async () => {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    setBatchError(null);
    setBatchProgress(null);
    setPostModalOpen(false);
    setElapsedSec(0);

    try {
      const submitted = await apiClient.submitBatch({
        document_ids: ids,
        allow_lossy: preferences.allowLossy,
        preserve_metadata: preferences.preserveMetadata,
        actor: preferences.actor,
      });
      setBatchStartTime(Date.now());
      setActiveBatchId(submitted.batch_id);
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : "Error al iniciar el lote.");
    }
  };

  const handleCancelBatch = async () => {
    if (!activeBatchId) return;
    try {
      await apiClient.cancelBatch(activeBatchId, preferences.actor);
    } catch (err) {
      setBatchError(err instanceof Error ? err.message : "Error al cancelar el lote.");
    }
  };

  // Resumen de estimación real para los archivos seleccionados
  const selectionSummary = useMemo(() => {
    const selected = documents.filter((d) => selectedIds.has(d.document_id));
    let totalOrig = 0;
    let totalEstimated = 0;
    let estimatedCount = 0;

    for (const doc of selected) {
      totalOrig += doc.original_size;
      if (doc.estimate && doc.estimate.estimated_size !== null) {
        totalEstimated += doc.estimate.estimated_size;
        estimatedCount += 1;
      } else {
        totalEstimated += doc.original_size;
      }
    }

    const potentialSaved = Math.max(0, totalOrig - totalEstimated);
    const potentialPct =
      totalOrig > 0 && estimatedCount > 0
        ? Math.round((potentialSaved / totalOrig) * 1000) / 10
        : null;

    return {
      count: selected.length,
      totalOrig,
      totalEstimated,
      estimatedCount,
      potentialSaved,
      potentialPct,
    };
  }, [documents, selectedIds]);

  const currentStep = activeBatchId || batchProgress ? 3 : documents.length > 0 ? 2 : 1;

  return (
    <>
      {/* Stepper de 3 etapas (Ley de Miller) */}
      <div className="stepper" aria-label="Etapas del proceso">
        <div className={`step-card ${currentStep === 1 ? "active" : ""}`}>
          <span className="step-num">1</span>
          <div>
            <strong style={{ fontSize: 13 }}>
              {uiMode === "simple" ? "Sube tus archivos" : "Selección y Detección"}
            </strong>
            <div className="panel-subtitle">
              {uiMode === "simple" ? "Arrastra o elige desde tu equipo" : "Magic Bytes y validación"}
            </div>
          </div>
        </div>
        <div className={`step-card ${currentStep === 2 ? "active" : ""}`}>
          <span className="step-num">2</span>
          <div>
            <strong style={{ fontSize: 13 }}>
              {uiMode === "simple" ? "Elige la calidad" : "Análisis y Estimación"}
            </strong>
            <div className="panel-subtitle">
              {uiMode === "simple"
                ? "Sin perder nitidez ni tocar originales"
                : "Simulación sin tocar originales"}
            </div>
          </div>
        </div>
        <div className={`step-card ${currentStep === 3 ? "active" : ""}`}>
          <span className="step-num">3</span>
          <div>
            <strong style={{ fontSize: 13 }}>
              {uiMode === "simple" ? "Comprime y descarga" : "Procesamiento y Validación"}
            </strong>
            <div className="panel-subtitle">
              {uiMode === "simple"
                ? "Listos para compartir o subir a tu nube"
                : "Cola asíncrona e integridad"}
            </div>
          </div>
        </div>
      </div>

      {/* Zona Drag & Drop (Ley de Fitts) */}
      <section
        className={`dropzone ${dragActive ? "dragover" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
        aria-label="Zona de carga de archivos"
      >
        <div className="dropzone-icon">
          <IconCompress width="24" height="24" />
        </div>
        <h2 className="dropzone-title">
          {uiMode === "simple"
            ? "Arrastra aquí tus PDFs, Word, Excel, fotos o carpetas"
            : "Arrastra y suelta documentos o carpetas aquí"}
        </h2>
        <p className="dropzone-sub">
          {uiMode === "simple"
            ? "Ideal para facturas, contratos, tareas, currículums y fotos · Límite óptimo por lote: hasta 100 archivos o 1 GB en total"
            : "Identificación real por Magic Bytes · Procesamiento 100% local · Límite óptimo por lote: 100 archivos / 1 GB"}
        </p>
        <div className="dropzone-actions">
          <Button
            variant="primary"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploading ? "Cargando y analizando..." : "Seleccionar archivos"}
          </Button>
          <Button
            variant="secondary"
            disabled={uploading}
            onClick={() => folderInputRef.current?.click()}
          >
            Seleccionar carpeta
          </Button>
        </div>

        <input
          ref={fileInputRef}
          type="file"
          multiple
          hidden
          onChange={(e) => void handleFilesSelected(e.target.files)}
        />
        <input
          ref={folderInputRef}
          type="file"
          multiple
          hidden
          // eslint-disable-next-line @typescript-eslint/ban-ts-comment
          // @ts-ignore webkitdirectory is supported by Chromium/Safari/Edge
          webkitdirectory=""
          onChange={(e) => void handleFilesSelected(e.target.files)}
        />

        {uploadFeedback && (
          <p style={{ marginTop: 14, fontSize: 13, color: "var(--color-text-secondary)" }}>
            {uploadFeedback}
          </p>
        )}
      </section>

      {limitOverflow && (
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
            <strong>⚠️ Límite óptimo por lote superado</strong>
            <span>
              Seleccionaste <strong>{limitOverflow.totalCount} archivo(s)</strong> (
              <span className="mono">{formatBytes(limitOverflow.totalBytes)}</span>), pero el
              máximo recomendado por carga es de <strong>100 archivos o 1 GB en total</strong> para
              evitar saturar el equipo. Divide el envío en lotes más pequeños.
            </span>
          </div>
          <div className="toolbar" style={{ gap: 8 }}>
            {limitOverflow.allowedFiles.length > 0 && (
              <Button
                variant="primary"
                size="sm"
                onClick={() => void uploadValidatedBatch(limitOverflow.allowedFiles)}
              >
                Cargar los primeros {limitOverflow.allowedFiles.length} (
                {formatBytes(limitOverflow.allowedBytes)})
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={() => setLimitOverflow(null)}>
              Cancelar
            </Button>
          </div>
        </div>
      )}

      {uploadError && (
        <div className="alert alert-error" role="alert">
          <span>
            <strong>Error en carga o simulación:</strong> {uploadError}
          </span>
        </div>
      )}

      {/* Selector de 4 perfiles por objetivo real del usuario */}
      <section
        className="profile-picker"
        style={{ gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))" }}
        aria-label="¿Para qué necesitas estos archivos?"
      >
        <button
          type="button"
          className={`profile-card ${!preferences.allowLossy && useGoal === "legal" ? "selected" : ""}`}
          onClick={() => handleSelectGoal("legal")}
        >
          <div className="profile-card-head">
            <span>Trámites y contratos</span>
            <Badge tone="success">Recomendado</Badge>
          </div>
          <p className="profile-card-desc">
            Calidad 100% original y metadatos intactos para facturas, contratos, Excel y planos.
            {uiMode === "technical" && (
              <span className="mono" style={{ display: "block", marginTop: 4 }}>
                Lossless estricto · SHA-256
              </span>
            )}
          </p>
        </button>

        <button
          type="button"
          className={`profile-card ${!preferences.allowLossy && useGoal === "email" ? "selected" : ""}`}
          onClick={() => handleSelectGoal("email")}
        >
          <div className="profile-card-head">
            <span>Enviar por correo</span>
            <Badge tone="info">≤ 25 MB</Badge>
          </div>
          <p className="profile-card-desc">
            Verifica automáticamente si tu lote cabe en un correo de Gmail u Outlook (máx. 25 MB).
          </p>
        </button>

        <button
          type="button"
          className={`profile-card ${!preferences.allowLossy && useGoal === "portal" ? "selected" : ""}`}
          onClick={() => handleSelectGoal("portal")}
        >
          <div className="profile-card-head">
            <span>Portal web / trámites</span>
            <Badge tone="info">≤ 5 MB</Badge>
          </div>
          <p className="profile-card-desc">
            Comprueba que cada documento cumpla el límite típico de 5 MB de bancos y universidades.
          </p>
        </button>

        <button
          type="button"
          className={`profile-card ${preferences.allowLossy ? "selected" : ""}`}
          onClick={() => handleSelectGoal("whatsapp")}
        >
          <div className="profile-card-head">
            <span>Fotos para compartir</span>
            <Badge tone={preferences.allowLossy ? "warning" : "neutral"}>
              {preferences.allowLossy ? "Activo" : "Máx. ahorro"}
            </Badge>
          </div>
          <p className="profile-card-desc">
            Reduce al máximo fotos JPG/WebP para WhatsApp o redes con ajuste visual mínimo.
            {uiMode === "technical" && (
              <span className="mono" style={{ display: "block", marginTop: 4 }}>
                allow_lossy=true · q85/q82
              </span>
            )}
          </p>
        </button>
      </section>

      {/* Auto-Sync opcional a la nube (solo visible si el usuario tiene al menos 1 nube conectada) */}
      {connectedClouds.length > 0 && (
        <section
          className="panel"
          style={{ padding: "12px 16px", display: "grid", gap: 10 }}
          aria-label="Sincronización automática en la nube"
        >
          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 10,
            }}
          >
            <div>
              <strong style={{ fontSize: 13 }}>
                ☁️ Guardar automáticamente en la nube al terminar
              </strong>
              <p className="panel-subtitle" style={{ marginTop: 2 }}>
                Si lo activas, los archivos validados se subirán solos a tu carpeta mensual{" "}
                <code>Compresor Pro / AAAA-MM</code> sin duplicados.
              </p>
            </div>
            <select
              className="input"
              style={{ minWidth: 210 }}
              aria-label="Proveedor de subida automática"
              value={autoCloudProvider}
              onChange={(e) => {
                setAutoCloudProvider(e.target.value);
                setAutoCloudStatus(null);
                setAutoCloudLink(null);
              }}
            >
              <option value="">Solo guardar en este equipo</option>
              {connectedClouds.map((c) => (
                <option key={c.provider_id} value={c.provider_id}>
                  Auto-subir a {c.display_name}
                  {c.account_label ? ` (${c.account_label})` : ""}
                </option>
              ))}
            </select>
          </div>
          {autoCloudStatus && (
            <div
              className="alert alert-info"
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: 10,
              }}
            >
              <span>{autoCloudStatus}</span>
              {autoCloudLink && (
                <a
                  href={autoCloudLink}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-secondary btn-sm"
                >
                  Abrir en la nube ↗
                </a>
              )}
            </div>
          )}
        </section>
      )}

      {/* Tarjeta destacada de alto contraste: Vista previa intuitiva de ahorro */}
      {selectionSummary.count > 0 && (() => {
        const pct = selectionSummary.potentialPct ?? 0;
        const hasEstimate = selectionSummary.estimatedCount > 0;
        const finalRatioPct =
          selectionSummary.totalOrig > 0
            ? Math.min(100, Math.max(4, Math.round((selectionSummary.totalEstimated / selectionSummary.totalOrig) * 100)))
            : 100;
        const friendlyHint = !hasEstimate
          ? "Pulsa «Probar antes» si quieres calcular el ahorro exacto en una copia temporal."
          : pct >= 50
            ? "¡Gran reducción! Tus archivos quedarán súper livianos sin perder calidad."
            : pct >= 15
              ? "Muy buen ahorro manteniendo tus documentos nítidos y originales intactos."
              : pct > 0
                ? "Ahorro ligero manteniendo calidad 100% original."
                : "Estos archivos ya vienen bastante optimizados; tus originales siguen intactos.";

        const goalBadge =
          useGoal === "email"
            ? selectionSummary.totalEstimated <= EMAIL_LIMIT_BYTES
              ? { ok: true, text: "✓ Apto para correo (≤ 25 MB)" }
              : { ok: false, text: "⚠ Supera 25 MB para 1 correo" }
            : useGoal === "portal"
              ? (() => {
                  const selectedDocsList = recentDocuments.filter((d) =>
                    selectedIds.has(d.document_id),
                  );
                  const overPortal = selectedDocsList.filter(
                    (d) => (d.estimate?.estimated_size ?? d.original_size) > PORTAL_LIMIT_BYTES,
                  ).length;
                  return overPortal === 0
                    ? { ok: true, text: "✓ Todos ≤ 5 MB (apto portal web)" }
                    : { ok: false, text: `⚠ ${overPortal} archivo(s) > 5 MB` };
                })()
              : null;

        return (
          <section className="estimate-spotlight" aria-label="Vista previa de ahorro estimado">
            <div className="estimate-spotlight-head">
              <div>
                <div className="estimate-spotlight-kicker">
                  <span>VISTA PREVIA DE AHORRO</span>
                  <span className="estimate-spotlight-pill">
                    {selectionSummary.count} archivo{selectionSummary.count === 1 ? "" : "s"} listo
                    {selectionSummary.count === 1 ? "" : "s"}
                  </span>
                  {goalBadge && (
                    <span
                      className="estimate-spotlight-pill"
                      style={{
                        background: goalBadge.ok
                          ? "rgba(21, 128, 61, 0.32)"
                          : "rgba(180, 83, 9, 0.38)",
                        borderColor: goalBadge.ok
                          ? "rgba(134, 239, 172, 0.45)"
                          : "rgba(253, 230, 138, 0.5)",
                        color: goalBadge.ok ? "#bbf7d0" : "#fef3c7",
                      }}
                    >
                      {goalBadge.text}
                    </span>
                  )}
                </div>
                <h2 className="estimate-spotlight-title">
                  {uiMode === "simple"
                    ? "Así quedarán tus archivos al comprimirlos"
                    : `Análisis y Estimación Previa (${selectionSummary.count} seleccionado${selectionSummary.count === 1 ? "" : "s"})`}
                </h2>
                <p className="estimate-spotlight-sub">{friendlyHint}</p>
              </div>
              <div className="estimate-spotlight-actions">
                <button
                  type="button"
                  className="estimate-btn-secondary"
                  disabled={simulatingBulk || Boolean(activeBatchId)}
                  onClick={() => void handleSimulateSelected()}
                >
                  <IconRefresh />
                  <span>
                    {simulatingBulk
                      ? "Calculando..."
                      : uiMode === "simple"
                        ? "Probar antes"
                        : "Simular (Modo 2)"}
                  </span>
                </button>
                <button
                  type="button"
                  className="estimate-btn-primary"
                  disabled={Boolean(activeBatchId)}
                  onClick={() => void handleStartCompression()}
                >
                  <IconCompress />
                  <span>Comprimir ahora ({selectionSummary.count})</span>
                </button>
              </div>
            </div>

            <div className="estimate-spotlight-grid">
              {/* Comparador visual Antes -> Después */}
              <div className="estimate-compare-box">
                <div className="estimate-before-after">
                  <div className="estimate-size-chip before">
                    <span className="estimate-size-label">Peso actual</span>
                    <strong className="mono">{formatBytes(selectionSummary.totalOrig)}</strong>
                  </div>
                  <div className="estimate-arrow" aria-hidden="true">
                    →
                  </div>
                  <div className="estimate-size-chip after">
                    <span className="estimate-size-label">Peso estimado</span>
                    <strong className="mono">
                      {hasEstimate ? formatBytes(selectionSummary.totalEstimated) : "Por calcular"}
                    </strong>
                  </div>
                </div>

                <div className="estimate-bars">
                  <div className="estimate-bar-row">
                    <span>Antes</span>
                    <div className="estimate-bar-track">
                      <div className="estimate-bar-fill before" style={{ width: "100%" }} />
                    </div>
                  </div>
                  <div className="estimate-bar-row">
                    <span>Después</span>
                    <div className="estimate-bar-track">
                      <div
                        className="estimate-bar-fill after"
                        style={{ width: `${finalRatioPct}%` }}
                      />
                    </div>
                  </div>
                </div>
              </div>

              {/* Bloque heroico de ahorro destacado */}
              <div className="estimate-savings-hero">
                <span className="estimate-savings-label">Ahorro estimado</span>
                <div className="estimate-savings-big mono">
                  {hasEstimate ? `-${pct}%` : "—"}
                </div>
                <div className="estimate-savings-bytes mono">
                  {hasEstimate
                    ? `${formatBytes(selectionSummary.potentialSaved)} menos de espacio`
                    : "Pulsa «Probar antes» para simular"}
                </div>
              </div>
            </div>
          </section>
        );
      })()}

      {/* Panel de procesamiento en vivo (/api/batches) */}
      {(activeBatchId || batchProgress || batchError) && (
        <section className="panel" aria-label="Estado del procesamiento">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">
                Procesamiento en Cola{" "}
                {batchProgress && (
                  <Badge tone={toneForStatus(batchProgress.status)}>
                    {statusLabel(batchProgress.status)}
                  </Badge>
                )}
              </h2>
              <p className="panel-subtitle">
                Tiempo transcurrido: <strong className="mono">{elapsedSec.toFixed(1)}s</strong> ·
                Completados:{" "}
                <strong className="mono">
                  {batchProgress
                    ? `${batchProgress.finished_files} / ${batchProgress.total_files}`
                    : "Iniciando..."}
                </strong>
              </p>
            </div>
            <div className="toolbar">
              {activeBatchId ? (
                <Button variant="danger" size="sm" onClick={() => void handleCancelBatch()}>
                  Cancelar lote
                </Button>
              ) : (
                <>
                  {batchProgress && (batchProgress.counts.completed ?? 0) > 0 && (
                    <a
                      className="btn btn-secondary btn-sm"
                      href={apiClient.getBatchDownloadZipUrl(batchProgress.batch_id)}
                      download
                    >
                      <IconDownload />
                      <span>Descargar lote (.zip)</span>
                    </a>
                  )}
                  <Button variant="primary" size="sm" onClick={onGoToResults}>
                    Ver resultados validados
                  </Button>
                </>
              )}
            </div>
          </div>

          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            {batchError && (
              <div className="alert alert-error" role="alert">
                {batchError}
              </div>
            )}
            <div className="progress-track" role="progressbar" aria-valuenow={batchProgress?.progress_pct ?? 0} aria-valuemin={0} aria-valuemax={100}>
              <div
                className="progress-fill"
                style={{ width: `${batchProgress?.progress_pct ?? 5}%` }}
              />
            </div>

            {batchProgress && batchProgress.jobs.length > 0 && (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Documento</th>
                      <th>Estado</th>
                      <th>Técnica</th>
                      <th>Detalle</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batchProgress.jobs.map((job) => (
                      <tr key={job.job_id}>
                        <td>{job.filename}</td>
                        <td>
                          <Badge tone={toneForStatus(job.status)}>
                            {statusLabel(job.status)}
                          </Badge>
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {job.technique}
                        </td>
                        <td style={{ fontSize: 12, color: "var(--color-text-muted)" }}>
                          {job.error ??
                            (job.warnings && job.warnings.length > 0
                              ? job.warnings[0]
                              : job.status === "completed"
                                ? "Validado y publicado"
                                : "—")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Cola limpia de documentos cargados en las últimas 24 h (oculta si está vacía) */}
      {recentDocuments.length > 0 && (
        <section className="panel">
          <div className="panel-header">
            <div>
              <h2 className="panel-title">
                Cola activa — últimas 24 h ({recentDocuments.length})
              </h2>
              <p className="panel-subtitle">
                Solo se muestran documentos cargados recientemente. El historial completo permanece
                en <strong>Historial</strong> hasta que decidas eliminarlo.
              </p>
            </div>
            <div className="toolbar">
              <Button
                variant="ghost"
                size="sm"
                onClick={() => dismissFromQueue(recentDocuments.map((d) => d.document_id))}
                title="Oculta esta cola temporal sin borrar los registros del Historial"
              >
                Limpiar vista
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setShowAdvanced((v) => !v)}
                aria-expanded={showAdvanced}
              >
                {showAdvanced ? "Ocultar opciones" : "Opciones avanzadas"}
              </Button>
              <Button
                variant="secondary"
                disabled={selectedIds.size === 0 || simulatingBulk || Boolean(activeBatchId)}
                onClick={() => void handleSimulateSelected()}
              >
                <IconRefresh />
                <span>{simulatingBulk ? "Simulando..." : "Simular (Modo 2)"}</span>
              </Button>
              <Button
                variant="primary"
                disabled={selectedIds.size === 0 || Boolean(activeBatchId)}
                onClick={() => void handleStartCompression()}
              >
                <IconCompress />
                <span>Comprimir ({selectedIds.size})</span>
              </Button>
            </div>
          </div>

        {/* Panel desplegable de opciones (Ley de Hick-Hyman) */}
        {showAdvanced && (
          <div
            style={{
              padding: "14px 20px",
              background: "var(--color-bg)",
              borderBottom: "1px solid var(--color-border)",
              display: "flex",
              gap: 20,
              flexWrap: "wrap",
              alignItems: "center",
            }}
          >
            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
              <input
                type="checkbox"
                checked={preferences.preserveMetadata}
                onChange={(e) =>
                  onUpdatePreferences({ ...preferences, preserveMetadata: e.target.checked })
                }
              />
              Preservar metadatos (EXIF, ICC, propiedades)
            </label>

            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
              <input
                type="checkbox"
                checked={preferences.allowLossy}
                onChange={(e) => {
                  if (e.target.checked) {
                    setConfirmLossyOpen(true);
                  } else {
                    onUpdatePreferences({ ...preferences, allowLossy: false });
                  }
                }}
              />
              Permitir optimización con pérdida (Lossy)
            </label>

            <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13 }}>
              <span>Usuario auditoría:</span>
              <input
                className="input"
                style={{ minHeight: 32, width: 160 }}
                value={preferences.actor}
                onChange={(e) =>
                  onUpdatePreferences({ ...preferences, actor: e.target.value || "local_user" })
                }
              />
            </label>
          </div>
        )}

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: 40 }}>
                  <input
                    type="checkbox"
                    aria-label="Seleccionar todos los archivos compatibles"
                    checked={
                      selectableDocs.length > 0 && selectedIds.size === selectableDocs.length
                    }
                    onChange={toggleSelectAll}
                  />
                </th>
                <th>Archivo</th>
                <th>Formato real</th>
                <th className="text-right">Original</th>
                <th className="text-right">Estimado</th>
                <th className="text-right">Ahorro est.</th>
                <th>Técnica</th>
                <th>Riesgo / Confianza</th>
              </tr>
            </thead>
            <tbody>
              {recentDocuments.map((doc) => {
                  const est = doc.estimate;
                  const isSimulating = simulatingId === doc.document_id;
                  return (
                    <tr key={doc.document_id}>
                      <td>
                        <input
                          type="checkbox"
                          disabled={!doc.lossless_supported}
                          checked={selectedIds.has(doc.document_id)}
                          aria-label={`Seleccionar ${doc.filename}`}
                          onChange={() => toggleOne(doc.document_id)}
                        />
                      </td>
                      <td>
                        <div style={{ fontWeight: 600 }}>{doc.filename}</div>
                        {doc.blockers.length > 0 && (
                          <div style={{ fontSize: 12, color: "var(--color-error)", marginTop: 2 }}>
                            {uiMode === "simple"
                              ? friendlyWarningMessage(doc.blockers[0])
                              : doc.blockers[0]}
                          </div>
                        )}
                      </td>
                      <td>
                        <span className="mono" style={{ textTransform: "uppercase", fontSize: 12 }}>
                          {doc.detected_format}
                        </span>
                      </td>
                      <td className="text-right mono">{formatBytes(doc.original_size)}</td>
                      <td className="text-right mono">
                        {isSimulating
                          ? "Simulando..."
                          : est && est.estimated_size !== null
                            ? formatBytes(est.estimated_size)
                            : "Sin estimar"}
                      </td>
                      <td className="text-right mono">
                        {est && est.saved_bytes !== null
                          ? `${formatBytes(est.saved_bytes)} (${est.reduction_pct ?? 0}%)`
                          : "—"}
                      </td>
                      <td
                        className={uiMode === "technical" ? "mono" : undefined}
                        style={{ fontSize: 12 }}
                        title={est?.technique ?? "none"}
                      >
                        {uiMode === "simple"
                          ? friendlyTechniqueLabel(est?.technique)
                          : (est?.technique ?? "none")}
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
                          <Badge tone={toneForStatus(doc.risk_level)}>
                            {riskLabel(doc.risk_level)}
                          </Badge>
                          <Badge tone={toneForStatus(est?.confidence ?? "unknown")}>
                            {confidenceLabel(est?.confidence ?? "unknown")}
                          </Badge>
                          <button
                            type="button"
                            className="btn btn-ghost btn-sm"
                            onClick={() => dismissFromQueue([doc.document_id])}
                            title="Quitar de la cola visible"
                            aria-label={`Quitar ${doc.filename} de la cola`}
                            style={{ padding: "2px 6px" }}
                          >
                            ✕
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
        </div>
      </section>
      )}

      {/* Barra de Acción Sticky (Ley de Fitts: acción principal grande y de 1 clic) */}
      {(selectedIds.size > 0 || (batchProgress && !activeBatchId)) && (
        <div className="action-dock" role="region" aria-label="Barra de acción rápida">
          {batchProgress && !activeBatchId && (batchProgress.counts.completed ?? 0) > 0 ? (
            <>
              <div className="action-dock-meta">
                <span className="action-dock-title">
                  Lote validado: {batchProgress.counts.completed} archivo(s) listos
                </span>
                <span className="action-dock-sub">
                  Incluye manifiesto SHA-256 de integridad dentro del archivo ZIP.
                </span>
              </div>
              <div className="toolbar">
                <a
                  className="btn btn-primary btn-lg"
                  href={apiClient.getBatchDownloadZipUrl(batchProgress.batch_id)}
                  download
                >
                  <IconDownload />
                  <span>Descargar lote validado (.zip)</span>
                </a>
                <Button variant="secondary" onClick={onGoToResults}>
                  Ver tabla de resultados
                </Button>
              </div>
            </>
          ) : (
            <>
              <div className="action-dock-meta">
                <span className="action-dock-title">
                  {selectedIds.size} documento(s) listo(s) ·{" "}
                  <span className="mono">{formatBytes(selectionSummary.totalOrig)}</span>
                </span>
                <span className="action-dock-sub">
                  Modo {preferences.allowLossy ? "Lossy autorizado" : "Lossless estricto"} ·
                  Originales protegidos
                </span>
              </div>
              <div className="toolbar">
                <Button
                  variant="secondary"
                  disabled={simulatingBulk || Boolean(activeBatchId)}
                  onClick={() => void handleSimulateSelected()}
                >
                  <IconRefresh />
                  <span>{simulatingBulk ? "Simulando..." : "Simular ahorro (Modo 2)"}</span>
                </Button>
                <Button
                  variant="primary"
                  className="btn-lg"
                  disabled={Boolean(activeBatchId)}
                  onClick={() => void handleStartCompression()}
                >
                  <IconCompress />
                  <span>Optimizar y Validar ({selectedIds.size})</span>
                </Button>
              </div>
            </>
          )}
        </div>
      )}

      {/* Ventana automática post-compresión con acciones directas */}
      <PostCompressionModal
        key={batchProgress?.batch_id ?? "idle"}
        open={postModalOpen}
        progress={batchProgress}
        connectedClouds={connectedClouds}
        actor={preferences.actor}
        autoCloudStatus={autoCloudStatus}
        autoCloudLink={autoCloudLink}
        onClose={() => {
          setPostModalOpen(false);
          if (batchProgress) {
            dismissFromQueue(batchProgress.jobs.map((j) => j.document_id));
          }
          setSelectedIds(new Set());
        }}
        onGoToResults={onGoToResults}
        onAfterClear={() => {
          void onBatchCompleted();
        }}
      />

      {/* Modal detallado para resultado de Auto-Sync */}
      <CloudUploadResultModal
        outcome={autoCloudOutcome}
        onClose={() => setAutoCloudOutcome(null)}
      />

      {/* Modal de prevención de errores para Lossy */}
      <Modal
        open={confirmLossyOpen}
        title="Confirmar autorización de modo Lossy"
        onClose={() => setConfirmLossyOpen(false)}
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmLossyOpen(false)}>
              Mantener Lossless estricto
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                onUpdatePreferences({ ...preferences, allowLossy: true });
                setUseGoal("whatsapp");
                try {
                  window.localStorage.setItem(GOAL_STORAGE_KEY, "whatsapp");
                } catch {
                  // ignore
                }
                setConfirmLossyOpen(false);
              }}
            >
              Autorizar Lossy en esta sesión
            </Button>
          </>
        }
      >
        <div className="alert alert-warning">
          <span>
            <strong>Advertencia de integridad:</strong> El modo Lossy permite recodificación con
            pérdida en formatos como JPEG, MP3/AAC o Video. Los archivos originales permanecerán
            intactos en <code>originals/</code>, pero los resultados optimizados no serán idénticos
            píxel a píxel.
          </span>
        </div>
        <p style={{ fontSize: 14, color: "var(--color-text-secondary)" }}>
          Para documentos contables, contratos, planos o archivo legal se recomienda mantener el
          modo <strong>Lossless estricto</strong>.
        </p>
      </Modal>
    </>
  );
}
