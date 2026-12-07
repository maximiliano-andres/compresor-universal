"""Aplicación FastAPI local para el Compresor Documental Universal."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from app.api.service import CompressorService
from app.compression.audio.adapter import AudioCompressorAdapter
from app.core import json_fast
from app.core.config import Settings
from app.core.logging import configure_logging, get_logger
from app.detection.signatures import FORMAT_CATALOG
from app.reporting.exporter import export_audit_to_csv, export_audit_to_json
from app.security.rate_limit import SlidingWindowRateLimiter
from app.storage.cloud.base import (
    CloudAuthenticationError,
    CloudNotConfiguredError,
    CloudStorageError,
)

logger = get_logger(__name__)

_CSP_HEADER = (
    "default-src 'self'; "
    "img-src 'self' data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none'"
)


class ProcessRequestBody(BaseModel):
    """Cuerpo de solicitud para ejecutar procesamiento sobre documentos seleccionados."""

    document_ids: list[str] = Field(min_length=1)
    allow_lossy: bool = False
    preserve_metadata: bool = True
    actor: str = "local_user"


class BulkDownloadRequestBody(BaseModel):
    """Lista de job_ids validados para descargar en un único archivo ZIP."""

    job_ids: list[str] = Field(min_length=1, max_length=5000)


class StorageCleanupRequestBody(BaseModel):
    """Solicitud explícita de limpieza manual de almacenamiento."""

    target: str = Field(pattern="^(staging|processed|all_safe)$")
    confirm: bool = False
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
    upload_limiter = SlidingWindowRateLimiter(
        max_requests=cfg.upload_rate_limit_per_minute, window_seconds=60.0
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            service.queue.shutdown()

    api = FastAPI(
        title=cfg.app_name,
        version="0.9.0",
        description="API empresarial local de compresión documental con validación de integridad.",
        lifespan=lifespan,
    )
    api.state.service = service

    @api.middleware("http")
    async def add_security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
        return response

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
        request: Request,
        files: list[UploadFile] = File(...),  # noqa: B008
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        client_host = request.client.host if request.client else "local"
        if not upload_limiter.allow(client_host):
            logger.warning(
                "api_upload_rate_limited",
                module_folder="app/api",
                client_host=client_host,
                limit_per_minute=cfg.upload_rate_limit_per_minute,
            )
            raise HTTPException(
                status_code=429,
                detail="Límite de cargas por minuto excedido. Intenta nuevamente en breve.",
            )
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

    @api.get("/api/batches/{batch_id}/stream")
    async def stream_batch_progress(batch_id: str) -> StreamingResponse:
        """Transmite el progreso real de un lote vía Server-Sent Events (SSE)."""
        try:
            service.queue.get_batch_progress(batch_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        terminal = {"completed", "completed_with_errors", "failed", "cancelled"}

        async def _event_generator() -> AsyncIterator[str]:
            while True:
                progress = service.queue.get_batch_progress(batch_id)
                yield f"data: {json_fast.dumps_str(progress)}\n\n"
                if progress["status"] in terminal:
                    break
                await asyncio.sleep(0.35)

        return StreamingResponse(
            _event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @api.get("/api/batches/{batch_id}/download-zip")
    def download_batch_zip(batch_id: str) -> FileResponse:
        job_ids = service.get_batch_downloadable_job_ids(batch_id)
        if not job_ids:
            raise HTTPException(
                status_code=404,
                detail="No hay archivos validados descargables en este lote.",
            )
        return _build_zip_file_response(service, job_ids, f"lote_{batch_id[:8]}.zip")

    @api.get("/api/results")
    def list_results(limit: int = Query(default=200, ge=1, le=2000)) -> list[dict[str, Any]]:
        return service.list_results(limit=limit)

    @api.post("/api/results/download-zip")
    def download_results_zip(body: BulkDownloadRequestBody) -> FileResponse:
        return _build_zip_file_response(
            service,
            body.job_ids,
            f"resultados_optimizados_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
        )

    @api.get("/api/results/{job_id}/download")
    def download_result(job_id: str) -> FileResponse:
        path = service.get_download_path(job_id)
        if path is None:
            raise HTTPException(
                status_code=404, detail="Resultado no disponible o validación no aprobada."
            )
        return FileResponse(path=str(path), filename=path.name)

    @api.get("/api/results/{job_id}/preview")
    def preview_image_result(
        job_id: str,
        version: str = Query(default="processed", pattern="^(original|processed)$"),
    ) -> FileResponse:
        found = service.get_preview_image_path(job_id, version=version)
        if found is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Vista previa disponible únicamente para imágenes validadas "
                    "(PNG/JPG/WebP/GIF)."
                ),
            )
        img_path, mime = found
        return FileResponse(path=str(img_path), media_type=mime)

    @api.get("/api/storage/stats")
    def storage_stats() -> dict[str, Any]:
        return service.get_storage_stats()

    @api.post("/api/storage/cleanup")
    def storage_cleanup(body: StorageCleanupRequestBody) -> dict[str, Any]:
        if not body.confirm:
            raise HTTPException(
                status_code=400,
                detail="La limpieza manual requiere confirmación explícita (confirm=true).",
            )
        return service.cleanup_storage(target=body.target, actor=body.actor)

    # Conectores independientes de almacenamiento en la nube (Google Drive, OneDrive, S3)
    @api.get("/api/cloud/providers")
    def list_cloud_providers(
        actor: str = Query(default="local_user"),
    ) -> list[dict[str, Any]]:
        return [s.model_dump(mode="json") for s in service.cloud.list_statuses(actor=actor)]

    @api.get("/api/cloud/{provider_id}/auth-url")
    def cloud_auth_url(
        provider_id: str,
        email: str | None = Query(default=None),
        actor: str = Query(default="local_user"),
    ) -> dict[str, str]:
        try:
            url = service.cloud.start_oauth(provider_id, login_hint=email, actor=actor)
            return {"provider_id": provider_id, "auth_url": url}
        except (CloudNotConfiguredError, CloudAuthenticationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.get("/api/cloud/{provider_id}/callback")
    def cloud_oauth_callback(
        provider_id: str,
        code: str = Query(...),
        state: str = Query(...),
        actor: str | None = Query(default=None),
    ) -> RedirectResponse:
        try:
            service.cloud.complete_oauth(provider_id, code=code, state=state, actor=actor)
            return RedirectResponse(url="/?cloud_connected=" + provider_id, status_code=302)
        except CloudAuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.post("/api/cloud/{provider_id}/disconnect")
    def cloud_disconnect(
        provider_id: str, actor: str = Query(default="local_user")
    ) -> dict[str, Any]:
        try:
            status = service.cloud.disconnect(provider_id, actor=actor)
            return status.model_dump(mode="json")
        except CloudNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/cloud/{provider_id}/upload/{job_id}")
    def cloud_upload_result(
        provider_id: str,
        job_id: str,
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        path = service.get_download_path(job_id)
        if path is None:
            raise HTTPException(
                status_code=404,
                detail="Resultado no disponible o validación no aprobada para subir a la nube.",
            )
        sha_hex = service.storage.compute_sha256(path)
        try:
            res = service.cloud.upload_validated_file(
                provider_id,
                local_path=path,
                sha256_hex=sha_hex,
                actor=actor,
                job_id=job_id,
            )
            return res.model_dump(mode="json")
        except CloudNotConfiguredError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudAuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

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


def _build_zip_file_response(
    service: CompressorService,
    job_ids: list[str],
    download_name: str,
) -> FileResponse:
    service.storage.staging_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = (service.storage.staging_dir / f"export_{uuid4().hex[:10]}.zip").resolve()
    count = service.create_results_zip(job_ids, target_zip=tmp_zip)
    if count == 0:
        tmp_zip.unlink(missing_ok=True)
        raise HTTPException(
            status_code=404,
            detail="Ninguno de los resultados seleccionados está aprobado para descarga.",
        )
    return FileResponse(
        path=str(tmp_zip),
        filename=download_name,
        media_type="application/zip",
        background=BackgroundTask(tmp_zip.unlink, missing_ok=True),
    )


app = create_app()
