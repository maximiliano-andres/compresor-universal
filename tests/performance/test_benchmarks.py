"""Pruebas automatizadas de rendimiento y cumplimiento de límites de RAM."""

from __future__ import annotations

import pytest

from benchmarks.run_benchmark import run_benchmark_suite


@pytest.mark.performance
def test_benchmark_suite_meets_ram_and_integrity_targets() -> None:
    rows = run_benchmark_suite()
    assert len(rows) == 8

    for row in rows:
        assert row["status"] in {"published", "skipped_already_optimal"}
        # El proceso debe mantenerse muy por debajo del límite de 512 MB por worker
        assert row["rss_mb"] < 512.0
        assert row["final_bytes"] <= row["original_bytes"]

    # Al menos PDF, PNG, TIFF, ZIP y JSON deben lograr reducción positiva real
    by_fmt = {r["format"]: r for r in rows}
    for fmt in ("pdf", "png", "tiff", "zip", "json"):
        assert by_fmt[fmt]["reduction_pct"] > 0.0
