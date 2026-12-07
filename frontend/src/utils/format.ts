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
    supported_lossless: "Calidad original (sin pérdida)",
    supported_container_only: "Empaquetado seguro",
    partial_optional_plugin: "Plugin opcional",
    proprietary_readonly: "Formato propietario (protegido)",
    crypto_protected: "Archivo de seguridad (protegido)",
    unsupported: "No compatible",
  };
  return map[support] ?? support;
}

export function friendlyTechniqueLabel(technique: string | null | undefined): string {
  if (!technique || technique === "none") return "No modificable";
  const t = technique.toLowerCase();
  if (t.includes("pdf")) return "Optimización PDF sin pérdida";
  if (t.includes("ooxml") || t.includes("docx") || t.includes("xlsx") || t.includes("pptx")) {
    return "Optimización Office (Word/Excel/PPT)";
  }
  if (t.includes("odf") || t.includes("odt") || t.includes("ods") || t.includes("odp")) {
    return "Optimización LibreOffice sin pérdida";
  }
  if (t.includes("oxipng") || t.includes("png")) return "Optimización PNG sin pérdida";
  if (t.includes("mozjpeg") || (t.includes("jpeg") && t.includes("lossless"))) {
    return "Optimización foto JPG sin pérdida";
  }
  if (t.includes("jpeg") && t.includes("lossy")) return "Máximo ahorro foto JPG";
  if (t.includes("webp") && t.includes("lossy")) return "Máximo ahorro imagen WebP";
  if (t.includes("webp")) return "Optimización imagen WebP";
  if (t.includes("tiff")) return "Optimización imagen TIFF sin pérdida";
  if (t.includes("gif")) return "Optimización GIF sin pérdida";
  if (t.includes("zip") || t.includes("gzip") || t.includes("zstd") || t.includes("bz2") || t.includes("xz")) {
    return "Recompresión de archivo comprimido";
  }
  if (t.includes("json") || t.includes("xml") || t.includes("svg")) {
    return "Limpieza de datos estructurados";
  }
  if (t.includes("glb") || t.includes("gltf") || t.includes("dxf") || t.includes("ifc")) {
    return "Optimización plano / modelo 3D";
  }
  return technique;
}

export function friendlyWarningMessage(raw: string): string {
  const lower = raw.toLowerCase();
  if (lower.includes("webp con pérdida")) {
    return "Esta imagen WebP ya está comprimida. Cambia al perfil 'Máximo ahorro' si deseas reducirla más.";
  }
  if (lower.includes("ya óptimo") || lower.includes("no redujo")) {
    return "Este archivo ya estaba en su tamaño mínimo sin perder calidad; se conservó tu original intacto.";
  }
  if (lower.includes("firmado digitalmente")) {
    return "Protegido: tiene firma electrónica y no se tocó para mantener su validez legal.";
  }
  if (lower.includes("cifrado")) {
    return "Protegido con contraseña: no se puede optimizar sin desbloquearlo primero.";
  }
  if (lower.includes("propietario")) {
    return "Formato cerrado propietario: protegido automáticamente para evitar daños.";
  }
  return raw;
}
