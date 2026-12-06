"""Pruebas de seguridad avanzadas: XML XXE, Billion Laughs, permisos y errores de escritura."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import PermissionDeniedError
from app.integrity.pipeline import DocumentPipeline
from app.security.guard import SecurityGuard


@pytest.mark.security
def test_blocks_xml_xxe_attack_safely(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    xxe_xml = pipeline.storage.originals_dir / "xxe_attack.xml"
    xxe_xml.write_text(
        '<?xml version="1.0"?>\n'
        '<!DOCTYPE foo [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>\n'
        "<root>&xxe;</root>\n",
        encoding="utf-8",
    )
    original_hash = pipeline.storage.compute_sha256(xxe_xml)

    outcome = pipeline.process_file(xxe_xml)
    # defusedxml debe rechazar la DTD/entidad externa y nunca publicar salida
    assert outcome.status in {"failed", "blocked", "rejected_validation"}
    assert outcome.published_path is None
    assert list(pipeline.storage.processed_dir.iterdir()) == []
    assert list(pipeline.storage.staging_dir.iterdir()) == []
    assert pipeline.storage.compute_sha256(xxe_xml) == original_hash


@pytest.mark.security
def test_blocks_xml_billion_laughs_entity_expansion(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    bomb_svg = pipeline.storage.originals_dir / "billion_laughs.svg"
    bomb_svg.write_text(
        '<?xml version="1.0"?>\n'
        "<!DOCTYPE lolz [\n"
        ' <!ENTITY lol "lol">\n'
        ' <!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">\n'
        ' <!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">\n'
        "]>\n"
        '<svg xmlns="http://www.w3.org/2000/svg"><text>&lol3;</text></svg>\n',
        encoding="utf-8",
    )

    outcome = pipeline.process_file(bomb_svg)
    assert outcome.status in {"failed", "blocked", "rejected_validation"}
    assert outcome.published_path is None
    assert list(pipeline.storage.staging_dir.iterdir()) == []


@pytest.mark.security
def test_rejects_unreadable_file_permissions(tmp_path: Path) -> None:
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("Prueba de permisos POSIX no aplicable en Windows o como root.")

    guard = SecurityGuard(Settings(data_dir=tmp_path))
    locked = tmp_path / "sin_permisos.txt"
    locked.write_text("restringido", encoding="utf-8")
    locked.chmod(0o000)
    try:
        with pytest.raises(PermissionDeniedError):
            guard.validate_input_file(locked)
    finally:
        locked.chmod(0o600)


@pytest.mark.security
def test_pipeline_cleans_staging_on_write_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path)
    pipeline = DocumentPipeline(settings)

    sample = pipeline.storage.originals_dir / "datos.json"
    sample.write_text('{\n  "k": "v",\n  "n": 123\n}\n', encoding="utf-8")
    original_hash = pipeline.storage.compute_sha256(sample)

    def _boom(*_args: object, **_kwargs: object) -> Path:
        raise OSError("Simulated disk full error")

    monkeypatch.setattr(pipeline.storage, "publish_processed", _boom)

    with pytest.raises(OSError, match="Simulated disk full"):
        pipeline.process_file(sample)

    # Staging limpiado y original 100% intacto tras error de escritura
    assert list(pipeline.storage.staging_dir.iterdir()) == []
    assert pipeline.storage.compute_sha256(sample) == original_hash
