import type {
  AuditRecord,
  BatchProgress,
  BatchSubmitResponse,
  CloudProviderStatus,
  CloudUploadResult,
  DashboardSummary,
  DiagnosticLogsResponse,
  FormatsResponse,
  ProcessingResultItem,
  RegisteredDocument,
  StorageCleanupResponse,
  StorageStats,
  UploadResponse,
} from "../types/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    let detail = `Error HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) detail = errBody.detail;
    } catch {
      // keep fallback message
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const apiClient = {
  getHealth: () => requestJson<{ status: string; app: string }>("/api/health"),

  getDashboard: () => requestJson<DashboardSummary>("/api/dashboard"),

  getDocuments: (limit = 200) =>
    requestJson<RegisteredDocument[]>(`/api/documents?limit=${limit}`),

  uploadFiles: async (files: File[], actor: string): Promise<UploadResponse> => {
    const form = new FormData();
    for (const file of files) {
      form.append("files", file);
    }
    const params = new URLSearchParams({ actor });
    return requestJson<UploadResponse>(`/api/files/upload?${params.toString()}`, {
      method: "POST",
      body: form,
    });
  },

  simulateDocument: (documentId: string, actor: string) => {
    const params = new URLSearchParams({ mode: "simulation", actor });
    return requestJson<RegisteredDocument>(
      `/api/files/estimate/${encodeURIComponent(documentId)}?${params.toString()}`,
      { method: "POST" },
    );
  },

  submitBatch: (payload: {
    document_ids: string[];
    allow_lossy: boolean;
    preserve_metadata: boolean;
    actor: string;
  }) =>
    requestJson<BatchSubmitResponse>("/api/batches/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  getBatchProgress: (batchId: string) =>
    requestJson<BatchProgress>(`/api/batches/${encodeURIComponent(batchId)}`),

  cancelBatch: (batchId: string, actor: string) => {
    const params = new URLSearchParams({ actor });
    return requestJson<{ batch_id: string; cancelled: boolean }>(
      `/api/batches/${encodeURIComponent(batchId)}/cancel?${params.toString()}`,
      { method: "POST" },
    );
  },

  getResults: (limit = 200) =>
    requestJson<ProcessingResultItem[]>(`/api/results?limit=${limit}`),

  getAudit: (filters: {
    actor?: string;
    detected_format?: string;
    outcome?: string;
    action?: string;
    limit?: number;
  }) => {
    const params = new URLSearchParams();
    if (filters.actor) params.set("actor", filters.actor);
    if (filters.detected_format) params.set("detected_format", filters.detected_format);
    if (filters.outcome) params.set("outcome", filters.outcome);
    if (filters.action) params.set("action", filters.action);
    params.set("limit", String(filters.limit ?? 500));
    return requestJson<AuditRecord[]>(`/api/audit?${params.toString()}`);
  },

  getFormats: () => requestJson<FormatsResponse>("/api/formats"),

  getLogs: (source: "all" | "errors" = "errors", limit = 150) =>
    requestJson<DiagnosticLogsResponse>(`/api/logs?source=${source}&limit=${limit}`),

  getDownloadUrl: (jobId: string) =>
    `/api/results/${encodeURIComponent(jobId)}/download`,

  getPreviewImageUrl: (jobId: string, version: "original" | "processed") =>
    `/api/results/${encodeURIComponent(jobId)}/preview?version=${version}`,

  getStorageStats: () => requestJson<StorageStats>("/api/storage/stats"),

  cleanupStorage: (target: "staging" | "processed" | "all_safe", actor: string) =>
    requestJson<StorageCleanupResponse>("/api/storage/cleanup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target, confirm: true, actor }),
    }),

  getCloudProviders: (actor = "local_user") =>
    requestJson<CloudProviderStatus[]>(
      `/api/cloud/providers?actor=${encodeURIComponent(actor)}`,
    ),

  getCloudAuthUrl: (providerId: string, email?: string, actor = "local_user") => {
    const params = new URLSearchParams({ actor });
    if (email?.trim()) params.set("email", email.trim());
    return requestJson<{ provider_id: string; auth_url: string }>(
      `/api/cloud/${encodeURIComponent(providerId)}/auth-url?${params.toString()}`,
    );
  },

  disconnectCloudProvider: (providerId: string, actor: string) =>
    requestJson<CloudProviderStatus>(
      `/api/cloud/${encodeURIComponent(providerId)}/disconnect?actor=${encodeURIComponent(actor)}`,
      { method: "POST" },
    ),

  uploadResultToCloud: (providerId: string, jobId: string, actor: string) =>
    requestJson<CloudUploadResult>(
      `/api/cloud/${encodeURIComponent(providerId)}/upload/${encodeURIComponent(jobId)}?actor=${encodeURIComponent(actor)}`,
      { method: "POST" },
    ),

  getBatchStreamUrl: (batchId: string) =>
    `/api/batches/${encodeURIComponent(batchId)}/stream`,

  getBatchDownloadZipUrl: (batchId: string) =>
    `/api/batches/${encodeURIComponent(batchId)}/download-zip`,

  downloadResultsZip: async (jobIds: string[]): Promise<Blob> => {
    const response = await fetch("/api/results/download-zip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_ids: jobIds }),
    });
    if (!response.ok) {
      let detail = `Error HTTP ${response.status}`;
      try {
        const body = (await response.json()) as { detail?: string };
        if (body.detail) detail = body.detail;
      } catch {
        // ignore
      }
      throw new Error(detail);
    }
    return response.blob();
  },

  getAuditExportUrl: (format: "csv" | "json", filters?: {
    actor?: string;
    detected_format?: string;
    outcome?: string;
  }) => {
    const params = new URLSearchParams({ format });
    if (filters?.actor) params.set("actor", filters.actor);
    if (filters?.detected_format) params.set("detected_format", filters.detected_format);
    if (filters?.outcome) params.set("outcome", filters.outcome);
    return `/api/audit/export?${params.toString()}`;
  },
};
