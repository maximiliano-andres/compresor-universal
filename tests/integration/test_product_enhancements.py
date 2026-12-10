"""Pruebas de integración para launchers, PDF escaneado Lossy, limpieza, CLI/watch y preview."""

from __future__ import annotations

from pathlib import Path

import pikepdf
import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.cli import run_batch_cli, watch_directory_once
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.integrity.pipeline import DocumentPipeline
from tests.fixtures.generator import (
    create_admin_json,
    create_finance_pdf,
    create_unoptimized_png,
)


@pytest.mark.integration
def test_pdf_lossy_scanned_image_optimization(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    # Crear PDF con imagen RGB raw de 600x400 simulando documento escaneado pesado
    width, height = 600, 400
    raw_rgb = bytes(
        ((x * 3) % 256 if c == 0 else ((y * 5) % 256 if c == 1 else (x + y) % 256))
        for y in range(height)
        for x in range(width)
        for c in range(3)
    )
    pdf_path = pipeline.storage.originals_dir / "escaneado_pesado.pdf"
    pdf = pikepdf.new()
    img_stream = pikepdf.Stream(
        pdf,
        raw_rgb,
        Type=pikepdf.Name.XObject,
        Subtype=pikepdf.Name.Image,
        Width=width,
        Height=height,
        ColorSpace=pikepdf.Name.DeviceRGB,
        BitsPerComponent=8,
    )
    page = pikepdf.Page(
        pikepdf.Dictionary(
            Type=pikepdf.Name.Page,
            MediaBox=[0, 0, width, height],
            Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=img_stream)),
            Contents=pdf.make_stream(b"q 600 0 0 400 0 0 cm /Im0 Do Q"),
        )
    )
    pdf.pages.append(page)
    pdf.save(pdf_path, compress_streams=False)
    pdf.close()

    outcome = pipeline.process_file(pdf_path, allow_lossy=True)
    assert outcome.status == "published"
    assert outcome.compression is not None
    assert outcome.compression.compression_mode == CompressionMode.LOSSY
    assert outcome.validation is not None and outcome.validation.passed is True
    assert outcome.published_path is not None
    assert outcome.published_path.stat().st_size < pdf_path.stat().st_size // 5


@pytest.mark.integration
def test_storage_stats_manual_cleanup_and_image_preview_api(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        png = create_unoptimized_png(tmp_path / "muestra.png", 160, 120)
        pdf = create_finance_pdf(tmp_path / "factura.pdf")

        with png.open("rb") as f1, pdf.open("rb") as f2:
            up = client.post(
                "/api/files/upload",
                files=[
                    ("files", ("muestra.png", f1, "image/png")),
                    ("files", ("factura.pdf", f2, "application/pdf")),
                ],
            )
        assert up.status_code == 200
        doc_ids = [d["document_id"] for d in up.json()["registered"]]

        proc = client.post("/api/process", json={"document_ids": doc_ids})
        assert proc.status_code == 200
        results = proc.json()["results"]
        png_job = next(r for r in results if r["detected_format"] == "png")
        pdf_job = next(r for r in results if r["detected_format"] == "pdf")

        # Preview de imagen Antes y Después funciona; para PDF devuelve 400
        prev_orig = client.get(f"/api/results/{png_job['job_id']}/preview?version=original")
        prev_proc = client.get(f"/api/results/{png_job['job_id']}/preview?version=processed")
        assert prev_orig.status_code == 200 and prev_orig.headers["content-type"] == "image/png"
        assert prev_proc.status_code == 200 and prev_proc.headers["content-type"] == "image/png"
        assert client.get(f"/api/results/{pdf_job['job_id']}/preview").status_code == 400

        # Estadísticas de almacenamiento
        stats_before = client.get("/api/storage/stats").json()
        assert stats_before["originals"]["files"] == 2
        assert stats_before["processed"]["files"] == 2

        # Limpieza sin confirm=true debe rechazarse (HTTP 400)
        bad_clean = client.post(
            "/api/storage/cleanup",
            json={"target": "processed", "confirm": False},
        )
        assert bad_clean.status_code == 400

        # Limpieza confirmada vacía processed/ pero preserva originals/ 100% intactos
        ok_clean = client.post(
            "/api/storage/cleanup",
            json={"target": "processed", "confirm": True, "actor": "admin_qa"},
        )
        assert ok_clean.status_code == 200
        payload = ok_clean.json()
        assert payload["removed_files"] == 2
        assert payload["stats"]["processed"]["files"] == 0
        assert payload["stats"]["originals"]["files"] == 2


@pytest.mark.integration
def test_cli_run_and_watch_folder_modes(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    inbox = tmp_path / "inbox"
    outbox = tmp_path / "outbox"
    inbox.mkdir()

    create_admin_json(inbox / "datos.json")
    create_finance_pdf(inbox / "factura.pdf")

    # 1. Modo run
    outcomes = run_batch_cli(inbox, settings=settings, output_dir=outbox)
    assert len(outcomes) == 2
    assert all(o.status == "published" for o in outcomes)
    assert (outbox / "datos.json").is_file()
    assert (outbox / "factura.pdf").is_file()

    # 2. Modo watch (primera pasada procesa, segunda sin cambios no reprocesa)
    pipeline = DocumentPipeline(settings)
    seen: dict[Path, tuple[int, int]] = {}
    outbox_watch = tmp_path / "outbox_watch"
    first_pass = watch_directory_once(
        inbox, seen_signatures=seen, pipeline=pipeline, output_dir=outbox_watch
    )
    assert len(first_pass) == 2
    second_pass = watch_directory_once(
        inbox, seen_signatures=seen, pipeline=pipeline, output_dir=outbox_watch
    )
    assert len(second_pass) == 0


@pytest.mark.unit
def test_one_click_launchers_exist() -> None:
    root = Path(__file__).resolve().parents[2]
    assert (root / "start.command").is_file()
    assert (root / "start.bat").is_file()
