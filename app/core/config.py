"""Configuración tipada y centralizada del sistema."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_max_workers() -> int:
    cpu_count = os.cpu_count() or 2
    return max(1, min(cpu_count - 1, 4))


class Settings(BaseSettings):
    """Configuración global validada mediante Pydantic Settings.

    Soporta sobreescritura por variables de entorno con prefijo ``COMPRESOR_``.
    """

    model_config = SettingsConfigDict(
        env_prefix="COMPRESOR_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Compresor Documental Universal Pro"
    environment: str = Field(default="development", pattern="^(development|testing|production)$")
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=False)

    # Directorios de almacenamiento separados estrictamente
    data_dir: Path = Field(default_factory=lambda: Path("data"))
    originals_dir: Path | None = None
    staging_dir: Path | None = None
    processed_dir: Path | None = None
    db_dir: Path | None = None
    reports_dir: Path | None = None
    logs_dir: Path | None = None

    # Base de datos (SQLite local por defecto; compatible con PostgreSQL)
    database_url: str | None = None
    db_echo: bool = False

    # Límites de seguridad y recursos
    max_file_size_mb: int = Field(default=2048, ge=1)
    max_files_per_upload: int = Field(default=100, ge=1, le=1000)
    max_batch_upload_mb: int = Field(default=1024, ge=1)
    max_archive_depth: int = Field(default=5, ge=1, le=20)
    max_compression_ratio: float = Field(default=100.0, ge=2.0)
    max_uncompressed_archive_mb: int = Field(default=4096, ge=1)
    max_archive_entries: int = Field(default=50_000, ge=1)
    streaming_chunk_bytes: int = Field(default=262_144, ge=4096)

    # Límites de CPU, RAM y ejecución
    max_workers: int = Field(default_factory=_default_max_workers, ge=1, le=64)
    max_ram_per_worker_mb: int = Field(default=512, ge=64)
    job_timeout_seconds: int = Field(default=300, ge=5)
    upload_rate_limit_per_minute: int = Field(default=120, ge=1)

    # Políticas de compresión por defecto
    allow_lossy_by_default: bool = Field(default=False)
    preserve_metadata_by_default: bool = Field(default=True)
    delete_originals_automatically: bool = Field(default=False)

    # Conectores opcionales de almacenamiento en la nube (deshabilitados por defecto)
    cloud_timeout_seconds: float = Field(default=60.0, ge=5.0, le=600.0)
    cloud_max_retries: int = Field(default=2, ge=0, le=5)
    cloud_chunk_size_bytes: int = Field(default=5 * 1024 * 1024, ge=262_144)

    # Google Drive OAuth 2.0 (scope mínimo: drive.file)
    gdrive_client_id: str | None = None
    gdrive_client_secret: str | None = None
    gdrive_redirect_uri: str = "http://127.0.0.1:8000/api/cloud/gdrive/callback"
    gdrive_folder_name: str = "Compresor Pro"
    gdrive_read_all_files: bool = True

    # Microsoft OneDrive / Graph API OAuth 2.0 (AppFolder + lectura opcional de todo OneDrive)
    onedrive_client_id: str | None = None
    onedrive_client_secret: str | None = None
    onedrive_tenant_id: str = "common"
    onedrive_redirect_uri: str = "http://127.0.0.1:8000/api/cloud/onedrive/callback"
    onedrive_folder_name: str = "Compresor Pro"
    onedrive_read_all_files: bool = True

    # Almacenamiento S3 compatible (AWS S3 / MinIO / Cloudflare R2)
    s3_endpoint_url: str | None = None
    s3_region: str = "us-east-1"
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_prefix: str = "compresor-pro/processed"

    # Autenticación obligatoria por correo (Google / Outlook), 2FA y envío automático SMTP
    auth_enabled: bool = False
    auth_require_2fa: bool = True
    auth_session_secret: str | None = None
    auth_session_ttl_hours: int = Field(default=720, ge=720, le=8760)
    auth_otp_ttl_seconds: int = Field(default=300, ge=60, le=1800)
    auth_otp_max_attempts: int = Field(default=5, ge=3, le=10)
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_use_tls: bool = True
    smtp_use_ssl: bool = False
    smtp_timeout_seconds: float = Field(default=15.0, ge=3.0, le=60.0)

    @field_validator("delete_originals_automatically")
    @classmethod
    def _never_auto_delete_originals(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "Por política obligatoria de integridad documental, "
                "delete_originals_automatically no puede activarse."
            )
        return value

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        normalized = value.upper()
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in valid:
            raise ValueError(f"log_level inválido: {value}. Valores permitidos: {sorted(valid)}")
        return normalized

    @property
    def resolved_originals_dir(self) -> Path:
        return (self.originals_dir or (self.data_dir / "originals")).resolve()

    @property
    def resolved_staging_dir(self) -> Path:
        return (self.staging_dir or (self.data_dir / "staging_temp")).resolve()

    @property
    def resolved_processed_dir(self) -> Path:
        return (self.processed_dir or (self.data_dir / "processed")).resolve()

    @property
    def resolved_db_dir(self) -> Path:
        return (self.db_dir or (self.data_dir / "db")).resolve()

    @property
    def resolved_reports_dir(self) -> Path:
        return (self.reports_dir or (self.data_dir / "reports")).resolve()

    @property
    def resolved_logs_dir(self) -> Path:
        return (self.logs_dir or (self.data_dir / "logs")).resolve()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        db_file = self.resolved_db_dir / "compressor.db"
        return f"sqlite:///{db_file.as_posix()}"

    @property
    def max_file_size_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def max_batch_upload_bytes(self) -> int:
        return self.max_batch_upload_mb * 1024 * 1024

    @property
    def max_uncompressed_archive_bytes(self) -> int:
        return self.max_uncompressed_archive_mb * 1024 * 1024
