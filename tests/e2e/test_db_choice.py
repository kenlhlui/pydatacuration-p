"""The e2e tests' database comes from E2E_DB_TYPE and E2E_DATABASE_URL, never from .env (see db_choice.py).

These need no Dataverse, so they run whenever tests/e2e is collected.
"""

import pytest
from db_choice import e2e_db_env

from pydatacuration.db.settings import DBSettings


E2E_URL = 'postgresql+psycopg://postgres@127.0.0.1:5433/postgres'


@pytest.fixture(autouse=True)
def env_file_with_real_database(tmp_path, monkeypatch):
    """Put a .env that points at a 'real' database in the working directory, where DBSettings reads it."""
    (tmp_path / '.env').write_text(
        'DB_TYPE=postgresql\n'
        'DATABASE_URL=postgresql+psycopg://real@real-host:5432/real\n'
        'POSTGRES_USER=real\n'
        'POSTGRES_PASSWORD=dummy\n'
        'POSTGRES_HOST=real-host\n'
        'POSTGRES_DB=real\n',
        encoding='utf-8',
    )
    monkeypatch.chdir(tmp_path)
    for var in ('DB_TYPE', 'DATABASE_URL', 'E2E_DB_TYPE', 'E2E_DATABASE_URL'):  # The CI e2e job sets some of these.
        monkeypatch.delenv(var, raising=False)


def _apply(monkeypatch, env: dict[str, str]) -> None:
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def test_should_refuse_postgresql_when_e2e_database_url_is_empty(monkeypatch):
    # Arrange
    monkeypatch.setenv('E2E_DB_TYPE', 'postgresql')
    monkeypatch.setenv('E2E_DATABASE_URL', '')

    # Act / Assert: an empty DATABASE_URL would make the app fall back to the POSTGRES_* settings in .env.
    with pytest.raises(ValueError, match='E2E_DATABASE_URL'):
        e2e_db_env()


def test_should_refuse_postgresql_when_e2e_database_url_is_unset(monkeypatch):
    # Arrange
    monkeypatch.setenv('E2E_DB_TYPE', 'postgresql')

    # Act / Assert
    with pytest.raises(ValueError, match='E2E_DATABASE_URL'):
        e2e_db_env()


def test_should_use_e2e_database_url_over_env_file(monkeypatch):
    # Arrange
    monkeypatch.setenv('E2E_DB_TYPE', 'postgresql')
    monkeypatch.setenv('E2E_DATABASE_URL', E2E_URL)

    # Act
    _apply(monkeypatch, e2e_db_env())

    # Assert
    assert DBSettings().build_postgres_url() == E2E_URL


def test_should_use_duckdb_over_env_file_by_default(monkeypatch):
    # Act
    _apply(monkeypatch, e2e_db_env())

    # Assert
    assert DBSettings().db_type == 'duckdb'
