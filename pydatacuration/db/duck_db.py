"""The module provides a DuckDB backend for the database interface."""

import functools
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from loguru import logger
from sqlalchemy import Engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session
from sqlmodel import create_engine

from pydatacuration.db.base import DatabaseBackend


@functools.cache
def _get_engine(db_file: str) -> Engine:
    """Return the process's one engine for this file: get_database() builds a backend on every call.

    NullPool closes each connection after use, so between operations other processes (the migration script, the
    DuckDB CLI) can still open the file. A pooled engine would keep it locked for as long as the app runs.
    """
    return create_engine(f'duckdb:///{db_file}', echo=False, poolclass=NullPool)


class DuckDBBackend(DatabaseBackend):
    """DuckDB backend implementation.

    Uses a single DuckDB file with shared tables, scoped by ``project_number``.
    All operations go through SQLAlchemy/SQLModel via the ``duckdb-engine`` driver.
    """

    def __init__(self, db_file: Path, project_number: str | None = None) -> None:
        """Initialize the DuckDB backend.

        Args:
            db_file (Path): The path to the DuckDB database file.
            project_number (str | None): The project to scope queries to.
        """
        super().__init__(project_number)
        self.db_file = db_file
        self._engine = _get_engine(str(db_file.resolve()))

    # ------------------------------------------------------------------
    # Connection context managers (SQLAlchemy only — no raw duckdb.connect)
    # ------------------------------------------------------------------

    @contextmanager
    def get_connection(self) -> Generator[tuple[Session, Engine], Any, None]:
        """Get a read-write SQLAlchemy Session + Engine.

        Yields:
            tuple[Session, Engine]: A session and engine for read-write operations.
        """
        session = Session(self._engine)
        try:
            yield session, self._engine
        finally:
            session.close()

    # Reads use a read-write connection too: DuckDB refuses to open a file with a different configuration than this
    # process already has it open with, so a read-only reader would block writes (and the cleanup after a failed run).
    get_readonly_connection = get_connection

    # ------------------------------------------------------------------
    # Backend-specific operations
    # ------------------------------------------------------------------

    def get_schema_version(self) -> int | None:
        """Return the database's schema version, or None if the file does not exist yet (see the base class)."""
        if not self.db_file.exists():
            return None
        return super().get_schema_version()

    def create_database(self) -> None:
        """Create the DuckDB database file (opening an engine connection creates it)."""
        try:
            with self.get_connection():
                pass
            logger.info(f'Created database at {self.db_file}')
        except Exception as e:
            logger.error(f'Error creating database at {self.db_file}: {e}')
