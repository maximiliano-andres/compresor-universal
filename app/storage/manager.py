"""Gestor de almacenamiento con separación física y publicación atómica."""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from app.core.config import Settings
from app.core.exceptions import OriginalIntegrityError, StorageError
from app.core.logging import get_logger

logger = get_logger(__name__)


class StorageManager:
    """Administra directorios separados para originales, temporales, procesados, DB y reportes.

    Reglas críticas:
    - Los archivos originales jamás se modifican ni se eliminan.
    - Todo procesamiento intermedio ocurre en un directorio aislado dentro de ``staging_temp/``.
    - La publicación en ``processed/`` es atómica (``os.replace``) y verifica que el original
      conserve su SHA-256 intacto.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.originals_dir = settings.resolved_originals_dir
        self.staging_dir = settings.resolved_staging_dir
        self.processed_dir = settings.resolved_processed_dir
        self.db_dir = settings.resolved_db_dir
        self.reports_dir = settings.resolved_reports_dir
        self.logs_dir = settings.resolved_logs_dir
        self._chunk_bytes = settings.streaming_chunk_bytes

    def ensure_directories(self) -> None:
        """Crea la estructura de directorios de almacenamiento si no existe."""
        for directory in (
            self.originals_dir,
            self.staging_dir,
            self.processed_dir,
            self.db_dir,
            self.reports_dir,
            self.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def compute_sha256(self, file_path: Path) -> str:
        """Calcula SHA-256 por streaming sin cargar el archivo completo en memoria."""
        if not file_path.is_file():
            raise StorageError(f"No se puede calcular SHA-256: archivo inexistente {file_path}")

        hasher = hashlib.sha256()
        with file_path.open("rb") as handle:
            while chunk := handle.read(self._chunk_bytes):
                hasher.update(chunk)
        return hasher.hexdigest()

    @contextmanager
    def staging_workspace(self, job_id: str | None = None) -> Iterator[Path]:
        """Crea un directorio temporal aislado para un job y garantiza su limpieza."""
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        safe_id = (job_id or str(uuid4())).replace("/", "_").replace("\\", "_")
        workspace = (self.staging_dir / f"job_{safe_id}_{uuid4().hex[:8]}").resolve()
        if not workspace.is_relative_to(self.staging_dir):
            raise StorageError("Intento inválido de crear workspace fuera de staging_dir.")

        workspace.mkdir(parents=True, exist_ok=False)
        try:
            yield workspace
        finally:
            self._safe_remove_tree(workspace)

    def cleanup_orphaned_staging(self) -> int:
        """Elimina directorios temporales huérfanos en staging_dir (ej. tras crash)."""
        if not self.staging_dir.exists():
            return 0
        removed = 0
        for entry in self.staging_dir.iterdir():
            if entry.is_dir() and entry.name.startswith("job_"):
                self._safe_remove_tree(entry)
                removed += 1
        if removed:
            logger.info("staging_orphans_cleaned", count=removed)
        return removed

    def publish_processed(
        self,
        *,
        staged_file: Path,
        original_file: Path,
        original_sha256_before: str,
        target_filename: str | None = None,
        subfolder: str | None = None,
    ) -> Path:
        """Publica de forma atómica un archivo validado en ``processed/``.

        Nunca sobrescribe el archivo original y verifica que el original siga intacto.
        """
        staged_resolved = staged_file.resolve()
        original_resolved = original_file.resolve()

        if not staged_resolved.is_file():
            raise StorageError(f"El archivo temporal a publicar no existe: {staged_resolved}")
        if not staged_resolved.is_relative_to(self.staging_dir):
            raise StorageError("Solo se permite publicar archivos provenientes de staging_dir.")

        # Verificación obligatoria de integridad del original
        original_sha256_after = self.compute_sha256(original_resolved)
        if original_sha256_after != original_sha256_before:
            raise OriginalIntegrityError(
                "El hash SHA-256 del archivo original cambió durante el procesamiento."
            )

        self.processed_dir.mkdir(parents=True, exist_ok=True)
        dest_dir = self.processed_dir
        if subfolder:
            dest_dir = (self.processed_dir / subfolder).resolve()
            if not dest_dir.is_relative_to(self.processed_dir):
                raise StorageError("Subcarpeta de destino fuera de processed_dir.")
            dest_dir.mkdir(parents=True, exist_ok=True)

        safe_name = Path(target_filename or original_resolved.name).name
        if not safe_name or safe_name in {".", ".."}:
            raise StorageError(f"Nombre de archivo de destino inválido: {target_filename!r}")

        destination = (dest_dir / safe_name).resolve()
        if not destination.is_relative_to(self.processed_dir):
            raise StorageError("Ruta de destino fuera de processed_dir.")
        if destination == original_resolved:
            raise StorageError("Operación prohibida: destino coincide con el archivo original.")

        # Si ya existe un archivo con ese nombre en processed/, evitar colisión destructiva
        if destination.exists():
            stem = destination.stem
            suffix = destination.suffix
            destination = (dest_dir / f"{stem}_{uuid4().hex[:8]}{suffix}").resolve()

        # Copia a archivo temporal en el mismo filesystem de destino y os.replace atómico
        tmp_dest = destination.with_name(f".{destination.name}.{uuid4().hex[:8]}.tmp")
        try:
            shutil.copy2(staged_resolved, tmp_dest)
            os.replace(tmp_dest, destination)
        except Exception as exc:
            if tmp_dest.exists():
                tmp_dest.unlink(missing_ok=True)
            raise StorageError(f"Error al publicar archivo procesado: {exc}") from exc

        logger.info(
            "processed_file_published",
            destination=str(destination),
            original=str(original_resolved),
        )
        return destination

    @staticmethod
    def _safe_remove_tree(target: Path) -> None:
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
