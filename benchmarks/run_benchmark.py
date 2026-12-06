"""Benchmark reproducible de rendimiento, memoria RAM y ahorro real por formato."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path
from typing import Any

import psutil

from app.core.config import Settings
from app.integrity.pipeline import DocumentPipeline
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


def run_benchmark_suite() -> list[dict[str, Any]]:
    """Ejecuta el pipeline completo sobre documentos sintéticos y mide métricas reales."""
    proc = psutil.Process(os.getpid())
    results: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="compresor_bench_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        settings = Settings(data_dir=tmp_dir)
        pipeline = DocumentPipeline(settings)

        orig = pipeline.storage.originals_dir
        fixtures = [
            ("Finanzas PDF", create_finance_pdf(orig / "finanzas.pdf")),
            ("Finanzas XLSX", create_finance_xlsx(orig / "finanzas.xlsx")),
            ("RRHH DOCX", create_hr_docx(orig / "rrhh.docx", tmp_dir)),
            ("Admin PPTX", create_admin_pptx(orig / "admin.pptx", tmp_dir)),
            ("Arq PNG", create_unoptimized_png(orig / "arq.png", 640, 480)),
            ("Arq TIFF", create_architecture_tiff(orig / "arq.tiff")),
            ("Admin ZIP", create_admin_zip_stored(orig / "admin.zip")),
            ("Admin JSON", create_admin_json(orig / "admin.json")),
        ]

        for label, file_path in fixtures:
            orig_size = file_path.stat().st_size
            t0 = time.perf_counter()
            outcome = pipeline.process_file(file_path)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rss_mb = proc.memory_info().rss / (1024 * 1024)

            final_size = (
                outcome.published_path.stat().st_size
                if outcome.published_path is not None
                else orig_size
            )
            saved = max(0, orig_size - final_size)
            pct = (saved / orig_size * 100.0) if orig_size > 0 else 0.0
            throughput = (orig_size / (1024 * 1024)) / max(elapsed_ms / 1000.0, 1e-6)

            results.append(
                {
                    "label": label,
                    "format": outcome.detected.detected_format,
                    "status": outcome.status,
                    "original_bytes": orig_size,
                    "final_bytes": final_size,
                    "saved_bytes": saved,
                    "reduction_pct": round(pct, 2),
                    "elapsed_ms": round(elapsed_ms, 2),
                    "throughput_mb_s": round(throughput, 2),
                    "rss_mb": round(rss_mb, 2),
                }
            )

    return results


def main() -> None:
    rows = run_benchmark_suite()
    print(
        f"{'Documento':<15} {'Fmt':<6} {'Original':>10} {'Final':>10} "
        f"{'Ahorro %':>9} {'Tiempo ms':>10} {'RAM MB':>8} {'Estado'}"
    )
    print("-" * 88)
    for r in rows:
        print(
            f"{r['label']:<15} {r['format']:<6} {r['original_bytes']:>10} "
            f"{r['final_bytes']:>10} {r['reduction_pct']:>8.2f}% "
            f"{r['elapsed_ms']:>10.2f} {r['rss_mb']:>8.2f} {r['status']}"
        )


if __name__ == "__main__":
    main()
