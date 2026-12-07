"""Configuración de logging estructurado mediante structlog con salida legible y archivos."""

from __future__ import annotations

import contextlib
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import structlog

from app.core.json_fast import structlog_serializer

_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MB por archivo
_BACKUP_COUNT = 5


def _fmt_bytes(num: Any) -> str:
    if not isinstance(num, (int, float)) or num < 0:
        return "0 B"
    val = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.2f} {unit}"
        val /= 1024.0
    return f"{val:.2f} GB"


def _short_location(event_dict: dict[str, Any]) -> str:
    pathname = str(event_dict.get("pathname") or "")
    lineno = event_dict.get("lineno")
    func_name = event_dict.get("func_name")
    if not pathname:
        return str(event_dict.get("module_folder") or event_dict.get("logger") or "sistema")

    normalized = pathname.replace("\\", "/")
    marker = "/app/"
    rel = "app/" + normalized.split(marker, 1)[1] if marker in normalized else Path(pathname).name

    loc = f"{rel}:{lineno}" if lineno else rel
    return f"{loc} ({func_name})" if func_name else loc


def _extract_reason(event_dict: dict[str, Any]) -> str:
    for key in ("error", "reason"):
        val = event_dict.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for key in ("failure_reasons", "blockers", "warnings"):
        val = event_dict.get(key)
        if isinstance(val, (list, tuple)) and val:
            return "; ".join(str(x) for x in val)
    return ""


def _infer_outcome_and_summary(event_dict: dict[str, Any]) -> tuple[str, str]:
    event = str(event_dict.get("event") or "")
    level = str(event_dict.get("level") or "info").lower()
    folder = str(event_dict.get("module_folder") or event_dict.get("logger") or "sistema")
    file_path = event_dict.get("file_path")
    filename = Path(str(file_path)).name if file_path else str(event_dict.get("filename") or "")
    fmt = str(event_dict.get("detected_format") or "").upper()
    fmt_tag = f" ({fmt})" if fmt else ""
    file_tag = f"'{filename}'{fmt_tag}" if filename else f"archivo{fmt_tag}"
    reason = _extract_reason(event_dict)

    if event == "compression_succeeded":
        orig = _fmt_bytes(event_dict.get("original_size"))
        final = _fmt_bytes(event_dict.get("final_size"))
        pct = event_dict.get("reduction_pct", 0)
        algo = event_dict.get("algorithm", "desconocido")
        return (
            "OK",
            f"Compresión exitosa de {file_tag}: bajó de {orig} a {final} (-{pct}%) "
            f"usando {algo}.",
        )

    if event == "compression_no_size_reduction":
        orig = _fmt_bytes(event_dict.get("original_size"))
        attempted = _fmt_bytes(event_dict.get("attempted_final_size"))
        algo = event_dict.get("algorithm", "desconocido")
        return (
            "OMITIDO",
            f"Sin ahorro en {file_tag} ({folder}): tras probar {algo}, el resultado "
            f"({attempted}) fue mayor o igual al original ({orig}); se conservó el original.",
        )

    if event == "compression_passthrough":
        why = reason or "Omitido por política del adaptador."
        return ("OMITIDO", f"No se comprimió {file_tag} ({folder}): {why}")

    if event in {"compression_blocked", "analysis_blocked", "detection_executable_blocked"}:
        why = reason or "Formato o archivo bloqueado por política de seguridad."
        return ("BLOQUEADO", f"Procesamiento bloqueado para {file_tag} ({folder}): {why}")

    if event == "integrity_validation_passed":
        checks = event_dict.get("checks_count", 0)
        return (
            "OK",
            f"Validación de integridad aprobada para {file_tag} ({checks} comprobaciones OK).",
        )

    if event == "integrity_validation_failed":
        why = reason or "Falló una comprobación estructural o semántica."
        return (
            "ERROR",
            f"Validación de integridad FALLIDA en {file_tag} ({folder}): {why}. "
            "No se publicó el archivo y el original sigue intacto.",
        )

    if event == "processed_file_published":
        dest = Path(str(event_dict.get("destination") or "")).name
        return ("OK", f"Archivo validado publicado correctamente como '{dest}'.")

    if event == "estimation_simulation_completed":
        orig = _fmt_bytes(event_dict.get("original_size"))
        eff = _fmt_bytes(event_dict.get("effective_size"))
        return ("OK", f"Simulación real (Modo 2) de {file_tag}: {orig} -> {eff} estimado.")

    if event == "detection_completed":
        size = _fmt_bytes(event_dict.get("file_size"))
        return ("OK", f"Formato real detectado para {file_tag} ({size}).")

    if event == "analysis_completed":
        tech = event_dict.get("recommended_technique") or "ninguna"
        return ("OK", f"Análisis completado para {file_tag}: técnica recomendada '{tech}'.")

    if level in {"error", "critical"} or event.endswith("_failed") or "timeout" in event:
        why = reason or f"Fallo en evento '{event}'."
        return ("ERROR", f"Error en {folder} al procesar {file_tag}: {why}")

    if level == "warning":
        why = reason or f"Advertencia en evento '{event}'."
        return ("ADVERTENCIA", f"Advertencia en {folder} sobre {file_tag}: {why}")

    return ("OK", f"Operación '{event}' completada en {folder}.")


def _enrich_human_readable_fields(
    _logger: Any,
    _method_name: str,
    event_dict: dict[str, Any],
) -> dict[str, Any]:
    """Agrega ``resultado``, ``resumen`` y ``ubicacion`` intuitivos a cada entrada de log."""
    resultado, resumen = _infer_outcome_and_summary(event_dict)
    event_dict.setdefault("resultado", resultado)
    event_dict.setdefault("resumen", resumen)
    event_dict.setdefault("ubicacion", _short_location(event_dict))
    return event_dict


def configure_logging(
    log_level: str = "INFO",
    json_logs: bool = False,
    log_dir: Path | None = None,
) -> None:
    """Configura logging estructurado en consola y archivos rotativos en ``log_dir``.

    Cada registro incluye automáticamente:
    - ``resultado``: OK | OMITIDO | BLOQUEADO | ADVERTENCIA | ERROR
    - ``resumen``: explicación humana en español de qué ocurrió y por qué
    - ``ubicacion``: carpeta/archivo.py:línea (función) donde ocurrió el evento
    - Datos técnicos completos para trazabilidad y depuración.
    """
    numeric_level = getattr(logging, log_level.upper(), logging.INFO)

    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.CallsiteParameterAdder(
            parameters=[
                structlog.processors.CallsiteParameter.PATHNAME,
                structlog.processors.CallsiteParameter.FUNC_NAME,
                structlog.processors.CallsiteParameter.LINENO,
            ]
        ),
        _enrich_human_readable_fields,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )

    console_renderer: Any = (
        structlog.processors.JSONRenderer(serializer=structlog_serializer)
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=sys.stdout.isatty())
    )
    json_renderer = structlog.processors.JSONRenderer(serializer=structlog_serializer)

    console_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            console_renderer,
        ],
    )
    file_formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            json_renderer,
        ],
    )

    root_logger = logging.getLogger()
    for existing in list(root_logger.handlers):
        root_logger.removeHandler(existing)
        with contextlib.suppress(Exception):
            existing.close()

    root_logger.setLevel(numeric_level)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(numeric_level)
    stream_handler.setFormatter(console_formatter)
    root_logger.addHandler(stream_handler)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)

        all_log_handler = RotatingFileHandler(
            log_dir / "compressor.log",
            maxBytes=_MAX_LOG_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        all_log_handler.setLevel(numeric_level)
        all_log_handler.setFormatter(file_formatter)
        root_logger.addHandler(all_log_handler)

        error_log_handler = RotatingFileHandler(
            log_dir / "errors.log",
            maxBytes=_MAX_LOG_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        error_log_handler.setLevel(logging.WARNING)
        error_log_handler.setFormatter(file_formatter)
        root_logger.addHandler(error_log_handler)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Devuelve un logger estructurado con el nombre del módulo."""
    return structlog.stdlib.get_logger(name)
