"""Aplicación FastAPI local para el Compresor Documental Universal."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from app.api.service import CompressorService, apply_filename_prefix
from app.auth.service import AuthError, detect_provider_for_email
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
    "frame-src 'self'; "
    "object-src 'self'; "
    "frame-ancestors 'none'"
)


class ProcessRequestBody(BaseModel):
    """Cuerpo de solicitud para ejecutar procesamiento sobre documentos seleccionados."""

    document_ids: list[str] = Field(min_length=1)
    allow_lossy: bool = False
    preserve_metadata: bool = True
    actor: str = "local_user"
    auto_cloud_provider: str | None = None


class BulkDownloadRequestBody(BaseModel):
    """Lista de job_ids validados para descargar en un único archivo ZIP."""

    job_ids: list[str] = Field(min_length=1, max_length=5000)
    filename_prefix: str | None = Field(default=None, max_length=60)


class ClearResultsRequestBody(BaseModel):
    """Lista de job_ids ya descargados o guardados en la nube para limpiar del listado."""

    job_ids: list[str] = Field(min_length=1, max_length=5000)
    actor: str = "local_user"


class DeleteDocumentsRequestBody(BaseModel):
    """Lista de document_ids que el usuario decide eliminar explícitamente del historial."""

    document_ids: list[str] = Field(min_length=1, max_length=5000)
    actor: str = "local_user"


class CloudBatchUploadRequestBody(BaseModel):
    """Subida masiva de resultados validados (individuales o empaquetados en ZIP) a la nube."""

    job_ids: list[str] = Field(min_length=1, max_length=5000)
    as_zip: bool = False
    actor: str = "local_user"
    filename_prefix: str | None = Field(default=None, max_length=60)


class EmailLoginRequestBody(BaseModel):
    """Inicio de sesión por correo real (Google / Outlook) o envío de código 2FA por SMTP."""

    email: str = Field(min_length=5, max_length=254)
    provider_id: str | None = Field(default=None, pattern="^(gdrive|onedrive|email_otp)$")
    prefer_otp: bool = False


class Verify2FARequestBody(BaseModel):
    """Verificación del código 2FA de 6 dígitos enviado por SMTP."""

    challenge_id: str = Field(min_length=8, max_length=128)
    code: str = Field(min_length=4, max_length=12)


class Resend2FARequestBody(BaseModel):
    """Solicitud de reenvío de código 2FA por correo SMTP."""

    challenge_id: str = Field(min_length=8, max_length=128)


def _read_tail_lines(path: Path, max_lines: int, chunk_size: int = 65_536) -> list[str]:
    """Lee las últimas ``max_lines`` líneas desde el final sin cargar el archivo entero en RAM."""
    if not path.is_file() or max_lines <= 0:
        return []
    file_size = path.stat().st_size
    if file_size == 0:
        return []
    with path.open("rb") as fh:
        pos = file_size
        buffer = b""
        newlines_found = 0
        while pos > 0 and newlines_found <= max_lines:
            read_len = min(chunk_size, pos)
            pos -= read_len
            fh.seek(pos)
            chunk = fh.read(read_len)
            buffer = chunk + buffer
            newlines_found += chunk.count(b"\n")
    lines = buffer.decode("utf-8", errors="replace").splitlines()
    return lines[-max_lines:]


_SESSION_COOKIE_NAME = "compresor_session"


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
    auth_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60.0)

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

    def _is_secure_cookie(request: Request) -> bool:
        proto = request.headers.get("x-forwarded-proto", "").lower()
        return (
            cfg.environment.lower() == "production"
            or request.url.scheme == "https"
            or proto == "https"
        )

    def _resolve_actor(request: Request, fallback: str = "local_user") -> str:
        auth_email = getattr(request.state, "auth_email", None)
        if isinstance(auth_email, str) and auth_email:
            return auth_email
        return fallback

    @api.middleware("http")
    async def add_security_headers_and_auth(request: Request, call_next: Any) -> Response:
        path = request.url.path
        token = request.cookies.get(_SESSION_COOKIE_NAME)
        session = service.auth.verify_session_token(token)
        request.state.auth_email = session.email if session else None

        if cfg.auth_enabled and path.startswith("/api/"):
            is_public_api = (
                path == "/api/health"
                or path.startswith("/api/auth/")
                or (
                    path.startswith("/api/cloud/")
                    and (path.endswith("/auth-url") or path.endswith("/callback"))
                )
            )
            if not is_public_api and session is None:
                response: Response = JSONResponse(
                    status_code=401,
                    content={
                        "detail": "Sesión requerida. Inicia sesión con tu correo electrónico."
                    },
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()"
        )
        proto = request.headers.get("x-forwarded-proto", "").lower()
        if request.url.scheme == "https" or proto == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response

    @api.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "app": cfg.app_name}

    @api.get("/api/limits")
    def get_limits() -> dict[str, int]:
        return {
            "max_files_per_upload": cfg.max_files_per_upload,
            "max_batch_upload_mb": cfg.max_batch_upload_mb,
            "max_batch_upload_bytes": cfg.max_batch_upload_bytes,
            "max_file_size_mb": cfg.max_file_size_mb,
        }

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
            raw_lines = _read_tail_lines(log_file, limit)
            for line in reversed(raw_lines):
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

    @api.post("/api/documents/delete")
    def delete_documents(
        request: Request,
        body: DeleteDocumentsRequestBody,
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, body.actor)
        return service.delete_documents(body.document_ids, actor=effective)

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
        if len(files) > cfg.max_files_per_upload:
            logger.warning(
                "api_upload_batch_count_exceeded",
                module_folder="app/api",
                received_files=len(files),
                max_files_per_upload=cfg.max_files_per_upload,
            )
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Límite óptimo superado: seleccionaste {len(files)} archivos y el máximo "
                    f"recomendado por lote es de {cfg.max_files_per_upload} archivos "
                    f"(o {cfg.max_batch_upload_mb} MB en total). "
                    "Divide el envío en lotes más pequeños."
                ),
            )

        registered: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        batch_total_bytes = 0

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
                        batch_total_bytes += len(chunk)
                        if total_written > cfg.max_file_size_bytes:
                            dest.unlink(missing_ok=True)
                            raise HTTPException(
                                status_code=413,
                                detail=f"Archivo {safe_name} supera el límite de "
                                f"{cfg.max_file_size_mb} MB.",
                            )
                        if batch_total_bytes > cfg.max_batch_upload_bytes:
                            dest.unlink(missing_ok=True)
                            logger.warning(
                                "api_upload_batch_size_exceeded",
                                module_folder="app/api",
                                batch_total_bytes=batch_total_bytes,
                                max_batch_upload_mb=cfg.max_batch_upload_mb,
                            )
                            raise HTTPException(
                                status_code=413,
                                detail=(
                                    f"Límite óptimo superado: el lote supera el máximo de "
                                    f"{cfg.max_batch_upload_mb} MB (1 GB) por carga para evitar "
                                    "saturar el equipo. Divide los archivos en lotes más pequeños."
                                ),
                            )
                        handle.write(chunk)
                registered.append(await asyncio.to_thread(service.register_file, dest, actor=actor))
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
            outcome = service.process_documents(
                body.document_ids,
                actor=body.actor,
                allow_lossy=body.allow_lossy,
                preserve_metadata=body.preserve_metadata,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if body.auto_cloud_provider:
            uploaded: list[dict[str, Any]] = []
            sync_errors: list[dict[str, str]] = []
            for item in outcome.get("results", []):
                if not item.get("downloadable"):
                    continue
                jid = str(item["job_id"])
                path = service.get_download_path(jid)
                if path is None:
                    continue
                sha_hex = str(item.get("sha256_output") or "") or service.storage.compute_sha256(
                    path
                )
                try:
                    res = service.cloud.upload_validated_file(
                        body.auto_cloud_provider,
                        local_path=path,
                        sha256_hex=sha_hex,
                        actor=body.actor,
                        job_id=jid,
                    )
                    uploaded.append(res.model_dump(mode="json"))
                except CloudStorageError as exc:
                    sync_errors.append({"job_id": jid, "error": str(exc)})
            outcome["cloud_sync"] = {
                "provider_id": body.auto_cloud_provider,
                "uploaded": uploaded,
                "errors": sync_errors,
            }
        return outcome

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

    @api.post("/api/results/clear")
    def clear_results(
        request: Request,
        body: ClearResultsRequestBody,
    ) -> dict[str, Any]:
        auth_user = getattr(request.state, "auth_user", None)
        effective_actor = auth_user.email if auth_user is not None else body.actor
        return service.clear_results(body.job_ids, actor=effective_actor)

    @api.post("/api/results/download-zip")
    def download_results_zip(body: BulkDownloadRequestBody) -> FileResponse:
        zip_name = apply_filename_prefix(
            f"resultados_optimizados_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
            body.filename_prefix,
        )
        return _build_zip_file_response(
            service,
            body.job_ids,
            zip_name,
            filename_prefix=body.filename_prefix,
        )

    @api.get("/api/results/{job_id}/download")
    def download_result(
        job_id: str,
        prefix: str | None = Query(default=None, max_length=60),
    ) -> FileResponse:
        path = service.get_download_path(job_id)
        if path is None:
            raise HTTPException(
                status_code=404, detail="Resultado no disponible o validación no aprobada."
            )
        return FileResponse(path=str(path), filename=apply_filename_prefix(path.name, prefix))

    @api.get("/api/results/{job_id}/preview-pdf")
    def preview_pdf_result(job_id: str) -> FileResponse:
        pdf_path = service.get_preview_pdf_path(job_id)
        if pdf_path is None:
            raise HTTPException(
                status_code=404,
                detail="Vista previa PDF disponible únicamente para documentos PDF validados.",
            )
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{pdf_path.name}"'},
        )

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
                    "Vista previa disponible únicamente para imágenes validadas (PNG/JPG/WebP/GIF)."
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
        request: Request,
        actor: str = Query(default="local_user"),
    ) -> list[dict[str, Any]]:
        effective = _resolve_actor(request, actor)
        return [s.model_dump(mode="json") for s in service.cloud.list_statuses(actor=effective)]

    @api.get("/api/cloud/quotas")
    def list_cloud_quotas(
        request: Request,
        actor: str = Query(default="local_user"),
    ) -> list[dict[str, Any]]:
        effective = _resolve_actor(request, actor)
        return [q.model_dump(mode="json") for q in service.cloud.list_quotas(actor=effective)]

    @api.get("/api/cloud/uploads")
    def list_cloud_uploads(
        request: Request,
        actor: str = Query(default="local_user"),
    ) -> dict[str, list[dict[str, Any]]]:
        effective = _resolve_actor(request, actor)
        return service.cloud.list_uploads_by_job(actor=effective)

    @api.get("/api/cloud/{provider_id}/browse")
    def browse_cloud_provider(
        request: Request,
        provider_id: str,
        folder_id: str | None = Query(default=None),
        search: str | None = Query(default=None),
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, actor)
        try:
            res = service.cloud.browse_provider(
                provider_id, folder_id=folder_id, search=search, actor=effective
            )
            return res.model_dump(mode="json")
        except CloudNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/cloud/{provider_id}/import/{remote_id}")
    def import_cloud_document(
        request: Request,
        provider_id: str,
        remote_id: str,
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, actor)
        service.storage.originals_dir.mkdir(parents=True, exist_ok=True)
        tmp_dest = (service.storage.originals_dir / f"{uuid4().hex[:8]}_cloud_import").resolve()
        try:
            saved_path, orig_name = service.cloud.download_from_provider(
                provider_id, remote_id=remote_id, dest_path=tmp_dest, actor=effective
            )
            safe_name = Path(orig_name).name
            final_dest = (
                service.storage.originals_dir / f"{uuid4().hex[:8]}_{safe_name}"
            ).resolve()
            saved_path.replace(final_dest)
            registered = service.register_file(final_dest, actor=effective)
            return {"provider_id": provider_id, "document": registered}
        except CloudAuthenticationError as exc:
            tmp_dest.unlink(missing_ok=True)
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except CloudNotConfiguredError as exc:
            tmp_dest.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudStorageError as exc:
            tmp_dest.unlink(missing_ok=True)
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.get("/api/cloud/{provider_id}/auth-url")
    def cloud_auth_url(
        request: Request,
        provider_id: str,
        email: str | None = Query(default=None),
        actor: str = Query(default="local_user"),
    ) -> dict[str, str]:
        effective = _resolve_actor(request, actor)
        try:
            url = service.cloud.start_oauth(provider_id, login_hint=email, actor=effective)
            return {"provider_id": provider_id, "auth_url": url}
        except (CloudNotConfiguredError, CloudAuthenticationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.get("/api/auth/me")
    def auth_me(request: Request) -> dict[str, Any]:
        token = request.cookies.get(_SESSION_COOKIE_NAME)
        session = service.auth.verify_session_token(token)
        statuses = service.cloud.list_statuses(actor=session.email if session else "local_user")
        oauth_providers = [
            {
                "provider_id": s.provider_id,
                "display_name": s.display_name,
                "configured": s.configured,
                "connected": s.connected,
                "account_label": s.account_label,
            }
            for s in statuses
            if s.auth_type == "oauth2"
        ]
        return {
            "auth_enabled": service.auth.auth_enabled,
            "require_2fa": service.auth.require_2fa,
            "smtp_configured": service.auth.smtp_configured,
            "authenticated": session is not None,
            "user": session.model_dump(mode="json") if session else None,
            "oauth_providers": oauth_providers,
        }

    @api.post("/api/auth/login-email")
    def auth_login_email(request: Request, body: EmailLoginRequestBody) -> dict[str, Any]:
        client_host = request.client.host if request.client else "local"
        if not auth_limiter.allow(f"login:{client_host}"):
            logger.warning(
                "api_auth_rate_limited",
                module_folder="app/api",
                endpoint="/api/auth/login-email",
                client_host=client_host,
            )
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos de inicio de sesión. Espera un minuto.",
            )
        try:
            clean_email = service.auth.validate_email(body.email)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        chosen = body.provider_id or detect_provider_for_email(clean_email) or "gdrive"
        if body.prefer_otp or chosen == "email_otp":
            try:
                challenge = service.auth.create_2fa_challenge(email=clean_email, provider_id=chosen)
                return {"mode": "otp_required", "challenge": challenge.model_dump(mode="json")}
            except AuthError as exc:
                raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        try:
            url = service.cloud.start_oauth(chosen, login_hint=clean_email, actor=clean_email)
            return {"mode": "oauth", "provider_id": chosen, "auth_url": url}
        except (CloudNotConfiguredError, CloudAuthenticationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.post("/api/auth/2fa/verify")
    def auth_verify_2fa(
        request: Request, body: Verify2FARequestBody, response: Response
    ) -> dict[str, Any]:
        client_host = request.client.host if request.client else "local"
        if not auth_limiter.allow(f"2fa:{client_host}"):
            logger.warning(
                "api_auth_rate_limited",
                module_folder="app/api",
                endpoint="/api/auth/2fa/verify",
                client_host=client_host,
            )
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos de verificación 2FA. Espera un minuto.",
            )
        try:
            session, token = service.auth.verify_2fa_challenge(
                challenge_id=body.challenge_id, code=body.code
            )
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

        response.set_cookie(
            key=_SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            secure=_is_secure_cookie(request),
            samesite="lax",
            path="/",
            max_age=cfg.auth_session_ttl_hours * 3600,
        )
        return {"authenticated": True, "user": session.model_dump(mode="json")}

    @api.post("/api/auth/2fa/resend")
    def auth_resend_2fa(request: Request, body: Resend2FARequestBody) -> dict[str, Any]:
        client_host = request.client.host if request.client else "local"
        if not auth_limiter.allow(f"2fa_resend:{client_host}"):
            raise HTTPException(
                status_code=429,
                detail="Demasiadas solicitudes de reenvío. Espera un minuto.",
            )
        try:
            challenge = service.auth.resend_2fa_challenge(body.challenge_id)
            return {"challenge": challenge.model_dump(mode="json")}
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response) -> dict[str, bool]:
        service.auth.revoke_session(request.cookies.get(_SESSION_COOKIE_NAME))
        response.delete_cookie(key=_SESSION_COOKIE_NAME, path="/")
        return {"logged_out": True}

    @api.post("/api/auth/smtp/test")
    def auth_smtp_test(
        request: Request,
        email: str | None = Query(default=None),
    ) -> dict[str, str]:
        target_email = email or getattr(request.state, "auth_email", None)
        if not target_email:
            raise HTTPException(
                status_code=400,
                detail="Indica un correo electrónico o inicia sesión para enviar la prueba SMTP.",
            )
        try:
            service.auth.send_test_email(to_email=target_email)
            return {"status": "sent", "recipient": target_email}
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.get("/api/auth/2fa/status")
    def auth_2fa_status(
        request: Request,
        email: str | None = Query(default=None),
    ) -> dict[str, Any]:
        target = getattr(request.state, "auth_email", None) or email
        if not target or "@" not in target:
            return {
                "email": target or "",
                "enabled": False,
                "smtp_configured": service.auth.smtp_configured,
                "backup_codes_remaining": 0,
                "backup_codes_total": 8,
                "enabled_at": None,
                "updated_at": None,
            }
        try:
            return service.auth.get_user_2fa_status(target).model_dump(mode="json")
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.post("/api/auth/2fa/enable")
    def auth_2fa_enable(
        request: Request,
        email: str | None = Query(default=None),
    ) -> dict[str, Any]:
        target = getattr(request.state, "auth_email", None) or email
        if not target:
            raise HTTPException(
                status_code=400,
                detail="Inicia sesión con tu correo real para activar el doble factor (2FA).",
            )
        try:
            status, backup_codes = service.auth.enable_user_2fa(target, regenerate=False)
            return {
                "status": status.model_dump(mode="json"),
                "backup_codes": backup_codes,
                "email_sent": True,
            }
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.post("/api/auth/2fa/backup-codes/regenerate")
    def auth_2fa_regenerate_codes(
        request: Request,
        email: str | None = Query(default=None),
    ) -> dict[str, Any]:
        target = getattr(request.state, "auth_email", None) or email
        if not target:
            raise HTTPException(
                status_code=400,
                detail="Inicia sesión con tu correo real para regenerar códigos de respaldo.",
            )
        try:
            status, backup_codes = service.auth.enable_user_2fa(target, regenerate=True)
            return {
                "status": status.model_dump(mode="json"),
                "backup_codes": backup_codes,
                "email_sent": True,
            }
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.post("/api/auth/2fa/disable")
    def auth_2fa_disable(
        request: Request,
        email: str | None = Query(default=None),
    ) -> dict[str, Any]:
        target = getattr(request.state, "auth_email", None) or email
        if not target:
            raise HTTPException(
                status_code=400,
                detail="Inicia sesión con tu correo real para desactivar el doble factor (2FA).",
            )
        try:
            status = service.auth.disable_user_2fa(target)
            return {"status": status.model_dump(mode="json")}
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    @api.get("/api/cloud/{provider_id}/callback")
    def cloud_oauth_callback(
        request: Request,
        provider_id: str,
        code: str | None = Query(default=None),
        state: str | None = Query(default=None),
        error: str | None = Query(default=None),
        error_description: str | None = Query(default=None),
        actor: str | None = Query(default=None),
    ) -> RedirectResponse:
        if error:
            msg = error_description or f"Autorización cancelada o denegada ({error})."
            logger.warning(
                "cloud_oauth_callback_provider_error",
                module_folder=f"app/storage/cloud/{provider_id}",
                provider=provider_id,
                error=msg,
            )
            return RedirectResponse(url=f"/?{urlencode({'auth_error': msg})}", status_code=302)
        if not code or not state:
            err_qs = urlencode({"auth_error": "Respuesta OAuth incompleta. Intenta de nuevo."})
            return RedirectResponse(url=f"/?{err_qs}", status_code=302)
        try:
            status = service.cloud.complete_oauth(provider_id, code=code, state=state, actor=actor)
            real_email = status.account_label
            if real_email and service.auth.auth_enabled:
                if service.auth.is_2fa_required_for_user(real_email):
                    challenge = service.auth.create_2fa_challenge(
                        email=real_email, provider_id=provider_id
                    )
                    qs = urlencode(
                        {
                            "auth_2fa_challenge": challenge.challenge_id,
                            "email": challenge.masked_email,
                            "provider": provider_id,
                            "ttl": str(challenge.expires_in_seconds),
                        }
                    )
                    return RedirectResponse(url=f"/?{qs}", status_code=302)

                _session, token = service.auth.issue_session(
                    email=real_email, provider_id=provider_id, verified_2fa=False
                )
                redirect = RedirectResponse(url=f"/?cloud_connected={provider_id}", status_code=302)
                redirect.set_cookie(
                    key=_SESSION_COOKIE_NAME,
                    value=token,
                    httponly=True,
                    secure=_is_secure_cookie(request),
                    samesite="lax",
                    path="/",
                    max_age=cfg.auth_session_ttl_hours * 3600,
                )
                return redirect

            return RedirectResponse(url="/?cloud_connected=" + provider_id, status_code=302)
        except (CloudAuthenticationError, AuthError, CloudStorageError) as exc:
            return RedirectResponse(
                url=f"/?{urlencode({'auth_error': str(exc)})}",
                status_code=302,
            )

    @api.post("/api/cloud/{provider_id}/disconnect")
    def cloud_disconnect(
        request: Request,
        provider_id: str,
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, actor)
        try:
            status = service.cloud.disconnect(provider_id, actor=effective)
            return status.model_dump(mode="json")
        except CloudNotConfiguredError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/api/cloud/{provider_id}/upload/{job_id}")
    def cloud_upload_result(
        request: Request,
        provider_id: str,
        job_id: str,
        actor: str = Query(default="local_user"),
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, actor)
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
                actor=effective,
                job_id=job_id,
            )
            return res.model_dump(mode="json")
        except CloudNotConfiguredError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except CloudAuthenticationError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except CloudStorageError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @api.post("/api/cloud/{provider_id}/upload-batch")
    def cloud_upload_batch(
        request: Request,
        provider_id: str,
        body: CloudBatchUploadRequestBody,
    ) -> dict[str, Any]:
        effective = _resolve_actor(request, body.actor)
        if body.as_zip:
            service.storage.staging_dir.mkdir(parents=True, exist_ok=True)
            zip_name = apply_filename_prefix(
                f"lote_optimizado_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip",
                body.filename_prefix,
            )
            tmp_zip = (service.storage.staging_dir / f"cloud_{uuid4().hex[:10]}.zip").resolve()
            try:
                count = service.create_results_zip(
                    body.job_ids,
                    target_zip=tmp_zip,
                    filename_prefix=body.filename_prefix,
                )
                if count == 0:
                    raise HTTPException(
                        status_code=404,
                        detail="Ninguno de los resultados seleccionados está aprobado para subir.",
                    )
                sha_hex = service.storage.compute_sha256(tmp_zip)
                res = service.cloud.upload_validated_file(
                    provider_id,
                    local_path=tmp_zip,
                    sha256_hex=sha_hex,
                    remote_name=zip_name,
                    actor=effective,
                )
                for jid in body.job_ids:
                    if service.get_download_path(jid) is not None:
                        service.cloud.record_job_upload(res, actor=effective, job_id=jid)
                return {
                    "provider_id": provider_id,
                    "mode": "zip",
                    "uploaded": [res.model_dump(mode="json")],
                    "errors": [],
                }
            except CloudNotConfiguredError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            except CloudAuthenticationError as exc:
                raise HTTPException(status_code=401, detail=str(exc)) from exc
            except CloudStorageError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            finally:
                tmp_zip.unlink(missing_ok=True)

        uploaded: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        for job_id in body.job_ids:
            path = service.get_download_path(job_id)
            if path is None:
                errors.append({"job_id": job_id, "error": "Resultado no disponible o no aprobado."})
                continue
            sha_hex = service.storage.compute_sha256(path)
            try:
                res = service.cloud.upload_validated_file(
                    provider_id,
                    local_path=path,
                    sha256_hex=sha_hex,
                    remote_name=apply_filename_prefix(path.name, body.filename_prefix),
                    actor=effective,
                    job_id=job_id,
                )
                uploaded.append(res.model_dump(mode="json"))
            except CloudStorageError as exc:
                errors.append({"job_id": job_id, "error": str(exc)})
        return {
            "provider_id": provider_id,
            "mode": "files",
            "uploaded": uploaded,
            "errors": errors,
        }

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
    *,
    filename_prefix: str | None = None,
) -> FileResponse:
    service.storage.staging_dir.mkdir(parents=True, exist_ok=True)
    tmp_zip = (service.storage.staging_dir / f"export_{uuid4().hex[:10]}.zip").resolve()
    count = service.create_results_zip(
        job_ids, target_zip=tmp_zip, filename_prefix=filename_prefix
    )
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
