"""CLI empresarial del Compresor Documental (modos ``run`` y ``watch``)."""

from __future__ import annotations

import argparse
import shutil
import time
from pathlib import Path

from app.core.config import Settings
from app.core.logging import configure_logging, get_logger
from app.integrity.pipeline import DocumentPipeline, PipelineOutcome

logger = get_logger(__name__)


def _iter_target_files(target: Path) -> list[Path]:
    if target.is_file():
        return [target]
    if target.is_dir():
        return sorted(p for p in target.rglob("*") if p.is_file() and not p.name.startswith("."))
    return []


def run_batch_cli(
    target: Path,
    *,
    settings: Settings | None = None,
    output_dir: Path | None = None,
    allow_lossy: bool = False,
    preserve_metadata: bool = True,
) -> list[PipelineOutcome]:
    """Procesa un archivo o carpeta completa mediante ``DocumentPipeline``."""
    cfg = settings or Settings()
    configure_logging(
        log_level=cfg.log_level,
        json_logs=cfg.log_json,
        log_dir=cfg.resolved_logs_dir,
    )
    pipeline = DocumentPipeline(cfg)
    files = _iter_target_files(target)
    outcomes: list[PipelineOutcome] = []

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

    for file_path in files:
        outcome = pipeline.process_file(
            file_path,
            allow_lossy=allow_lossy,
            preserve_metadata=preserve_metadata,
        )
        outcomes.append(outcome)
        if (
            output_dir is not None
            and outcome.status == "published"
            and outcome.published_path is not None
            and outcome.published_path.is_file()
        ):
            dest = (output_dir / file_path.name).resolve()
            if dest.is_relative_to(output_dir.resolve()):
                shutil.copy2(outcome.published_path, dest)

    return outcomes


def watch_directory_once(
    watch_dir: Path,
    *,
    seen_signatures: dict[Path, tuple[int, int]],
    pipeline: DocumentPipeline,
    output_dir: Path | None = None,
    allow_lossy: bool = False,
    preserve_metadata: bool = True,
) -> list[PipelineOutcome]:
    """Ejecuta una pasada de vigilancia sobre ``watch_dir`` procesando archivos nuevos."""
    outcomes: list[PipelineOutcome] = []
    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

    for file_path in _iter_target_files(watch_dir):
        try:
            st = file_path.stat()
        except OSError:
            continue
        sig = (st.st_mtime_ns, st.st_size)
        if seen_signatures.get(file_path) == sig:
            continue

        seen_signatures[file_path] = sig
        outcome = pipeline.process_file(
            file_path,
            allow_lossy=allow_lossy,
            preserve_metadata=preserve_metadata,
        )
        outcomes.append(outcome)
        if (
            output_dir is not None
            and outcome.status == "published"
            and outcome.published_path is not None
            and outcome.published_path.is_file()
        ):
            dest = (output_dir / file_path.name).resolve()
            if dest.is_relative_to(output_dir.resolve()):
                shutil.copy2(outcome.published_path, dest)

    return outcomes


def _print_outcomes(outcomes: list[PipelineOutcome]) -> None:
    if not outcomes:
        print("No se encontraron archivos nuevos para procesar.")
        return
    print(f"{'Archivo':<32} {'Fmt':<6} {'Original':>10} {'Final':>10} {'Estado'}")
    print("-" * 76)
    for out in outcomes:
        orig = out.detected.file_size
        final = out.published_path.stat().st_size if out.published_path else orig
        print(
            f"{out.detected.path.name[:31]:<32} {out.detected.detected_format:<6} "
            f"{orig:>10} {final:>10} {out.status}"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compresor",
        description="Compresor Documental Universal Pro — CLI y Carpeta Vigilada.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Comprime y valida un archivo o carpeta.")
    run_p.add_argument("target", type=Path, help="Ruta de archivo o carpeta de entrada.")
    run_p.add_argument("--output", type=Path, default=None, help="Carpeta opcional de salida.")
    run_p.add_argument("--lossy", action="store_true", help="Autorizar modo Máximo ahorro.")
    run_p.add_argument(
        "--strip-metadata",
        action="store_true",
        help="Permitir eliminar metadatos no esenciales.",
    )

    watch_p = sub.add_parser("watch", help="Vigila una carpeta y comprime archivos nuevos.")
    watch_p.add_argument("watch_dir", type=Path, help="Carpeta local a vigilar.")
    watch_p.add_argument("--output", type=Path, default=None, help="Carpeta opcional de salida.")
    watch_p.add_argument("--interval", type=float, default=2.0, help="Intervalo en segundos.")
    watch_p.add_argument("--lossy", action="store_true", help="Autorizar modo Máximo ahorro.")
    watch_p.add_argument(
        "--strip-metadata",
        action="store_true",
        help="Permitir eliminar metadatos no esenciales.",
    )
    watch_p.add_argument(
        "--once",
        action="store_true",
        help="Ejecutar una sola pasada de escaneo y salir.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()

    if args.command == "run":
        outcomes = run_batch_cli(
            args.target,
            settings=settings,
            output_dir=args.output,
            allow_lossy=args.lossy,
            preserve_metadata=not args.strip_metadata,
        )
        _print_outcomes(outcomes)
        return 0

    if args.command == "watch":
        configure_logging(
            log_level=settings.log_level,
            json_logs=settings.log_json,
            log_dir=settings.resolved_logs_dir,
        )
        pipeline = DocumentPipeline(settings)
        seen: dict[Path, tuple[int, int]] = {}
        print(f"Vigilando carpeta: {args.watch_dir.resolve()} (Ctrl+C para detener)")
        try:
            while True:
                outcomes = watch_directory_once(
                    args.watch_dir,
                    seen_signatures=seen,
                    pipeline=pipeline,
                    output_dir=args.output,
                    allow_lossy=args.lossy,
                    preserve_metadata=not args.strip_metadata,
                )
                if outcomes:
                    _print_outcomes(outcomes)
                if args.once:
                    break
                time.sleep(max(0.5, args.interval))
        except KeyboardInterrupt:
            print("\nVigilancia detenida ordenadamente.")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
