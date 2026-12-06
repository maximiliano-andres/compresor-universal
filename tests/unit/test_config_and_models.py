"""Pruebas unitarias de configuración, logging y contratos de dominio."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.enums import (
    CompressionMode,
    ConfidenceLevel,
    EstimationMode,
    RiskLevel,
)
from app.core.logging import configure_logging, get_logger
from app.core.models import CompressionEstimate, CompressionResult, ValidationResult


@pytest.mark.unit
def test_settings_forbids_auto_deleting_originals() -> None:
    with pytest.raises(ValidationError, match="delete_originals_automatically"):
        Settings(delete_originals_automatically=True)


@pytest.mark.unit
def test_settings_defaults_and_resolved_paths(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path)
    assert settings.allow_lossy_by_default is False
    assert settings.delete_originals_automatically is False
    assert settings.resolved_originals_dir == (tmp_path / "originals").resolve()
    assert settings.resolved_staging_dir == (tmp_path / "staging_temp").resolve()
    assert settings.resolved_processed_dir == (tmp_path / "processed").resolve()
    assert settings.resolved_database_url.startswith("sqlite:///")


@pytest.mark.unit
def test_compression_estimate_rejects_invented_size_when_unknown() -> None:
    with pytest.raises(ValidationError, match="UNKNOWN"):
        CompressionEstimate(
            mode=EstimationMode.FAST,
            original_size=1000,
            estimated_size=500,
            recommended_technique="none",
            risk_level=RiskLevel.LOW,
            confidence=ConfidenceLevel.UNKNOWN,
        )


@pytest.mark.unit
def test_compression_result_reports_zero_savings_when_not_smaller() -> None:
    result = CompressionResult(
        success=True,
        output_path=Path("out.bin"),
        algorithm="deflate",
        compression_mode=CompressionMode.LOSSLESS,
        original_size=1000,
        final_size=1200,
        duration_ms=12.5,
    )
    assert result.saved_bytes == 0
    assert result.reduction_pct == 0.0


@pytest.mark.unit
def test_validation_result_enforces_original_intact_invariant() -> None:
    h1 = "a" * 64
    h2 = "b" * 64
    with pytest.raises(ValidationError, match="original no está intacto"):
        ValidationResult(
            passed=True,
            original_intact=False,
            sha256_original_before=h1,
            sha256_original_after=h2,
        )

    with pytest.raises(ValidationError, match="inconsistente"):
        ValidationResult(
            passed=False,
            original_intact=True,
            sha256_original_before=h1,
            sha256_original_after=h2,
        )


@pytest.mark.unit
def test_configure_logging_smoke() -> None:
    configure_logging(log_level="DEBUG", json_logs=True)
    logger = get_logger("test.phase1")
    logger.info("phase1_smoke_event", status="ok")
