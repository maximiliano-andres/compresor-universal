"""Suite de auditoría integral end-to-end (API REST, cola asíncrona, descargas, seguridad y UI)."""

from __future__ import annotations

import io
import json
import re
import time
import zipfile
from pathlib import Path

import docx
import pikepdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pypdf import PdfReader

from app.api.main import create_app
from app.core.config import Settings
from tests.fixtures.generator import (
    create_admin_json,
    create_admin_pptx,
    create_admin_zip_stored,
    create_architecture_tiff,
    create_finance_pdf,
    create_finance_xlsx,
    create_hr_docx,
    create_unoptimized_png,
)


@pytest.mark.integration
def test_full_system_audit_end_to_end_http_batches_downloads_and_security(
    tmp_path: Path,
) -> None:
    """Valida el sistema completo de extremo a extremo a través de la API HTTP real."""
    settings = Settings(data_dir=tmp_path, max_workers=2)
    app = create_app(settings)
    with TestClient(app) as client:
        _run_full_http_audit(client, settings, tmp_path)


def _run_full_http_audit(client: TestClient, settings: Settings, tmp_path: Path) -> None:

    # 1. Frontend React compilado servido correctamente por FastAPI (HTML + JS + CSS)
    root_res = client.get("/")
    assert root_res.status_code == 200
    assert "Compresor Documental Universal Pro" in root_res.text
    asset_matches = re.findall(r'(?:src|href)="(/assets/[^"]+)"', root_res.text)
    assert len(asset_matches) >= 2, "El build React debe exponer al menos bundle JS y CSS."
    for asset_url in asset_matches:
        asset_res = client.get(asset_url)
        assert asset_res.status_code == 200
        assert len(asset_res.content) > 100

    # 2. Health y matriz completa de formatos
    assert client.get("/api/health").json()["status"] == "ok"
    formats_res = client.get("/api/formats")
    assert formats_res.status_code == 200
    formats_payload = formats_res.json()
    assert formats_payload["total_formats"] >= 55

    # 3. Generar lote empresarial real + archivos adversarios/bloqueados
    src_dir = tmp_path / "inputs"
    src_dir.mkdir()
    pdf_path = create_finance_pdf(src_dir / "finanzas.pdf")
    xlsx_path = create_finance_xlsx(src_dir / "finanzas.xlsx")
    docx_path = create_hr_docx(src_dir / "rrhh.docx", src_dir)
    pptx_path = create_admin_pptx(src_dir / "admin.pptx", src_dir)
    png_path = create_unoptimized_png(src_dir / "plano_arq.png", 320, 240)
    tiff_path = create_architecture_tiff(src_dir / "planos_arq.tiff")
    zip_path = create_admin_zip_stored(src_dir / "paquete_admin.zip")
    json_path = create_admin_json(src_dir / "config_admin.json")

    # Casos bloqueados / seguridad
    dwg_path = src_dir / "propietario.dwg"
    dwg_path.write_bytes(b"AC1032" + b"\x00" * 64)
    pfx_path = src_dir / "certificado.pfx"
    pfx_path.write_bytes(
        b"\x30\x82\x01\x00\x02\x01\x03\x30\x82\x00\x50"
        b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"
        + b"\x00" * 16
    )
    fake_exe_pdf = src_dir / "falso_ejecutable.pdf"
    fake_exe_pdf.write_bytes(b"MZ\x90\x00\x03\x00\x00\x00" + b"\x00" * 64)
    xxe_xml = src_dir / "ataque_xxe.xml"
    xxe_xml.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>\n'
        "<root>&xxe;</root>\n",
        encoding="utf-8",
    )

    all_paths = [
        pdf_path,
        xlsx_path,
        docx_path,
        pptx_path,
        png_path,
        tiff_path,
        zip_path,
        json_path,
        dwg_path,
        pfx_path,
        fake_exe_pdf,
        xxe_xml,
    ]

    # 4. Subir todos los archivos por HTTP multipart
    handles = [p.open("rb") for p in all_paths]
    try:
        upload_res = client.post(
            "/api/files/upload?actor=auditor_qa",
            files=[
                ("files", (p.name, h, "application/octet-stream"))
                for p, h in zip(all_paths, handles, strict=True)
            ],
        )
    finally:
        for h in handles:
            h.close()

    assert upload_res.status_code == 200
    upload_data = upload_res.json()
    assert upload_data["errors"] == []
    assert len(upload_data["registered"]) == len(all_paths)

    by_name = {d["filename"].split("_", 1)[1]: d for d in upload_data["registered"]}
    assert by_name["propietario.dwg"]["risk_level"] == "blocked"
    assert by_name["certificado.pfx"]["risk_level"] == "blocked"
    assert by_name["falso_ejecutable.pdf"]["risk_level"] == "blocked"
    assert by_name["falso_ejecutable.pdf"]["detected_format"] == "unknown"

    # 5. Simulación real (Modo 2) en PDF y PNG
    for fname in ("finanzas.pdf", "plano_arq.png"):
        sim_res = client.post(
            f"/api/files/estimate/{by_name[fname]['document_id']}?mode=simulation&actor=auditor_qa"
        )
        assert sim_res.status_code == 200
        sim_est = sim_res.json()["estimate"]
        assert sim_est["mode"] == "simulation"
        assert sim_est["confidence"] == "high"
        assert sim_est["saved_bytes"] > 0

    # 6. Enviar lote asíncrono real (/api/batches/submit) con duplicado intencional + XXE
    processable_names = [
        "finanzas.pdf",
        "finanzas.xlsx",
        "rrhh.docx",
        "admin.pptx",
        "plano_arq.png",
        "planos_arq.tiff",
        "paquete_admin.zip",
        "config_admin.json",
        "ataque_xxe.xml",
    ]
    batch_doc_ids = [by_name[n]["document_id"] for n in processable_names]
    # Añadimos duplicado de finanzas.pdf para validar deduplicación en lote
    batch_doc_ids.append(by_name["finanzas.pdf"]["document_id"])

    submit_res = client.post(
        "/api/batches/submit",
        json={
            "document_ids": batch_doc_ids,
            "allow_lossy": False,
            "preserve_metadata": True,
            "actor": "auditor_qa",
        },
    )
    assert submit_res.status_code == 200
    submitted = submit_res.json()
    assert submitted["queued_jobs"] == 9
    assert submitted["skipped_duplicates"] == 1
    batch_id = submitted["batch_id"]

    # Polling real hasta estado terminal
    progress: dict[str, object] = {}
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        prog_res = client.get(f"/api/batches/{batch_id}")
        assert prog_res.status_code == 200
        progress = prog_res.json()
        if progress["status"] in {"completed", "completed_with_errors", "failed", "cancelled"}:
            break
        time.sleep(0.15)

    assert progress["progress_pct"] == 100.0
    # 8 documentos válidos completados/skipped + 1 XXE fallido/bloqueado
    assert progress["status"] == "completed_with_errors"
    counts = progress["counts"]
    assert isinstance(counts, dict)
    assert counts["failed"] == 1
    assert counts["completed"] + counts["skipped"] == 8

    # 7. Verificar resultados y re-abrir cada archivo descargado por HTTP con motores independientes
    results_res = client.get("/api/results")
    assert results_res.status_code == 200
    results = results_res.json()
    res_by_name = {r["filename"].split("_", 1)[1]: r for r in results}

    # XXE no puede descargarse
    assert res_by_name["ataque_xxe.xml"]["downloadable"] is False
    xxe_dl_url = f"/api/results/{res_by_name['ataque_xxe.xml']['job_id']}/download"
    assert client.get(xxe_dl_url).status_code == 404

    # PDF descargado: válido en pikepdf y pypdf, menor tamaño y 3 páginas
    dl_pdf = client.get(f"/api/results/{res_by_name['finanzas.pdf']['job_id']}/download")
    assert dl_pdf.status_code == 200
    assert len(dl_pdf.content) < pdf_path.stat().st_size
    with pikepdf.open(io.BytesIO(dl_pdf.content)) as pike:
        assert len(pike.pages) == 3
    assert len(PdfReader(io.BytesIO(dl_pdf.content)).pages) == 3

    # DOCX descargado: válido en python-docx
    dl_docx = client.get(f"/api/results/{res_by_name['rrhh.docx']['job_id']}/download")
    assert dl_docx.status_code == 200
    loaded_docx = docx.Document(io.BytesIO(dl_docx.content))
    assert len(loaded_docx.paragraphs) >= 15

    # PPTX descargado: válido en python-pptx
    dl_pptx = client.get(f"/api/results/{res_by_name['admin.pptx']['job_id']}/download")
    assert dl_pptx.status_code == 200
    loaded_pptx = Presentation(io.BytesIO(dl_pptx.content))
    assert len(loaded_pptx.slides) == 3

    # PNG descargado: píxeles 100% idénticos al original
    dl_png = client.get(f"/api/results/{res_by_name['plano_arq.png']['job_id']}/download")
    assert dl_png.status_code == 200
    with Image.open(png_path) as orig_img, Image.open(io.BytesIO(dl_png.content)) as dl_img:
        assert orig_img.size == dl_img.size
        assert orig_img.tobytes() == dl_img.convert(orig_img.mode).tobytes()

    # ZIP descargado: CRC32 íntegro
    dl_zip = client.get(f"/api/results/{res_by_name['paquete_admin.zip']['job_id']}/download")
    assert dl_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(dl_zip.content), "r") as zf:
        assert zf.testzip() is None

    # JSON descargado: semánticamente idéntico
    dl_json = client.get(f"/api/results/{res_by_name['config_admin.json']['job_id']}/download")
    assert dl_json.status_code == 200
    assert json.loads(dl_json.content.decode("utf-8")) == json.loads(
        json_path.read_text(encoding="utf-8")
    )

    # 8. Dashboard, Auditoría y Exportación CSV/JSON
    dash = client.get("/api/dashboard").json()
    assert dash["total_documents_registered"] == len(all_paths)
    assert dash["successful_operations"] == 8
    assert dash["failed_operations"] == 1
    assert dash["saved_bytes"] > 0

    audit_csv = client.get("/api/audit/export?format=csv&actor=auditor_qa")
    assert audit_csv.status_code == 200
    assert "auditor_qa" in audit_csv.text

    audit_json = client.get("/api/audit/export?format=json&actor=auditor_qa")
    assert audit_json.status_code == 200
    assert len(json.loads(audit_json.text)) >= len(all_paths)

    # 9. Cero temporales huérfanos en staging_temp/
    assert list(settings.resolved_staging_dir.iterdir()) == []
