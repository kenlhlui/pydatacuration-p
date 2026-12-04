"""Which database the e2e tests write to: from E2E_DB_TYPE and E2E_DATABASE_URL, never from .env."""

import os


def e2e_db_env() -> dict[str, str]:
    """Return the environment variables that point the app at the e2e database.

    Real environment variables win over .env, and DATABASE_URL wins over any POSTGRES_* there, so setting these
    keeps a local run away from the database .env configures.

    Raises:
        ValueError: If E2E_DB_TYPE is postgresql and E2E_DATABASE_URL is unset or empty. An empty DATABASE_URL
            would make the app fall back to the POSTGRES_* settings in .env.
    """
    db_type = os.environ.get('E2E_DB_TYPE', 'duckdb')
    if db_type != 'postgresql':
        return {'DB_TYPE': db_type}
    database_url = os.environ.get('E2E_DATABASE_URL')
    if not database_url:
        msg = 'E2E_DB_TYPE=postgresql needs E2E_DATABASE_URL; without it the app would use the database in .env.'
        raise ValueError(msg)
    return {'DB_TYPE': 'postgresql', 'DATABASE_URL': database_url}
