"""Pruebas del sistema de logging estructurado en disco y endpoint /api/logs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.main import create_app
from app.core.config import Settings
from app.core.logging import configure_logging
from app.integrity.pipeline import DocumentPipeline


@pytest.mark.unit
def test_logging_writes_rotating_files_with_module_folder_and_callsite(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    configure_logging(log_level="INFO", log_dir=settings.resolved_logs_dir)
    pipeline = DocumentPipeline(settings)

    # WebP lossy en modo lossless genera warning explícito en errors.log y compressor.log
    webp_path = pipeline.storage.originals_dir / "foto_prueba.webp"
    Image.new("RGB", (64, 64), color=(100, 120, 140)).save(
        webp_path, format="WEBP", lossless=False, quality=90
    )

    outcome = pipeline.process_file(webp_path)
    assert outcome.status == "skipped_already_optimal"

    all_log = settings.resolved_logs_dir / "compressor.log"
    err_log = settings.resolved_logs_dir / "errors.log"
    assert all_log.is_file()
    assert err_log.is_file()

    err_entries = [
        json.loads(line)
        for line in err_log.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(
        e.get("event") == "compression_passthrough"
        and e.get("resultado") == "OMITIDO"
        and "foto_prueba.webp" in str(e.get("resumen"))
        and "app/compression" in str(e.get("ubicacion"))
        and e.get("module_folder") == "app/compression"
        and e.get("detected_format") == "webp"
        and "pathname" in e
        and "lineno" in e
        and "parent_dir" in e
        for e in err_entries
    )


@pytest.mark.unit
def test_api_logs_endpoint_returns_structured_entries_and_file_path(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        # Subir un archivo propietario DWG para provocar warning analysis_blocked
        res = client.post(
            "/api/files/upload",
            files=[("files", ("plano.dwg", b"AC1032" + b"\x00" * 32, "application/octet-stream"))],
        )
        assert res.status_code == 200

        logs_res = client.get("/api/logs?source=errors&limit=50")
        assert logs_res.status_code == 200
        payload = logs_res.json()
        assert payload["source"] == "errors"
        assert payload["log_file"].endswith("errors.log")
        assert payload["count"] >= 1
        assert any(
            e.get("event") == "analysis_blocked"
            and e.get("resultado") == "BLOQUEADO"
            and "Formato propietario" in str(e.get("resumen"))
            and "app/analysis/engine.py:" in str(e.get("ubicacion"))
            and e.get("module_folder") == "app/analysis"
            for e in payload["entries"]
        )
