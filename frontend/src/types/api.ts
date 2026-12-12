export interface HostTelemetry {
  cpu_percent: number;
  ram_percent: number;
  ram_used_mb: number;
  ram_total_mb: number;
  process_rss_mb: number;
}

export interface RecentActivityItem {
  operation_id: string;
  timestamp_utc: string;
  actor: string;
  file_path: string | null;
  detected_format: string | null;
  action: string;
  technique: string | null;
  outcome: string;
}

export interface DashboardSummary {
  total_documents_registered: number;
  total_processed_jobs: number;
  successful_operations: number;
  failed_operations: number;
  original_bytes: number;
  final_bytes: number;
  saved_bytes: number;
  original_gb: number;
  final_gb: number;
  saved_gb: number;
  average_reduction_pct: number;
  telemetry: HostTelemetry;
  recent_activity: RecentActivityItem[];
}

export interface DocumentEstimate {
  mode: string;
  estimated_size: number | null;
  saved_bytes: number | null;
  reduction_pct: number | null;
  estimated_duration_sec?: number | null;
  technique: string;
  risk_level: string;
  confidence: string;
  notes?: string[];
}

export interface RegisteredDocument {
  document_id: string;
  filename: string;
  original_size: number;
  registered_at?: string;
  declared_ext: string;
  detected_format: string;
  mime_type: string;
  support_status: string;
  is_encrypted: boolean;
  is_corrupted: boolean;
  sha256_original: string;
  lossless_supported: boolean;
  risk_level: string;
  blockers: string[];
  warnings?: string[];
  estimate: DocumentEstimate | null;
}

export interface UploadResponse {
  registered: RegisteredDocument[];
  errors: Array<{ filename: string; error: string }>;
}

export interface BatchSubmitResponse {
  batch_id: string;
  queued_jobs: number;
  skipped_duplicates: number;
  job_ids: string[];
}

export interface BatchJobDetail {
  job_id: string;
  document_id: string;
  filename: string;
  status: string;
  technique: string;
  retry_count: number;
  warnings?: string[];
  error: string | null;
}

export interface BatchProgress {
  batch_id: string;
  name: string;
  status: string;
  total_files: number;
  finished_files: number;
  progress_pct: number;
  counts: Record<string, number>;
  jobs: BatchJobDetail[];
}

export interface ProcessingResultItem {
  job_id: string;
  document_id: string;
  filename: string;
  detected_format: string;
  status: string;
  original_size: number;
  final_size: number;
  saved_bytes: number;
  reduction_pct: number;
  sha256_original: string;
  sha256_output: string | null;
  validation_passed: boolean;
  technique: string;
  downloadable: boolean;
  completed_at: string;
  warnings?: string[];
  error: string | null;
}

export interface AuditRecord {
  operation_id: string;
  timestamp_utc: string;
  actor: string;
  document_id: string | null;
  job_id: string | null;
  file_path: string | null;
  detected_format: string | null;
  action: string;
  technique: string | null;
  outcome: string;
  hash_before: string | null;
  hash_after: string | null;
  warnings: string[];
  errors: string[];
  metadata: Record<string, unknown>;
}

export interface FormatCapability {
  format_id: string;
  category: string;
  mime_type: string;
  extensions: string[];
  support_status: string;
  lossless_supported: boolean;
  adapter_registered: boolean;
  description: string;
}

export interface FormatsResponse {
  ffmpeg_available: boolean;
  total_formats: number;
  formats: FormatCapability[];
}

export interface SessionPreferences {
  actor: string;
  preserveMetadata: boolean;
  allowLossy: boolean;
}

export interface DiagnosticLogEntry {
  timestamp?: string;
  level?: string;
  event?: string;
  resultado?: string;
  resumen?: string;
  ubicacion?: string;
  module_folder?: string;
  detected_format?: string;
  file_path?: string;
  error?: string;
  raw?: string;
}

export interface DiagnosticLogsResponse {
  source: "all" | "errors";
  log_file: string;
  count: number;
  entries: DiagnosticLogEntry[];
}

export interface StorageDirStat {
  files: number;
  bytes: number;
}

export interface StorageStats {
  originals: StorageDirStat;
  processed: StorageDirStat;
  staging_temp: StorageDirStat;
  logs: StorageDirStat;
  total_bytes: number;
}

export interface StorageCleanupResponse {
  target: string;
  removed_files: number;
  freed_bytes: number;
  stats: StorageStats;
}

export interface CloudProviderStatus {
  provider_id: string;
  display_name: string;
  auth_type: "oauth2" | "sigv4";
  configured: boolean;
  connected: boolean;
  account_label: string | null;
  target_location: string;
  required_env_vars: string[];
  notes: string;
}

export interface CloudQuotaInfo {
  provider_id: string;
  available: boolean;
  used_bytes: number;
  total_bytes: number;
  free_bytes: number;
  used_pct: number;
}

export interface CloudUploadResult {
  provider_id: string;
  remote_id: string;
  remote_path: string;
  filename: string;
  uploaded_bytes: number;
  sha256_local: string;
  duration_ms: number;
  web_url?: string | null;
  deduplicated?: boolean;
}

export interface CloudUploadHistoryEntry {
  provider_id: string;
  remote_id: string;
  remote_path: string;
  filename: string;
  uploaded_bytes: number;
  sha256_local: string;
  web_url?: string | null;
  uploaded_at: string;
}

export interface CloudBatchUploadResponse {
  provider_id: string;
  mode: "files" | "zip";
  uploaded: CloudUploadResult[];
  errors: Array<{ job_id: string; error: string }>;
}

export interface CloudRemoteItem {
  id: string;
  name: string;
  is_folder: boolean;
  mime_type: string;
  size_bytes: number;
  modified_at?: string | null;
  web_url?: string | null;
}

export interface CloudBrowseResult {
  provider_id: string;
  accessible: boolean;
  folder_id?: string | null;
  folder_name: string;
  items: CloudRemoteItem[];
  scope_note: string;
  error_message?: string | null;
}

export interface AuthUserSession {
  email: string;
  provider_id: string;
  verified_2fa: boolean;
  logged_in_at: string;
  expires_at: number;
}

export interface AuthOAuthProviderInfo {
  provider_id: string;
  display_name: string;
  configured: boolean;
  connected: boolean;
  account_label: string | null;
}

export interface AuthMeResponse {
  auth_enabled: boolean;
  require_2fa: boolean;
  smtp_configured: boolean;
  authenticated: boolean;
  user: AuthUserSession | null;
  oauth_providers: AuthOAuthProviderInfo[];
}

export interface TwoFactorChallengeInfo {
  challenge_id: string;
  masked_email: string;
  provider_id: string;
  expires_in_seconds: number;
}

export interface EmailLoginResponse {
  mode: "oauth" | "otp_required";
  provider_id?: string;
  auth_url?: string;
  challenge?: TwoFactorChallengeInfo;
}

export interface User2FAStatus {
  email: string;
  enabled: boolean;
  smtp_configured: boolean;
  backup_codes_remaining: number;
  backup_codes_total: number;
  enabled_at: string | null;
  updated_at: string | null;
}

export interface Enable2FAResponse {
  status: User2FAStatus;
  backup_codes: string[];
  email_sent: boolean;
}
