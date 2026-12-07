export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "Sin estimar";
  if (bytes === 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let idx = 0;
  let value = bytes;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value.toFixed(idx === 0 ? 0 : 2)} ${units[idx]}`;
}

export function shortHash(hash: string | null | undefined): string {
  if (!hash) return "—";
  return `${hash.slice(0, 12)}…`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString("es-ES", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function statusLabel(status: string): string {
  const map: Record<string, string> = {
    pending: "Pendiente",
    analyzing: "Analizando",
    estimating: "Estimando",
    running: "Procesando",
    validating: "Validando",
    completed: "Completado",
    published: "Publicado",
    skipped: "Ya óptimo",
    skipped_already_optimal: "Ya óptimo",
    failed: "Error",
    rejected_validation: "Rechazado",
    cancelled: "Cancelado",
    blocked: "Bloqueado",
    ready: "Listo",
    simulated: "Simulado",
    completed_with_errors: "Parcial",
  };
  return map[status] ?? status;
}

export function riskLabel(risk: string): string {
  const map: Record<string, string> = {
    low: "Bajo",
    medium: "Medio",
    high: "Alto",
    blocked: "Bloqueado",
  };
  return map[risk] ?? risk;
}

export function confidenceLabel(confidence: string): string {
  const map: Record<string, string> = {
    high: "Alta",
    medium: "Media",
    low: "Baja",
    unknown: "Sin estimar",
  };
  return map[confidence] ?? confidence;
}

export function supportLabel(support: string): string {
  const map: Record<string, string> = {
    supported_lossless: "Lossless nativo",
    supported_container_only: "Contenedor",
    partial_optional_plugin: "Plugin opcional",
    proprietary_readonly: "Propietario (solo lectura)",
    crypto_protected: "Criptográfico (protegido)",
    unsupported: "No soportado",
  };
  return map[support] ?? support;
}
