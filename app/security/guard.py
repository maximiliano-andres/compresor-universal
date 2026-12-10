"""Guardas de seguridad empresarial para entradas no confiables."""

from __future__ import annotations

import os
import re
import subprocess  # nosec B404
from pathlib import Path, PurePosixPath, PureWindowsPath

from app.core.config import Settings
from app.core.exceptions import (
    FileSizeLimitError,
    PathTraversalError,
    PermissionDeniedError,
    ResourceLimitError,
    SecurityViolationError,
    ZipBombError,
)
from app.core.logging import get_logger

logger = get_logger(__name__)

_WINDOWS_DRIVE_RE = re.compile(r"^[a-zA-Z]:")


class SecurityGuard:
    """Valida rutas, tamaños, permisos, contenedores y procesos externos."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def validate_input_file(
        self,
        path: Path,
        *,
        allowed_root: Path | None = None,
    ) -> Path:
        """Valida que el archivo de entrada sea seguro para lectura local.

        Comprueba existencia, tipo de archivo regular, contención opcional en
        ``allowed_root``, permisos de lectura y límite máximo de tamaño.
        """
        if "\x00" in str(path):
            raise PathTraversalError("La ruta contiene bytes nulos inválidos.")

        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError as exc:
            raise SecurityViolationError(f"El archivo no existe: {path}") from exc
        except OSError as exc:
            raise SecurityViolationError(f"No se pudo resolver la ruta {path}: {exc}") from exc

        if allowed_root is not None:
            root_resolved = allowed_root.resolve()
            if not resolved.is_relative_to(root_resolved):
                raise PathTraversalError(
                    f"La ruta {resolved} escapa del directorio autorizado {root_resolved}."
                )

        if not resolved.is_file():
            raise SecurityViolationError(f"La ruta no corresponde a un archivo regular: {resolved}")

        if not os.access(resolved, os.R_OK):
            logger.error(
                "security_permission_denied",
                module_folder="app/security",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
            )
            raise PermissionDeniedError(f"Sin permisos de lectura para el archivo: {resolved}")

        size = resolved.stat().st_size
        if size > self._settings.max_file_size_bytes:
            logger.error(
                "security_file_size_limit_exceeded",
                module_folder="app/security",
                file_path=str(resolved),
                parent_dir=str(resolved.parent),
                file_size=size,
                limit_bytes=self._settings.max_file_size_bytes,
            )
            raise FileSizeLimitError(
                f"El archivo ({size} bytes) supera el límite máximo permitido "
                f"de {self._settings.max_file_size_mb} MB."
            )

        return resolved

    def validate_archive_member_path(self, member_name: str, target_root: Path) -> Path:
        """Valida una ruta interna de un archivo comprimido contra Path Traversal."""
        if not member_name or "\x00" in member_name:
            raise PathTraversalError(f"Nombre de entrada de archivo inválido: {member_name!r}")

        if _WINDOWS_DRIVE_RE.match(member_name) or member_name.startswith(("/", "\\")):
            raise PathTraversalError(
                f"Ruta absoluta prohibida dentro de contenedor: {member_name!r}"
            )

        normalized = member_name.replace("\\", "/")
        posix_parts = PurePosixPath(normalized).parts
        win_parts = PureWindowsPath(member_name).parts
        if ".." in posix_parts or ".." in win_parts:
            raise PathTraversalError(
                f"Secuencia de recorrido '..' detectada en contenedor: {member_name!r}"
            )

        root_resolved = target_root.resolve()
        candidate = (root_resolved / normalized).resolve()
        if not candidate.is_relative_to(root_resolved):
            raise PathTraversalError(
                f"La entrada {member_name!r} escapa del directorio de destino {root_resolved}."
            )
        return candidate

    def check_archive_depth(self, depth: int) -> None:
        """Rechaza contenedores anidados más allá del límite configurado."""
        if depth > self._settings.max_archive_depth:
            raise ZipBombError(
                f"Profundidad de archivo comprimido ({depth}) excede el máximo permitido "
                f"({self._settings.max_archive_depth})."
            )

    def check_archive_limits(
        self,
        *,
        entries_count: int,
        compressed_bytes: int,
        uncompressed_bytes: int,
    ) -> None:
        """Verifica métricas de un archivo comprimido para mitigar ZIP Bombs."""
        if entries_count > self._settings.max_archive_entries:
            raise ZipBombError(
                f"Cantidad de entradas ({entries_count}) excede el límite permitido "
                f"({self._settings.max_archive_entries})."
            )

        if uncompressed_bytes > self._settings.max_uncompressed_archive_bytes:
            raise ZipBombError(
                f"Tamaño descomprimido ({uncompressed_bytes} bytes) excede el límite "
                f"de {self._settings.max_uncompressed_archive_mb} MB."
            )

        if uncompressed_bytes > 0:
            if compressed_bytes <= 0:
                raise ZipBombError(
                    "Contenedor sospechoso: declara contenido descomprimido con tamaño "
                    "comprimido nulo o negativo."
                )
            ratio = uncompressed_bytes / compressed_bytes
            if (
                ratio > self._settings.max_compression_ratio
                and uncompressed_bytes > 10 * 1024 * 1024
            ):
                raise ZipBombError(
                    f"Relación de compresión sospechosa ({ratio:.1f}:1) excede el máximo "
                    f"permitido ({self._settings.max_compression_ratio:.1f}:1)."
                )

    def run_isolated_subprocess(
        self,
        args: list[str],
        *,
        cwd: Path | None = None,
        timeout_seconds: int | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        """Ejecuta una herramienta externa de forma segura sin shell y con timeout estricto."""
        if not args or not all(isinstance(a, str) and a for a in args):
            raise SecurityViolationError(
                "Los argumentos de subproceso deben ser una lista no vacía."
            )

        effective_timeout = timeout_seconds or self._settings.job_timeout_seconds
        try:
            return subprocess.run(  # nosec B603  # noqa: S603
                args,
                cwd=str(cwd) if cwd is not None else None,
                shell=False,
                capture_output=True,
                timeout=effective_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            logger.error(
                "security_subprocess_timeout",
                module_folder="app/security",
                command=args[0],
                timeout_seconds=effective_timeout,
            )
            raise ResourceLimitError(
                f"El proceso externo superó el timeout de {effective_timeout}s."
            ) from exc
