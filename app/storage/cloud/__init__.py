"""Módulo de conectores independientes de almacenamiento en la nube."""

from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudNotConfiguredError,
    CloudProviderStatus,
    CloudStorageError,
    CloudStorageProvider,
    CloudTransferError,
    CloudUploadResult,
)
from app.storage.cloud.manager import CloudStorageManager

__all__ = [
    "CloudAuthenticationError",
    "CloudNotConfiguredError",
    "CloudProviderStatus",
    "CloudStorageError",
    "CloudStorageManager",
    "CloudStorageProvider",
    "CloudTransferError",
    "CloudUploadResult",
]
