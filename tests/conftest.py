"""Fixtures globales para aislar la suite de tests del archivo .env local."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_tests_from_local_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Desactiva el login global por defecto en tests que no prueban explícitamente auth."""
    monkeypatch.setenv("COMPRESOR_AUTH_ENABLED", "false")
