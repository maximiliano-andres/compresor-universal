"""Tests reales de mejoras para usuario común: preview PDF inline y renombrado seguro."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.api.service import apply_filename_prefix, sanitize_filename_prefix
from app.core.config import Settings
from tests.fixtures.generator import create_admin_json, create_finance_pdf


def test_filename_prefix_sanitization_blocks_path_traversal() -> None:
    """Verifica que el prefijo de renombrado neutralice Path Traversal y caracteres peligrosos."""
    assert sanitize_filename_prefix("  2026-12_  ") == "2026-12_"
    assert ".." not in sanitize_filename_prefix("../../etc/passwd")
    assert "/" not in sanitize_filename_prefix("../../etc/passwd")
    assert "\\" not in sanitize_filename_prefix("..\\..\\evil")
    assert apply_filename_prefix("factura.pdf", "Facturas") == "Facturas_factura.pdf"
    assert apply_filename_prefix("factura.pdf", "2026-12_") == "2026-12_factura.pdf"
    assert apply_filename_prefix("factura.pdf", None) == "factura.pdf"


def test_pdf_inline_preview_and_prefixed_downloads_real_e2e(tmp_path: Path) -> None:
    """Prueba real end-to-end de vista previa PDF inline, descarga con prefijo y ZIP con prefijo."""
    app = create_app(Settings(data_dir=tmp_path / "data", auth_enabled=False))
    client = TestClient(app)

    pdf_path = tmp_path / "balance.pdf"
    json_path = tmp_path / "datos.json"
    create_finance_pdf(pdf_path)
    create_admin_json(json_path)

    with pdf_path.open("rb") as f_pdf, json_path.open("rb") as f_json:
        up = client.post(
            "/api/files/upload",
            files=[
                ("files", ("balance.pdf", f_pdf, "application/pdf")),
                ("files", ("datos.json", f_json, "application/json")),
            ],
        )
    assert up.status_code == 200
    docs = up.json()["registered"]
    doc_ids = [d["document_id"] for d in docs]

    proc = client.post("/api/process", json={"document_ids": doc_ids})
    assert proc.status_code == 200

    results = client.get("/api/results").json()
    pdf_job = next(r["job_id"] for r in results if r["detected_format"] == "pdf")
    json_job = next(r["job_id"] for r in results if r["detected_format"] == "json")

    # 1. Vista previa inline PDF aprobada + CSP segura (frame-src 'self' y frame-ancestors 'none')
    prev_pdf = client.get(f"/api/results/{pdf_job}/preview-pdf")
    assert prev_pdf.status_code == 200
    assert prev_pdf.headers["content-type"].startswith("application/pdf")
    assert prev_pdf.headers["content-disposition"].startswith("inline;")
    assert prev_pdf.content.startswith(b"%PDF-")
    csp = prev_pdf.headers["content-security-policy"]
    assert "frame-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp

    # 2. Rechazo 404 de preview-pdf para formatos no PDF (JSON)
    prev_json = client.get(f"/api/results/{json_job}/preview-pdf")
    assert prev_json.status_code == 404

    # 3. Descarga individual con prefijo seguro
    dl = client.get(f"/api/results/{pdf_job}/download?prefix=2026-12_")
    assert dl.status_code == 200
    assert "2026-12_" in dl.headers["content-disposition"]
    assert dl.content.startswith(b"%PDF-")

    # 4. Descarga en ZIP aplicando prefijo a cada archivo + manifiesto SHA-256 intacto
    zip_resp = client.post(
        "/api/results/download-zip",
        json={"job_ids": [pdf_job, json_job], "filename_prefix": "Facturas_"},
    )
    assert zip_resp.status_code == 200
    assert "Facturas_" in zip_resp.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(zip_resp.content), "r") as zf:
        names = zf.namelist()
        assert "manifest_integridad.json" in names
        assert any(n.startswith("Facturas_") and n.endswith(".pdf") for n in names)
        assert any(n.startswith("Facturas_") and n.endswith(".json") for n in names)
