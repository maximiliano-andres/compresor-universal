import type {
  AuditRecord,
  AuthMeResponse,
  AuthUserSession,
  BatchProgress,
  BatchSubmitResponse,
  CloudBatchUploadResponse,
  CloudBrowseResult,
  CloudProviderStatus,
  CloudQuotaInfo,
  CloudUploadHistoryEntry,
  CloudUploadResult,
  DashboardSummary,
  DiagnosticLogsResponse,
  EmailLoginResponse,
  Enable2FAResponse,
  FormatsResponse,
  ProcessingResultItem,
  RegisteredDocument,
  StorageCleanupResponse,
  StorageStats,
  TwoFactorChallengeInfo,
  UploadResponse,
  User2FAStatus,
} from "../types/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { credentials: "same-origin", ...init });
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

  getAuthMe: () => requestJson<AuthMeResponse>("/api/auth/me"),

  loginWithEmail: (
    email: string,
    providerId?: "gdrive" | "onedrive" | "email_otp",
    preferOtp = false,
  ) =>
    requestJson<EmailLoginResponse>("/api/auth/login-email", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email,
        provider_id: providerId ?? null,
        prefer_otp: preferOtp,
      }),
    }),

  verify2FA: (challengeId: string, code: string) =>
    requestJson<{ authenticated: boolean; user: AuthUserSession }>("/api/auth/2fa/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ challenge_id: challengeId, code }),
    }),

  resend2FA: (challengeId: string) =>
    requestJson<{ challenge: TwoFactorChallengeInfo }>("/api/auth/2fa/resend", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ challenge_id: challengeId }),
    }),

  logout: () =>
    requestJson<{ logged_out: boolean }>("/api/auth/logout", { method: "POST" }),

  sendSmtpTest: (email?: string) => {
    const query = email?.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
    return requestJson<{ status: string; recipient: string }>(
      `/api/auth/smtp/test${query}`,
      { method: "POST" },
    );
  },

  get2FAStatus: (email?: string) => {
    const query = email?.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
    return requestJson<User2FAStatus>(`/api/auth/2fa/status${query}`);
  },

  enable2FA: (email?: string) => {
    const query = email?.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
    return requestJson<Enable2FAResponse>(`/api/auth/2fa/enable${query}`, { method: "POST" });
  },

  regenerate2FABackupCodes: (email?: string) => {
    const query = email?.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
    return requestJson<Enable2FAResponse>(`/api/auth/2fa/backup-codes/regenerate${query}`, {
      method: "POST",
    });
  },

  disable2FA: (email?: string) => {
    const query = email?.trim() ? `?email=${encodeURIComponent(email.trim())}` : "";
    return requestJson<{ status: User2FAStatus }>(`/api/auth/2fa/disable${query}`, {
      method: "POST",
    });
  },

  getDashboard: () => requestJson<DashboardSummary>("/api/dashboard"),

  getDocuments: (limit = 200) =>
    requestJson<RegisteredDocument[]>(`/api/documents?limit=${limit}`),

  deleteDocuments: (documentIds: string[], actor: string) =>
    requestJson<{ deleted_count: number; deleted_document_ids: string[] }>(
      "/api/documents/delete",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ document_ids: documentIds, actor }),
      },
    ),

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

  clearResults: (jobIds: string[], actor: string) =>
    requestJson<{ cleared_count: number; freed_bytes: number; cleared_job_ids: string[] }>(
      "/api/results/clear",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job_ids: jobIds, actor }),
      },
    ),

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

  getDownloadUrl: (jobId: string, prefix?: string) => {
    const base = `/api/results/${encodeURIComponent(jobId)}/download`;
    if (prefix?.trim()) {
      return `${base}?prefix=${encodeURIComponent(prefix.trim())}`;
    }
    return base;
  },

  getPreviewImageUrl: (jobId: string, version: "original" | "processed") =>
    `/api/results/${encodeURIComponent(jobId)}/preview?version=${version}`,

  getPreviewPdfUrl: (jobId: string) =>
    `/api/results/${encodeURIComponent(jobId)}/preview-pdf`,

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

  getCloudQuotas: (actor = "local_user") =>
    requestJson<CloudQuotaInfo[]>(
      `/api/cloud/quotas?actor=${encodeURIComponent(actor)}`,
    ),

  getCloudUploads: (actor = "local_user") =>
    requestJson<Record<string, CloudUploadHistoryEntry[]>>(
      `/api/cloud/uploads?actor=${encodeURIComponent(actor)}`,
    ),

  browseCloudProvider: (
    providerId: string,
    folderId?: string,
    search?: string,
    actor = "local_user",
  ) => {
    const params = new URLSearchParams({ actor });
    if (folderId) params.set("folder_id", folderId);
    if (search?.trim()) params.set("search", search.trim());
    return requestJson<CloudBrowseResult>(
      `/api/cloud/${encodeURIComponent(providerId)}/browse?${params.toString()}`,
    );
  },

  importCloudDocument: (providerId: string, remoteId: string, actor = "local_user") =>
    requestJson<{ provider_id: string; document: RegisteredDocument }>(
      `/api/cloud/${encodeURIComponent(providerId)}/import/${encodeURIComponent(remoteId)}?actor=${encodeURIComponent(actor)}`,
      { method: "POST" },
    ),

  uploadBatchToCloud: (
    providerId: string,
    jobIds: string[],
    asZip: boolean,
    actor = "local_user",
    filenamePrefix?: string,
  ) =>
    requestJson<CloudBatchUploadResponse>(
      `/api/cloud/${encodeURIComponent(providerId)}/upload-batch`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_ids: jobIds,
          as_zip: asZip,
          actor,
          filename_prefix: filenamePrefix?.trim() || undefined,
        }),
      },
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

  downloadResultsZip: async (jobIds: string[], filenamePrefix?: string): Promise<Blob> => {
    const response = await fetch("/api/results/download-zip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_ids: jobIds,
        filename_prefix: filenamePrefix?.trim() || undefined,
      }),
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
