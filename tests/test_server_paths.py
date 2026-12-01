"""Test that the app listens on localhost by default and that API clients can't choose server directories."""

from http import HTTPStatus
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pydatacuration.backend import api
from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.backend.models.setup_form import SetupForm


@pytest.fixture
def server_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the API's settings at a server directory, used as both MAIN_DIR and RES_DIR.

    Returns:
        Path: The server directory.
    """
    path = tmp_path / 'server'
    path.mkdir()
    monkeypatch.setattr(api, 'app_settings', AppSettings(main_dir=path, res_dir=path))
    return path


@pytest.fixture
def client_dir(tmp_path: Path) -> Path:
    """Return a directory a client might name, holding an existing project CUR-1.

    Returns:
        Path: The client-chosen directory.
    """
    path = tmp_path / 'client'
    (path / 'projects' / 'CUR-1').mkdir(parents=True)
    return path


@pytest.fixture
def api_client() -> TestClient:
    """Return a client for the API router, mounted under /api as in app.py.

    Returns:
        TestClient: The client.
    """
    app = FastAPI()
    app.include_router(api.router, prefix='/api')
    return TestClient(app, raise_server_exceptions=False)


def test_app_settings_should_listen_on_localhost_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the app isn't reachable from other machines unless APP_HOST is set."""
    monkeypatch.delenv('APP_HOST', raising=False)

    settings = AppSettings(_env_file=None, main_dir=tmp_path, res_dir=tmp_path)

    assert settings.app_host == '127.0.0.1'


@pytest.mark.parametrize('field', ['main_dir', 'res_dir'])
def test_setup_form_should_not_have_directory_field(field: str) -> None:
    """Test that the submitted form can't carry server directories."""
    assert field not in SetupForm.model_fields


def test_run_curation_endpoint_should_use_server_directories(
    api_client: TestClient, server_dir: Path, client_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that main_dir and res_dir in the request body are ignored in favour of the server settings."""
    calls: list[tuple[Path, Path]] = []

    async def fake_run_curation(_body: SetupForm, main_dir: Path, res_dir: Path) -> None:  # noqa: RUF029
        calls.append((main_dir, res_dir))

    monkeypatch.setattr(api, 'run_curation', fake_run_curation)

    api_client.post(
        '/api/run-curation',
        json={
            'pid': 'doi:10.5072/FK2/ABC',
            'project_number': 'CUR-1',
            'force_delete': True,
            'main_dir': str(client_dir),
            'res_dir': str(client_dir),
        },
    )

    assert calls == [(server_dir, server_dir)]


def test_export_word_endpoint_should_ignore_client_main_dir(
    api_client: TestClient, server_dir: Path, client_dir: Path
) -> None:
    """Test that a project outside the server's MAIN_DIR can't be exported by naming its directory."""
    response = api_client.post('/api/export-word', params={'project_number': 'CUR-1', 'main_dir': str(client_dir)})

    assert response.status_code == HTTPStatus.NOT_FOUND
