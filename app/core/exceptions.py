"""Jerarquía de excepciones de dominio del Compresor Documental."""


class CompressorError(Exception):
    """Excepción base para todos los errores controlados de la aplicación."""


class SecurityViolationError(CompressorError):
    """Violación de política de seguridad al inspeccionar o procesar un archivo."""


class PathTraversalError(SecurityViolationError):
    """Intento detectado de Path Traversal o escape fuera del directorio permitido."""


class FileSizeLimitError(SecurityViolationError):
    """El archivo supera el límite máximo configurado de tamaño."""


class ZipBombError(SecurityViolationError):
    """Contenedor rechazado por relación de compresión, tamaño descomprimido o profundidad."""


class PermissionDeniedError(SecurityViolationError):
    """Permisos insuficientes para leer el origen o escribir en el área autorizada."""


class StorageError(CompressorError):
    """Error de almacenamiento, staging temporal o publicación atómica."""


class OriginalIntegrityError(StorageError):
    """Error crítico: el archivo original cambió o no pudo verificarse intacto."""


class ValidationFailedError(CompressorError):
    """El archivo procesado no superó las validaciones de integridad."""


class UnsupportedFormatError(CompressorError):
    """Formato no soportado o bloqueado para modificación."""


class ResourceLimitError(CompressorError):
    """Se superó un límite configurado de memoria, CPU o tiempo de ejecución."""
