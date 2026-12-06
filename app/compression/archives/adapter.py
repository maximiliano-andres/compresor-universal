"""Adaptador de compresión Lossless para archivos comprimidos (ZIP, GZ, BZ2, XZ, ZST, TAR)."""

from __future__ import annotations

import bz2
import gzip
import lzma
import shutil
import tarfile
import time
import zipfile
from pathlib import Path

import zstandard as zstd

from app.compression.base import BaseCompressorAdapter
from app.core.config import Settings
from app.core.enums import CompressionMode
from app.core.exceptions import PathTraversalError, ZipBombError
from app.core.models import CompressionRequest, CompressionResult
from app.security.guard import SecurityGuard


class ArchiveCompressorAdapter(BaseCompressorAdapter):
    """Recompresión lossless segura de contenedores y flujos comprimidos."""

    def __init__(self, settings: Settings, guard: SecurityGuard | None = None) -> None:
        self._settings = settings
        self._guard = guard or SecurityGuard(settings)
        self._chunk_bytes = settings.streaming_chunk_bytes

    @property
    def name(self) -> str:
        return "archive_lossless_adapter"

    @property
    def supported_formats(self) -> frozenset[str]:
        return frozenset({"zip", "gz", "bz2", "xz", "zst", "tar"})

    def compress(self, request: CompressionRequest) -> CompressionResult:
        fmt = request.analysis.detected_file.detected_format
        original_size = request.analysis.detected_file.file_size
        start = time.perf_counter()

        try:
            if fmt == "zip":
                algo = "zip_deflate_level9"
                self._recompress_zip(request.input_path, request.output_path)
            elif fmt == "gz":
                algo = "gzip_level9_stream"
                self._recompress_gzip(request.input_path, request.output_path)
            elif fmt == "bz2":
                algo = "bzip2_level9_stream"
                self._recompress_bz2(request.input_path, request.output_path)
            elif fmt == "xz":
                algo = "xz_preset6_stream"
                self._recompress_xz(request.input_path, request.output_path)
            elif fmt == "zst":
                algo = "zstd_level9_stream"
                self._recompress_zst(request.input_path, request.output_path)
            elif fmt == "tar":
                algo = "tar_safe_copy"
                self._repack_tar(request.input_path, request.output_path)
            else:
                return CompressionResult(
                    success=False,
                    output_path=None,
                    algorithm="none",
                    compression_mode=CompressionMode.PASSTHROUGH,
                    original_size=original_size,
                    final_size=original_size,
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                    error=f"Formato de archivo no manejado: {fmt}",
                )

            final_size = request.output_path.stat().st_size
            return CompressionResult(
                success=True,
                output_path=request.output_path,
                algorithm=algo,
                compression_mode=CompressionMode.LOSSLESS,
                original_size=original_size,
                final_size=final_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
            )
        except (ZipBombError, PathTraversalError) as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Bloqueo de seguridad en contenedor: {exc}",
            )
        except Exception as exc:
            request.output_path.unlink(missing_ok=True)
            return CompressionResult(
                success=False,
                output_path=None,
                algorithm=f"{fmt}_lossless",
                compression_mode=CompressionMode.PASSTHROUGH,
                original_size=original_size,
                final_size=original_size,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error=f"Error recomprimiendo {fmt}: {exc}",
            )

    def _recompress_zip(self, src: Path, dst: Path) -> None:
        with zipfile.ZipFile(src, "r") as zin:
            infos = zin.infolist()
            self._guard.check_archive_limits(
                entries_count=len(infos),
                compressed_bytes=sum(i.compress_size for i in infos),
                uncompressed_bytes=sum(i.file_size for i in infos),
            )
            for info in infos:
                self._guard.validate_archive_member_path(info.filename, Path("/__virtual_root__"))

            with zipfile.ZipFile(
                dst, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
            ) as zout:
                for info in infos:
                    if info.is_dir():
                        zout.writestr(info, b"")
                        continue
                    with zin.open(info, "r") as member_in, zout.open(info.filename, "w") as m_out:
                        shutil.copyfileobj(member_in, m_out, length=self._chunk_bytes)

    def _recompress_gzip(self, src: Path, dst: Path) -> None:
        with (
            gzip.open(src, "rb") as gin,
            gzip.open(dst, "wb", compresslevel=9) as gout,
        ):
            shutil.copyfileobj(gin, gout, length=self._chunk_bytes)

    def _recompress_bz2(self, src: Path, dst: Path) -> None:
        with (
            bz2.open(src, "rb") as bin_f,
            bz2.open(dst, "wb", compresslevel=9) as bout_f,
        ):
            shutil.copyfileobj(bin_f, bout_f, length=self._chunk_bytes)

    def _recompress_xz(self, src: Path, dst: Path) -> None:
        # Preset 6 mantiene uso de RAM acotado (~94 MB) compatible con límites empresariales
        with (
            lzma.open(src, "rb") as xin,
            lzma.open(dst, "wb", preset=6) as xout,
        ):
            shutil.copyfileobj(xin, xout, length=self._chunk_bytes)

    def _recompress_zst(self, src: Path, dst: Path) -> None:
        decompressor = zstd.ZstdDecompressor()
        compressor = zstd.ZstdCompressor(level=9)
        with (
            src.open("rb") as raw_in,
            dst.open("wb") as raw_out,
            decompressor.stream_reader(raw_in) as reader,
            compressor.stream_writer(raw_out) as writer,
        ):
            while chunk := reader.read(self._chunk_bytes):
                writer.write(chunk)

    def _repack_tar(self, src: Path, dst: Path) -> None:
        with tarfile.open(src, "r:*") as tin:
            members = tin.getmembers()
            self._guard.check_archive_limits(
                entries_count=len(members),
                compressed_bytes=max(1, src.stat().st_size),
                uncompressed_bytes=sum(m.size for m in members),
            )
            for member in members:
                self._guard.validate_archive_member_path(member.name, Path("/__virtual_root__"))
        shutil.copy2(src, dst)
