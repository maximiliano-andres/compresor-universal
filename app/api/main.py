"""Aplicación FastAPI local para el Compresor Documental Universal."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.api.service import CompressorService
from app.compression.audio.adapter import AudioCompressorAdapter
from app.core import json_fast
from app.core.config import Settings
from app.core.logging import configure_logging, get_logger
from app.detection.signatures import FORMAT_CATALOG
from app.reporting.exporter import export_audit_to_csv, export_audit_to_json

logger = get_logger(__name__)


class ProcessRequestBody(BaseModel):
    """Cuerpo de solicitud para ejecutar procesamiento sobre documentos seleccionados."""

    document_ids: list[str] = Field(min_length=1)
    allow_lossy: bool = False
    preserve_metadata: bool = True
    actor: str = "local_user"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construye la aplicación FastAPI con su servicio y frontend estático."""
    cfg = settings or Settings()
    configure_logging(
        log_level=cfg.log_level,
        json_logs=cfg.log_json,
        log_dir=cfg.resolved_logs_dir,
    )
    service = CompressorService(cfg)

    api = FastAPI(
        title=cfg.app_name,
        version="0.6.0",
        description="API empresarial local de compresión documental con validación de integridad.",
    )
    api.state.service = service

    @api.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": cfg.app_name}

    @api.get("/api/logs")
    def read_logs(
        source: str = Query(default="all", pattern="^(all|errors)$"),
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> dict[str, Any]:
        log_file = (
            cfg.resolved_logs_dir / "errors.log"
            if source == "errors"
            else cfg.resolved_logs_dir / "compressor.log"
        )
        entries: list[dict[str, Any]] = []
        if log_file.is_file():
            raw_lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            for line in reversed(raw_lines[-limit:]):
                if not line.strip():
                    continue
                try:
                    entries.append(json_fast.loads(line))
                except json_fast.JSONDecodeError:
                    entries.append({"raw": line})
        return {
            "source": source,
            "log_file": str(log_file),
            "count": len(entries),
            "entries": entries,
        }

    @api.get("/api/formats")
    def list_formats() -> dict[str, Any]:
        registered = service.pipeline.compressor.registered_formats
        formats = [
            {
                "format_id": spec.format_id,
                "category": str(spec.category),
                "mime_type": spec.mime_type,
                "extensions": sorted(spec.extensions),
                "support_status": str(spec.support_status),
                "lossless_supported": spec.lossless_supported,
                "adapter_registered": spec.format_id in registered,
                "description": spec.description,
            }
            for spec in FORMAT_CATALOG.values()
        ]
        return {
            "ffmpeg_available": AudioCompressorAdapter.is_ffmpeg_available(),
            "total_formats": len(formats),
            "formats": formats,
        }

    @api.get("/api/dashboard")
    def dashboard() -> dict[str, Any]:
        return service.metrics.get_dashboard_summary()

    @api.get("/api/documents")
    def list_documents(limit: int = Query(default=200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return service.list_documents(limit=limit)

    @api.post("/api/files/upload")
    async def upload_files(
        files: list[UploadFile] = File(...),  # noqa: B008
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        registered: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []

        for upload in files:
            safe_name = Path(upload.filename or f"archivo_{uuid4().hex[:8]}").name
            dest = (service.storage.originals_dir / f"{uuid4().hex[:8]}_{safe_name}").resolve()
            if not dest.is_relative_to(service.storage.originals_dir):
                errors.append({"filename": safe_name, "error": "Nombre de archivo inválido."})
                continue

            total_written = 0
            try:
                with dest.open("wb") as handle:
                    while chunk := await upload.read(cfg.streaming_chunk_bytes):
                        total_written += len(chunk)
                        if total_written > cfg.max_file_size_bytes:
                            dest.unlink(missing_ok=True)
                            raise HTTPException(
                                status_code=413,
                                detail=f"Archivo {safe_name} supera el límite de "
                                f"{cfg.max_file_size_mb} MB.",
                            )
                        handle.write(chunk)
                registered.append(service.register_file(dest, actor=actor))
            except HTTPException:
                raise
            except Exception as exc:
                logger.error(
                    "api_file_upload_failed",
                    module_folder="app/api",
                    filename=safe_name,
                    error=str(exc),
                )
                errors.append({"filename": safe_name, "error": str(exc)})
            finally:
                await upload.close()

        return {"registered": registered, "errors": errors}

    @api.post("/api/files/estimate/{document_id}")
    def estimate_document(
        document_id: str,
        mode: str = Query(default="simulation", pattern="^(simulation)$"),
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        try:
            _ = mode
            return service.simulate_document(document_id, actor=actor)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/process")
    def process_documents(body: ProcessRequestBody) -> dict[str, Any]:
        try:
            return service.process_documents(
                body.document_ids,
                actor=body.actor,
                allow_lossy=body.allow_lossy,
                preserve_metadata=body.preserve_metadata,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/batches/submit")
    async def submit_batch(body: ProcessRequestBody) -> dict[str, Any]:
        try:
            created = service.queue.create_batch(
                body.document_ids,
                actor=body.actor,
                allow_lossy=body.allow_lossy,
                preserve_metadata=body.preserve_metadata,
            )
            service.queue.start_batch_background(
                created["batch_id"],
                actor=body.actor,
                preserve_metadata=body.preserve_metadata,
            )
            return created
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.get("/api/batches/{batch_id}")
    def batch_progress(batch_id: str) -> dict[str, Any]:
        try:
            return service.queue.get_batch_progress(batch_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/batches/{batch_id}/cancel")
    def cancel_batch(batch_id: str, actor: str = Query(default="local_user")) -> dict[str, Any]:
        ok = service.queue.cancel_batch(batch_id, actor=actor)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Lote no encontrado: {batch_id}")
        return {"batch_id": batch_id, "cancelled": True}

    @api.get("/api/results")
    def list_results(limit: int = Query(default=200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return service.list_results(limit=limit)

    @api.get("/api/results/{job_id}/download")
    def download_result(job_id: str) -> FileResponse:
        path = service.get_download_path(job_id)
        if path is None:
            raise HTTPException(
                status_code=404, detail="Resultado no disponible o validación no aprobada."
            )
        return FileResponse(path=str(path), filename=path.name)

    @api.get("/api/audit")
    def query_audit(
        actor: str | None = None,
        detected_format: str | None = None,
        outcome: str | None = None,
        action: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = Query(default=200, ge=1, le=5000),
    ) -> list[dict[str, Any]]:
        return service.audit.query(
            actor=actor,
            detected_format=detected_format,
            outcome=outcome,
            action=action,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
        )

    @api.get("/api/audit/export")
    def export_audit(
        export_format: str = Query(default="csv", alias="format", pattern="^(csv|json)$"),
        actor: str | None = None,
        detected_format: str | None = None,
        outcome: str | None = None,
    ) -> PlainTextResponse:
        records = service.audit.query(
            actor=actor,
            detected_format=detected_format,
            outcome=outcome,
            limit=5000,
        )
        if export_format == "json":
            return PlainTextResponse(
                content=export_audit_to_json(records),
                media_type="application/json",
                headers={"Content-Disposition": 'attachment; filename="audit_report.json"'},
            )
        return PlainTextResponse(
            content=export_audit_to_csv(records),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="audit_report.csv"'},
        )

    frontend_root = Path(__file__).resolve().parents[2] / "frontend"
    frontend_dist = frontend_root / "dist"
    static_dir = frontend_dist if frontend_dist.is_dir() else frontend_root
    if static_dir.is_dir():
        api.mount("/", StaticFiles(directory=str(static_dir), html=True), name="frontend")

    return api


app = create_app()
