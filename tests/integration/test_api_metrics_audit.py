"""Pruebas de integración de la API FastAPI, MetricsEngine, AuditEngine y exportación."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.main import create_app
from app.core.config import Settings
from tests.fixtures.generator import create_admin_json, create_finance_pdf


@pytest.mark.integration
def test_api_full_workflow_upload_simulate_process_download_and_audit(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    api = create_app(settings)
    client = TestClient(api)

    # 1. Health y Frontend servido localmente
    assert client.get("/api/health").status_code == 200
    index_res = client.get("/")
    assert index_res.status_code == 200
    assert "Compresor Documental Universal Pro" in index_res.text

    # 2. Subir documentos sintéticos (PDF Finanzas + JSON Administración)
    pdf_file = create_finance_pdf(tmp_path / "factura_api.pdf")
    json_file = create_admin_json(tmp_path / "datos_api.json")

    with pdf_file.open("rb") as f_pdf, json_file.open("rb") as f_json:
        upload_res = client.post(
            "/api/files/upload?actor=ana_finanzas",
            files=[
                ("files", ("factura_api.pdf", f_pdf, "application/pdf")),
                ("files", ("datos_api.json", f_json, "application/json")),
            ],
        )

    assert upload_res.status_code == 200
    uploaded = upload_res.json()
    assert len(uploaded["registered"]) == 2
    assert uploaded["errors"] == []

    doc_ids = [d["document_id"] for d in uploaded["registered"]]
    pdf_doc_id = next(
        d["document_id"] for d in uploaded["registered"] if d["detected_format"] == "pdf"
    )

    # 3. Simulación real (Modo 2) para el PDF
    sim_res = client.post(
        f"/api/files/estimate/{pdf_doc_id}?mode=simulation&actor=ana_finanzas"
    )
    assert sim_res.status_code == 200
    sim_data = sim_res.json()
    assert sim_data["estimate"]["mode"] == "simulation"
    assert sim_data["estimate"]["confidence"] == "high"
    assert sim_data["estimate"]["saved_bytes"] > 0

    # 4. Procesar los documentos seleccionados
    proc_res = client.post(
        "/api/process",
        json={
            "document_ids": doc_ids,
            "allow_lossy": False,
            "preserve_metadata": True,
            "actor": "ana_finanzas",
        },
    )
    assert proc_res.status_code == 200
    batch_data = proc_res.json()
    assert batch_data["status"] == "completed"
    assert batch_data["completed_files"] == 2
    assert batch_data["failed_files"] == 0

    # 5. Descargar resultado validado
    first_job_id = batch_data["results"][0]["job_id"]
    dl_res = client.get(f"/api/results/{first_job_id}/download")
    assert dl_res.status_code == 200
    assert len(dl_res.content) > 0

    # 6. Dashboard con métricas reales acumuladas
    dash_res = client.get("/api/dashboard")
    assert dash_res.status_code == 200
    dash = dash_res.json()
    assert dash["total_documents_registered"] == 2
    assert dash["successful_operations"] == 2
    assert dash["saved_bytes"] > 0
    assert dash["average_reduction_pct"] > 0
    assert "cpu_percent" in dash["telemetry"]
    assert "ram_percent" in dash["telemetry"]

    # 7. Auditoría filtrada y exportación CSV / JSON
    audit_res = client.get("/api/audit?actor=ana_finanzas&detected_format=pdf")
    assert audit_res.status_code == 200
    audit_rows = audit_res.json()
    assert len(audit_rows) >= 3  # analyze + estimate + publish

    csv_res = client.get("/api/audit/export?format=csv&actor=ana_finanzas")
    assert csv_res.status_code == 200
    assert "operation_id,timestamp_utc,actor" in csv_res.text

    json_res = client.get("/api/audit/export?format=json&actor=ana_finanzas")
    assert json_res.status_code == 200
    assert "ana_finanzas" in json_res.text
