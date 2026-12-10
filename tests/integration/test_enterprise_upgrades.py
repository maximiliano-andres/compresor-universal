"""Pruebas de integración para las mejoras empresariales (ZIP masivo, PDF JPEG, SSE, seguridad)."""

from __future__ import annotations

import io
import time
import zipfile
from pathlib import Path

import pikepdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.main import create_app
from app.core import json_fast
from app.core.config import Settings
from app.integrity.pipeline import DocumentPipeline
from tests.fixtures.generator import (
    create_admin_json,
    create_finance_pdf,
    create_unoptimized_png,
)


@pytest.mark.integration
def test_bulk_zip_download_by_selection_and_by_batch_with_manifest(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, max_workers=2)
    with TestClient(create_app(settings)) as client:
        pdf_path = create_finance_pdf(tmp_path / "f1.pdf")
        png_path = create_unoptimized_png(tmp_path / "p1.png", 200, 150)
        json_path = create_admin_json(tmp_path / "j1.json")

        with pdf_path.open("rb") as f1, png_path.open("rb") as f2, json_path.open("rb") as f3:
            up = client.post(
                "/api/files/upload?actor=zip_tester",
                files=[
                    ("files", ("f1.pdf", f1, "application/pdf")),
                    ("files", ("p1.png", f2, "image/png")),
                    ("files", ("j1.json", f3, "application/json")),
                ],
            )
        assert up.status_code == 200
        doc_ids = [d["document_id"] for d in up.json()["registered"]]

        sub = client.post(
            "/api/batches/submit",
            json={"document_ids": doc_ids, "allow_lossy": False, "actor": "zip_tester"},
        )
        assert sub.status_code == 200
        batch_id = sub.json()["batch_id"]

        # Probar stream SSE hasta estado terminal
        sse_events: list[dict[str, object]] = []
        with client.stream("GET", f"/api/batches/{batch_id}/stream") as stream_res:
            assert stream_res.status_code == 200
            assert "text/event-stream" in stream_res.headers["content-type"]
            for line in stream_res.iter_lines():
                if line.startswith("data: "):
                    sse_events.append(json_fast.loads(line[6:]))
        assert len(sse_events) >= 1
        assert sse_events[-1]["status"] == "completed"

        # Descarga ZIP del lote completo
        batch_zip_res = client.get(f"/api/batches/{batch_id}/download-zip")
        assert batch_zip_res.status_code == 200
        assert batch_zip_res.headers["content-type"] == "application/zip"

        with zipfile.ZipFile(io.BytesIO(batch_zip_res.content), "r") as zf:
            assert zf.testzip() is None
            names = set(zf.namelist())
            assert "manifest_integridad.json" in names
            assert len(names) == 4  # 3 archivos + manifiesto
            manifest = json_fast.loads(zf.read("manifest_integridad.json"))
            assert manifest["total_files"] == 3
            assert manifest["total_saved_bytes"] > 0

        # Descarga ZIP por selección explícita de job_ids
        results = client.get("/api/results").json()
        job_ids = [r["job_id"] for r in results[:2]]
        sel_zip_res = client.post("/api/results/download-zip", json={"job_ids": job_ids})
        assert sel_zip_res.status_code == 200
        with zipfile.ZipFile(io.BytesIO(sel_zip_res.content), "r") as zf:
            assert zf.testzip() is None
            manifest_sel = json_fast.loads(zf.read("manifest_integridad.json"))
            assert manifest_sel["total_files"] == 2

        # Staging limpio tras descarga
        assert list(settings.resolved_staging_dir.iterdir()) == []


@pytest.mark.integration
def test_pdf_embedded_jpeg_lossless_optimization(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    # Crear JPEG sin tablas Huffman óptimas y embeberlo en un PDF como DCTDecode
    img = Image.new("RGB", (240, 240))
    px = img.load()
    assert px is not None
    for y in range(240):
        for x in range(240):
            px[x, y] = (x % 256, y % 256, (x + y) % 256)
    jpg_buf = io.BytesIO()
    img.save(jpg_buf, format="JPEG", quality=95)
    raw_jpg = jpg_buf.getvalue()

    pdf_path = pipeline.storage.originals_dir / "escaneado.pdf"
    pdf = pikepdf.new()
    img_stream = pikepdf.Stream(
        pdf,
        raw_jpg,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=240,
        Height=240,
        ColorSpace=pikepdf.Name.DeviceRGB,
        BitsPerComponent=8,
        Filter=pikepdf.Name.DCTDecode,
    )
    page = pikepdf.Page(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Page,
            MediaBox=[0, 0, 240, 240],
            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=img_stream)),
            Contents=pdf.make_stream(b"q 240 0 0 240 0 0 cm /Im0 Do Q"),
        )
    )
    pdf.pages.append(page)
    pdf.save(pdf_path)
    pdf.close()

    outcome = pipeline.process_file(pdf_path)
    assert outcome.status == "published"
    assert outcome.validation is not None and outcome.validation.passed is True
    assert outcome.compression is not None
    assert any("jpeg incrustadas" in w.lower() for w in outcome.compression.warnings)
    assert outcome.published_path is not None
    assert outcome.published_path.stat().st_size < pdf_path.stat().st_size


@pytest.mark.security
def test_http_security_headers_and_upload_rate_limiter(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, upload_rate_limit_per_minute=2)
    with TestClient(create_app(settings)) as client:
        res = client.get("/api/health")
        assert res.status_code == 200
        assert res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["x-frame-options"] == "DENY"
        assert res.headers["referrer-policy"] == "no-referrer"
        assert "default-src 'self'" in res.headers["content-security-policy"]

        # 2 cargas permitidas, la 3ra debe devolver HTTP 429
        for _ in range(2):
            r = client.post(
                "/api/files/upload",
                files=[("files", ("a.json", b'{"a": 1}', "application/json"))],
            )
            assert r.status_code == 200

        blocked = client.post(
            "/api/files/upload",
            files=[("files", ("b.json", b'{"b": 2}', "application/json"))],
        )
        assert blocked.status_code == 429


@pytest.mark.integration
def test_persistent_worker_pool_reused_across_consecutive_batches(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, max_workers=1)
    with TestClient(create_app(settings)) as client:
        for idx in range(2):
            js = create_admin_json(tmp_path / f"batch_{idx}.json")
            with js.open("rb") as h:
                doc_id = client.post(
                    "/api/files/upload",
                    files=[("files", (js.name, h, "application/json"))],
                ).json()["registered"][0]["document_id"]
            bid = client.post("/api/batches/submit", json={"document_ids": [doc_id]}).json()[
                "batch_id"
            ]
            pr: dict[str, object] = {}
            for _ in range(50):
                pr = client.get(f"/api/batches/{bid}").json()
                if pr["status"] == "completed":
                    break
                time.sleep(0.1)
            assert pr.get("status") == "completed"
