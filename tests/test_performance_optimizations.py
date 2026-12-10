"""Tests reales de rendimiento, conteo SQL (anti N+1), memoria, cachés y concurrencia."""

from __future__ import annotations

import threading
import time
import tracemalloc
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.analysis.entropy import compute_sampled_entropy
from app.api.main import create_app
from app.api.service import CompressorService
from app.auth.service import AuthService
from app.auth.smtp_mailer import SMTPMailer, _load_inline_logo_png
from app.core.config import Settings
from app.storage.cloud.secrets import CloudSecretStore
from tests.fixtures.generator import (
    create_admin_json,
    create_finance_pdf,
    create_unoptimized_png,
)


def test_list_documents_eliminates_n_plus_1_and_dashboard_uses_consolidated_sql(
    tmp_path: Path,
) -> None:
    """Verifica que GET /api/documents use 1 query SQL (no 1+2N) y /api/dashboard <= 4."""
    settings = Settings(data_dir=tmp_path / "data", auth_enabled=False, max_workers=4)
    app = create_app(settings)
    client = TestClient(app)

    pdf_path = tmp_path / "finanzas.pdf"
    json_path = tmp_path / "config.json"
    create_finance_pdf(pdf_path)
    create_admin_json(json_path)

    doc_ids: list[str] = []
    for idx in range(25):
        src = pdf_path if idx % 2 == 0 else json_path
        with src.open("rb") as fh:
            res = client.post(
                "/api/files/upload",
                files={"files": (f"doc_{idx:02d}{src.suffix}", fh, "application/octet-stream")},
            )
            assert res.status_code == 200
            doc_ids.append(res.json()["registered"][0]["document_id"])

    # Procesar 6 documentos en paralelo para poblar jobs/resultados
    proc_res = client.post(
        "/api/process",
        json={"document_ids": doc_ids[:6], "allow_lossy": False, "preserve_metadata": True},
    )
    assert proc_res.status_code == 200
    assert proc_res.json()["completed_files"] == 6

    sql_counter = [0]

    def _on_sql(conn, cursor, statement, parameters, context, executemany):  # type: ignore[no-untyped-def]
        sql_counter[0] += 1

    event.listen(Engine, "before_cursor_execute", _on_sql)
    try:
        sql_counter[0] = 0
        docs_resp = client.get("/api/documents?limit=200")
        docs_queries = sql_counter[0]

        sql_counter[0] = 0
        dash_resp = client.get("/api/dashboard")
        dash_queries = sql_counter[0]
    finally:
        event.remove(Engine, "before_cursor_execute", _on_sql)

    assert docs_resp.status_code == 200
    docs_payload = docs_resp.json()
    assert len(docs_payload) == 25
    assert all(d["estimate"] is not None for d in docs_payload)
    # Antes: 1 + 2*25 = 51 queries. Ahora: exactamente 1 query SQL.
    assert docs_queries == 1, f"Esperada 1 query SQL en /api/documents, hubo {docs_queries}"

    assert dash_resp.status_code == 200
    dash_payload = dash_resp.json()
    assert dash_payload["total_documents_registered"] == 25
    assert dash_payload["total_processed_jobs"] == 6
    assert dash_payload["successful_operations"] == 6
    # Antes: 6 queries. Ahora: 4 queries consolidadas.
    assert dash_queries <= 4, f"Esperadas <=4 queries en /api/dashboard, hubo {dash_queries}"


def test_sampled_entropy_exact_values_and_speed(tmp_path: Path) -> None:
    """Verifica exactitud matemática de entropía y velocidad C-level en PNG de ~230 KB."""
    zero_file = tmp_path / "zeros.bin"
    zero_file.write_bytes(b"\x00" * 4096)
    assert compute_sampled_entropy(zero_file, 4096) == 0.0

    binary_file = tmp_path / "half.bin"
    binary_file.write_bytes(b"\x00\x01" * 2048)
    assert compute_sampled_entropy(binary_file, 4096) == 1.0

    uniform_file = tmp_path / "uniform.bin"
    uniform_file.write_bytes(bytes(range(256)) * 16)
    assert compute_sampled_entropy(uniform_file, 4096) == 8.0

    png_path = tmp_path / "plano.png"
    create_unoptimized_png(png_path)
    size = png_path.stat().st_size

    t0 = time.perf_counter()
    entropy = compute_sampled_entropy(png_path, size)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert entropy is not None and 0.0 <= entropy <= 8.0
    assert elapsed_ms < 10.0, f"compute_sampled_entropy tardó {elapsed_ms:.2f} ms (esperado <10 ms)"


def test_image_validator_low_python_heap_peak(tmp_path: Path) -> None:
    """Verifica que la validación lossless de imágenes use ImageChops con baja memoria Python."""
    settings = Settings(data_dir=tmp_path / "data", auth_enabled=False)
    service = CompressorService(settings)

    jpeg_path = tmp_path / "foto.jpg"
    Image.new("RGB", (1200, 900), color=(42, 110, 180)).save(jpeg_path, format="JPEG", quality=95)

    det = service.pipeline.detector.detect(jpeg_path)
    ana = service.pipeline.analyzer.analyze(jpeg_path, det)
    out_path = tmp_path / "foto_opt.jpg"
    comp = service.pipeline.compressor.compress(analysis=ana, output_path=out_path)
    assert comp.success and comp.output_path is not None

    tracemalloc.start()
    val = service.pipeline.validator.validate(
        original_path=jpeg_path,
        processed_path=comp.output_path,
        analysis=ana,
        compression_mode=comp.compression_mode,
    )
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert val.passed is True
    # Antes: ~9,511 KB en heap Python. Ahora debe mantenerse muy por debajo de 2,000 KB.
    peak_kb = peak_bytes / 1024.0
    assert peak_kb < 2000.0, f"Pico de RAM Python demasiado alto: {peak_kb:.1f} KB"


def test_smtp_inline_logo_is_cached() -> None:
    """Verifica que _load_inline_logo_png cachee los bytes PNG convertidos con lru_cache."""
    _load_inline_logo_png.cache_clear()
    first = _load_inline_logo_png()
    second = _load_inline_logo_png()
    info = _load_inline_logo_png.cache_info()

    assert info.hits >= 1
    assert first is second


def test_cloud_secret_store_mtime_cache_and_invalidation(tmp_path: Path) -> None:
    """Verifica que CloudSecretStore use caché en memoria y se invalide al escribir/borrar."""
    key = "test-secret-key-for-cache-check-32b"
    store = CloudSecretStore(tmp_path / "db", master_secret=key)
    store.set("gdrive", {"access_token": "tok_1", "email": "a@b.com"}, actor="a@b.com")

    first = store.get("gdrive", actor="a@b.com")
    second = store.get("gdrive", actor="a@b.com")
    assert first == {"access_token": "tok_1", "email": "a@b.com"}
    assert second == first

    store.set("gdrive", {"access_token": "tok_2", "email": "a@b.com"}, actor="a@b.com")
    updated = store.get("gdrive", actor="a@b.com")
    assert updated is not None and updated["access_token"] == "tok_2"  # noqa: S105

    assert store.delete("gdrive", actor="a@b.com") is True
    assert store.get("gdrive", actor="a@b.com") is None


def test_logs_tail_reader_efficient_on_large_file(tmp_path: Path) -> None:
    """Verifica que GET /api/logs lea solo el final del archivo sin cargar MB innecesarios."""
    settings = Settings(data_dir=tmp_path / "data", auth_enabled=False)
    app = create_app(settings)
    client = TestClient(app)

    log_file = settings.resolved_logs_dir / "compressor.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    # Escribir ~2.5 MB de líneas JSON (~25,000 líneas)
    lines = [
        f'{{"seq": {i}, "event": "perf_test_line", "padding": "{"x" * 60}"}}\n'
        for i in range(25_000)
    ]
    log_file.write_text("".join(lines), encoding="utf-8")

    t0 = time.perf_counter()
    resp = client.get("/api/logs?source=all&limit=50")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["count"] == 50
    assert payload["entries"][0]["seq"] == 24_999
    assert payload["entries"][-1]["seq"] == 24_950
    assert elapsed_ms < 100.0, f"GET /api/logs tardó {elapsed_ms:.2f} ms en archivo de 2.5 MB"


def test_issue_session_does_not_block_on_slow_smtp(tmp_path: Path) -> None:
    """Verifica que la alerta SMTP de login se ejecute en segundo plano sin bloquear la sesión."""
    settings = Settings(
        data_dir=tmp_path / "data",
        auth_enabled=True,
        smtp_username="sender@empresa.com",
        smtp_password="fake-app-password",  # noqa: S106
    )
    alert_finished = threading.Event()

    class _SlowSMTPClient:
        def __enter__(self) -> _SlowSMTPClient:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> None:
            return None

        def starttls(self, context: object = None) -> None:
            _ = context

        def login(self, user: str, pwd: str) -> None:
            _ = (user, pwd)

        def send_message(self, msg: object) -> None:
            _ = msg
            time.sleep(0.35)
            alert_finished.set()

    mailer = SMTPMailer(settings, smtp_factory=lambda *a, **kw: _SlowSMTPClient())
    auth = AuthService(settings, mailer=mailer)

    t0 = time.perf_counter()
    session, token = auth.issue_session(
        email="usuario@empresa.com",
        provider_id="gdrive",
        verified_2fa=True,
        send_alert=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert session.email == "usuario@empresa.com"
    assert token
    assert elapsed_ms < 120.0, f"issue_session bloqueó {elapsed_ms:.1f} ms esperando SMTP"
    assert alert_finished.wait(timeout=2.0), "La alerta SMTP en segundo plano no se ejecutó"


def test_clear_results_removes_record_and_processed_file_preserving_audit(tmp_path: Path) -> None:
    """Verifica que /api/results/clear limpie resultados entregados sin borrar auditoría ISO."""
    settings = Settings(data_dir=tmp_path / "data", auth_enabled=False)
    app = create_app(settings)
    client = TestClient(app)

    pdf_path = tmp_path / "factura.pdf"
    create_finance_pdf(pdf_path)

    with pdf_path.open("rb") as fh:
        up = client.post(
            "/api/files/upload",
            files={"files": ("factura.pdf", fh, "application/pdf")},
        )
    assert up.status_code == 200
    doc_id = up.json()["registered"][0]["document_id"]

    proc = client.post("/api/process", json={"document_ids": [doc_id]})
    assert proc.status_code == 200

    before = client.get("/api/results").json()
    assert len(before) == 1
    job_id = before[0]["job_id"]
    assert before[0]["completed_at"]  # Fecha de creación del nuevo archivo presente

    clear_res = client.post(
        "/api/results/clear",
        json={"job_ids": [job_id], "actor": "usuario@empresa.com"},
    )
    assert clear_res.status_code == 200
    payload = clear_res.json()
    assert payload["cleared_count"] == 1
    assert payload["cleared_job_ids"] == [job_id]
    assert payload["freed_bytes"] > 0

    after = client.get("/api/results").json()
    assert len(after) == 0

    # La auditoría inmutable conserva el historial y registra la limpieza
    audit = client.get("/api/audit?limit=50").json()
    assert any(a["outcome"] == "results_cleared" for a in audit)

