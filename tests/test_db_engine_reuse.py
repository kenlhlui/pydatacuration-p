"""get_database() builds a backend on every call; the backends reuse one engine per database (#533)."""

import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from pydatacuration.db import base
from pydatacuration.db import get_database


# Never connected to: create_engine() does not connect, and these tests skip the schema check, which would.
POSTGRES_URL = 'postgresql+psycopg://user@127.0.0.1:1/db'
THREADS = 8


def _engine_of(db):
    with db.get_connection() as (_session, engine):
        return engine


def test_should_share_one_engine_when_get_database_is_called_twice_for_the_same_postgres_url(monkeypatch):
    # Arrange
    monkeypatch.setenv('DB_TYPE', 'postgresql')
    monkeypatch.setenv('DATABASE_URL', POSTGRES_URL)

    # Act
    first = _engine_of(get_database(check_schema_version=False))
    second = _engine_of(get_database(check_schema_version=False))

    # Assert
    assert first is second


def test_should_share_one_engine_when_get_database_is_called_twice_for_the_same_duckdb_file(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    db_file = tmp_path / 'db.duckdb'

    # Act
    first = _engine_of(get_database(db_file=db_file, project_number='P-1'))
    second = _engine_of(get_database(db_file=db_file, project_number='P-2'))

    # Assert
    assert first is second


@pytest.mark.parametrize('db_type', ['postgresql', 'duckdb'])
def test_should_share_one_engine_when_many_threads_call_get_database_at_once(db_type, tmp_path, monkeypatch):
    # Arrange: a database no other test has used, and a slow create_engine, so every thread asks for it at once.
    # Curation steps call get_database() from worker threads (asyncio.to_thread).
    monkeypatch.setenv('DB_TYPE', db_type)
    monkeypatch.setenv('DATABASE_URL', f'postgresql+psycopg://user@127.0.0.1:1/{tmp_path.name}')
    real_create_engine = base.create_engine

    def slow_create_engine(*args, **kwargs):
        time.sleep(0.05)  # Releases the GIL, so the other threads reach the cache before this engine is stored.
        return real_create_engine(*args, **kwargs)

    monkeypatch.setattr(base, 'create_engine', slow_create_engine)
    start = threading.Barrier(THREADS)

    def first_call(_):
        start.wait()
        return _engine_of(get_database(db_file=tmp_path / 'db.duckdb', check_schema_version=False))

    # Act
    with ThreadPoolExecutor(THREADS) as pool:
        engines = list(pool.map(first_call, range(THREADS)))

    # Assert
    assert len({id(engine) for engine in engines}) == 1


def test_should_use_separate_engines_for_different_duckdb_files(tmp_path, monkeypatch):
    # Arrange
    monkeypatch.setenv('DB_TYPE', 'duckdb')

    # Act
    first = _engine_of(get_database(db_file=tmp_path / 'a.duckdb'))
    second = _engine_of(get_database(db_file=tmp_path / 'b.duckdb'))

    # Assert
    assert first is not second


def test_should_leave_the_duckdb_file_free_for_other_processes_between_operations(tmp_path, monkeypatch):
    # Arrange: the migration script and the DuckDB CLI open the file from another process while the app runs.
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    db_file = tmp_path / 'db.duckdb'
    get_database(db_file=db_file).create_tables()

    # Act
    other_process = subprocess.run(
        [sys.executable, '-c', 'import sys, duckdb; duckdb.connect(sys.argv[1]).close()', str(db_file)],
        check=False,
        capture_output=True,
        text=True,
    )

    # Assert
    assert other_process.returncode == 0, other_process.stderr
