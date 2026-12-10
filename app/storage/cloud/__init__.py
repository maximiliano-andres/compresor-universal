"""Módulo de conectores independientes de almacenamiento en la nube."""

from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudBrowseResult,
    CloudNotConfiguredError,
    CloudProviderStatus,
    CloudQuotaInfo,
    CloudRemoteItem,
    CloudStorageError,
    CloudStorageProvider,
    CloudTransferError,
    CloudUploadResult,
)
from app.storage.cloud.manager import CloudStorageManager

__all__ = [
    "CloudAuthenticationError",
    "CloudBrowseResult",
    "CloudNotConfiguredError",
    "CloudProviderStatus",
    "CloudQuotaInfo",
    "CloudRemoteItem",
    "CloudStorageError",
    "CloudStorageManager",
    "CloudStorageProvider",
    "CloudTransferError",
    "CloudUploadResult",
]
