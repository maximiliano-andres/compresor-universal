"""Enumeraciones de dominio para el Compresor Documental Universal."""

from enum import StrEnum


class FileCategory(StrEnum):
    """Categorías principales de documentos soportados o clasificados."""

    DOCUMENT = "document"
    SPREADSHEET = "spreadsheet"
    PRESENTATION = "presentation"
    STRUCTURED_DATA = "structured_data"
    IMAGE = "image"
    ARCHIVE = "archive"
    CAD_BIM = "cad_bim"
    MODEL_3D = "model_3d"
    AUDIO = "audio"
    VIDEO = "video"
    EMAIL = "email"
    CRYPTO = "crypto"
    UNKNOWN = "unknown"


class SupportStatus(StrEnum):
    """Estado explícito de compatibilidad por formato."""

    SUPPORTED_LOSSLESS = "supported_lossless"
    SUPPORTED_CONTAINER_ONLY = "supported_container_only"
    PARTIAL_OPTIONAL_PLUGIN = "partial_optional_plugin"
    PROPRIETARY_READONLY = "proprietary_readonly"
    CRYPTO_PROTECTED = "crypto_protected"
    UNSUPPORTED = "unsupported"


class RiskLevel(StrEnum):
    """Nivel de riesgo de modificación asociado al procesamiento."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    BLOCKED = "blocked"


class EstimationMode(StrEnum):
    """Modalidades de estimación del Compression Estimator."""

    FAST = "fast"
    SIMULATION = "simulation"
    ACTUAL = "actual"


class ConfidenceLevel(StrEnum):
    """Nivel de confianza de una estimación de compresión."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class CompressionMode(StrEnum):
    """Modo de compresión aplicado."""

    LOSSLESS = "lossless"
    LOSSY = "lossy"
    PASSTHROUGH = "passthrough"


class JobStatus(StrEnum):
    """Ciclo de vida de una tarea en la cola de procesamiento."""

    PENDING = "pending"
    ANALYZING = "analyzing"
    ESTIMATING = "estimating"
    RUNNING = "running"
    VALIDATING = "validating"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BatchStatus(StrEnum):
    """Estado agregado de un lote de procesamiento."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    CANCELLED = "cancelled"
    FAILED = "failed"


class AuditAction(StrEnum):
    """Acciones auditables en el registro inmutable."""

    REGISTER = "register"
    DETECT = "detect"
    ANALYZE = "analyze"
    ESTIMATE = "estimate"
    COMPRESS = "compress"
    VALIDATE = "validate"
    PUBLISH = "publish"
    REJECT = "reject"
    SKIP = "skip"
    CANCEL = "cancel"
    SECURITY_BLOCK = "security_block"
    ERROR = "error"
