"""Gestión de conexión SQLAlchemy 2.0 para SQLite (WAL) y PostgreSQL."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.storage.orm import Base


def _configure_sqlite_connection(dbapi_connection: Any, _connection_record: Any) -> None:
    """Activa modo WAL, claves foráneas y timeout de concurrencia en SQLite."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
    finally:
        cursor.close()


class DatabaseManager:
    """Encapsula el ciclo de vida del motor de base de datos y sus sesiones."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._url = settings.resolved_database_url
        if self._url.startswith("sqlite:///"):
            settings.resolved_db_dir.mkdir(parents=True, exist_ok=True)

        connect_args: dict[str, Any] = {}
        if self._url.startswith("sqlite"):
            connect_args["check_same_thread"] = False

        self.engine: Engine = create_engine(
            self._url,
            echo=settings.db_echo,
            future=True,
            pool_pre_ping=True,
            connect_args=connect_args,
        )

        if self._url.startswith("sqlite"):
            event.listen(self.engine, "connect", _configure_sqlite_connection)

        self._session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )

    @property
    def url(self) -> str:
        return self._url

    def create_all(self) -> None:
        """Crea todas las tablas registradas en Base.metadata."""
        Base.metadata.create_all(bind=self.engine)

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Context manager transaccional con commit/rollback garantizado."""
        session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def dispose(self) -> None:
        """Cierra ordenadamente el pool de conexiones."""
        self.engine.dispose()
