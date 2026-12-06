"""Pruebas de seguridad para SecurityGuard (Path Traversal, ZIP Bombs, límites)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.exceptions import (
    FileSizeLimitError,
    PathTraversalError,
    ResourceLimitError,
    ZipBombError,
)
from app.security.guard import SecurityGuard


@pytest.mark.security
def test_validate_input_file_rejects_oversized_file(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path, max_file_size_mb=1)
    guard = SecurityGuard(settings)

    big_file = tmp_path / "oversized.bin"
    big_file.write_bytes(b"\x00" * (1024 * 1024 + 10))

    with pytest.raises(FileSizeLimitError):
        guard.validate_input_file(big_file)


@pytest.mark.security
def test_validate_input_file_blocks_symlink_escape(tmp_path: Path) -> None:
    allowed = tmp_path / "allowed"
    outside = tmp_path / "outside"
    allowed.mkdir()
    outside.mkdir()

    secret = outside / "secret.txt"
    secret.write_text("confidencial", encoding="utf-8")

    link = allowed / "escape.txt"
    link.symlink_to(secret)

    guard = SecurityGuard(Settings(data_dir=tmp_path))
    with pytest.raises(PathTraversalError):
        guard.validate_input_file(link, allowed_root=allowed)


@pytest.mark.security
@pytest.mark.parametrize(
    "malicious_member",
    [
        "../etc/passwd",
        "subdir/../../secret.txt",
        "/etc/passwd",
        "\\Windows\\System32\\cmd.exe",
        "C:\\Windows\\win.ini",
        "..\\..\\evil.dll",
        "valid\x00.txt",
    ],
)
def test_validate_archive_member_blocks_path_traversal(
    tmp_path: Path, malicious_member: str
) -> None:
    guard = SecurityGuard(Settings(data_dir=tmp_path))
    with pytest.raises(PathTraversalError):
        guard.validate_archive_member_path(malicious_member, tmp_path)


@pytest.mark.security
def test_validate_archive_member_accepts_safe_relative_path(tmp_path: Path) -> None:
    guard = SecurityGuard(Settings(data_dir=tmp_path))
    resolved = guard.validate_archive_member_path("word/media/image1.png", tmp_path)
    assert resolved == (tmp_path / "word" / "media" / "image1.png").resolve()


@pytest.mark.security
def test_zip_bomb_checks_enforce_depth_entries_size_and_ratio(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path,
        max_archive_depth=3,
        max_archive_entries=100,
        max_uncompressed_archive_mb=50,
        max_compression_ratio=50.0,
    )
    guard = SecurityGuard(settings)

    with pytest.raises(ZipBombError, match="Profundidad"):
        guard.check_archive_depth(4)

    with pytest.raises(ZipBombError, match="entradas"):
        guard.check_archive_limits(
            entries_count=101, compressed_bytes=1000, uncompressed_bytes=2000
        )

    with pytest.raises(ZipBombError, match="descomprimido"):
        guard.check_archive_limits(
            entries_count=1,
            compressed_bytes=1024 * 1024,
            uncompressed_bytes=60 * 1024 * 1024,
        )

    with pytest.raises(ZipBombError, match="Relación de compresión"):
        guard.check_archive_limits(
            entries_count=1,
            compressed_bytes=100_000,
            uncompressed_bytes=20 * 1024 * 1024,
        )


@pytest.mark.security
def test_isolated_subprocess_enforces_timeout(tmp_path: Path) -> None:
    guard = SecurityGuard(Settings(data_dir=tmp_path))
    with pytest.raises(ResourceLimitError, match="timeout"):
        guard.run_isolated_subprocess(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            timeout_seconds=1,
        )
