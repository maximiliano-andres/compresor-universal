"""Contratos base y jerarquía de excepciones para almacenamiento en la nube."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from pydantic import Field

from app.core.exceptions import StorageError
from app.core.models import FrozenModel


class CloudStorageError(StorageError):
    """Error base para operaciones de almacenamiento en la nube."""

    def __init__(
        self,
        message: str,
        *,
        provider: str,
        code: str = "cloud_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.code = code
        self.retryable = retryable


class CloudNotConfiguredError(CloudStorageError):
    """Faltan credenciales o variables de entorno del proveedor."""


class CloudAuthenticationError(CloudStorageError):
    """Token ausente, expirado, revocado o estado CSRF inválido."""


class CloudTransferError(CloudStorageError):
    """Error de red, timeout, cuota o transferencia de archivo."""


class CloudProviderStatus(FrozenModel):
    """Estado público y seguro (sin secretos) de un proveedor de almacenamiento."""

    provider_id: str
    display_name: str
    auth_type: str  # oauth2 | sigv4
    configured: bool
    connected: bool
    account_label: str | None = None
    target_location: str
    required_env_vars: tuple[str, ...] = ()
    notes: str = ""


class CloudQuotaInfo(FrozenModel):
    """Resumen de espacio usado y disponible en la cuenta de nube del usuario."""

    provider_id: str
    available: bool = False
    used_bytes: int = Field(default=0, ge=0)
    total_bytes: int = Field(default=0, ge=0)
    free_bytes: int = Field(default=0, ge=0)
    used_pct: float = Field(default=0.0, ge=0.0, le=100.0)


class CloudRemoteItem(FrozenModel):
    """Carpeta o documento remoto visible dentro del proveedor de nube conectado."""

    id: str
    name: str
    is_folder: bool = False
    mime_type: str = ""
    size_bytes: int = Field(default=0, ge=0)
    modified_at: str | None = None
    web_url: str | None = None


class CloudBrowseResult(FrozenModel):
    """Resultado seguro al explorar carpetas/archivos de Drive u OneDrive."""

    provider_id: str
    accessible: bool
    folder_id: str | None = None
    folder_name: str = ""
    items: tuple[CloudRemoteItem, ...] = ()
    scope_note: str = ""
    error_message: str | None = None


class CloudUploadResult(FrozenModel):
    """Resultado verificable de subir un archivo validado a la nube."""

    provider_id: str
    remote_id: str
    remote_path: str
    filename: str
    uploaded_bytes: int = Field(ge=0)
    sha256_local: str
    duration_ms: float = Field(ge=0.0)
    web_url: str | None = None
    deduplicated: bool = False


class CloudStorageProvider(ABC):
    """Interfaz común implementada de forma independiente por cada proveedor cloud."""

    @property
    @abstractmethod
    def provider_id(self) -> str:
        """Identificador estable del proveedor (ej. ``gdrive``, ``onedrive``, ``s3``)."""

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Nombre legible para la interfaz de usuario."""

    @abstractmethod
    def get_status(self, *, actor: str = "local_user") -> CloudProviderStatus:
        """Devuelve el estado de configuración y conexión del usuario sin exponer secretos."""

    def get_quota(self, *, actor: str = "local_user") -> CloudQuotaInfo:
        """Consulta la cuota de almacenamiento de la cuenta si el proveedor la expone."""
        _ = actor
        return CloudQuotaInfo(provider_id=self.provider_id, available=False)

    def list_items(
        self,
        *,
        folder_id: str | None = None,
        search: str | None = None,
        actor: str = "local_user",
    ) -> CloudBrowseResult:
        """Explora carpetas y documentos accesibles si el proveedor lo soporta."""
        _ = (folder_id, search, actor)
        return CloudBrowseResult(
            provider_id=self.provider_id,
            accessible=False,
            error_message=(
                f"No se puede acceder a las carpetas de {self.display_name} desde el explorador."
            ),
        )

    def download_file(
        self,
        *,
        remote_id: str,
        dest_path: Path,
        actor: str = "local_user",
    ) -> tuple[Path, str]:
        """Descarga un documento remoto a ``dest_path`` y devuelve ``(ruta, nombre_original)``."""
        _ = (remote_id, dest_path, actor)
        raise CloudTransferError(
            f"La importación directa no está soportada para {self.display_name}.",
            provider=self.provider_id,
            code="download_not_supported",
        )

    @abstractmethod
    def build_auth_url(self, *, login_hint: str | None = None) -> tuple[str, str]:
        """Genera ``(auth_url, csrf_state)`` para OAuth 2.0 (opcionalmente prellenando correo)."""

    @abstractmethod
    def handle_oauth_callback(
        self,
        *,
        code: str,
        state: str,
        expected_state: str,
        actor: str = "local_user",
    ) -> CloudProviderStatus:
        """Valida CSRF, intercambia código por tokens y guarda credenciales por usuario."""

    @abstractmethod
    def disconnect(self, *, actor: str = "local_user") -> None:
        """Elimina credenciales locales almacenadas para este usuario y proveedor."""

    @abstractmethod
    def upload_file(
        self,
        local_path: Path,
        *,
        remote_name: str | None = None,
        sha256_hex: str = "",
        actor: str = "local_user",
    ) -> CloudUploadResult:
        """Sube un archivo validado por streaming/bloques sin modificar el local."""
