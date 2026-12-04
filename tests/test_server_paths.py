"""Test that the app listens on localhost by default and that clients can't make it use paths outside its folders."""

import asyncio
import re
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pydatacuration.backend import api
from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.backend.services import curation
from pydatacuration.exceptions import DatasetNotFoundError
from pydatacuration.frontend import helpers
from pydatacuration.frontend.helpers import NiceGUIHelper
from pydatacuration.utils.directory_manager import DirectoryManager


@pytest.fixture
def server_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Point the API's settings at separate server folders for MAIN_DIR and RES_DIR, so a swap is caught.

    Returns:
        tuple[Path, Path]: The server's MAIN_DIR and RES_DIR.
    """
    main_dir, res_dir = tmp_path / 'server_main', tmp_path / 'server_res'
    main_dir.mkdir()
    res_dir.mkdir()
    monkeypatch.setattr(api, 'app_settings', AppSettings(main_dir=main_dir, res_dir=res_dir))
    return main_dir, res_dir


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


def test_docker_compose_should_publish_app_port_on_loopback_by_default() -> None:
    """Test that docker compose only publishes the app's port on this machine unless APP_PUBLISH_HOST is set."""
    compose = yaml.safe_load(Path('docker-compose.yml').read_text(encoding='utf-8'))
    ports = compose['services']['data-curation-tool']['ports']

    # Expand ${NAME:-default} as compose does when NAME isn't set
    host_addresses = [re.sub(r'\$\{\w+:-([^}]*)\}', r'\1', port).rsplit(':', 2)[0] for port in ports]

    assert host_addresses == ['127.0.0.1']


@pytest.mark.parametrize('field', ['main_dir', 'res_dir'])
def test_setup_form_should_not_have_directory_field(field: str) -> None:
    """Test that the submitted form can't carry server directories."""
    assert field not in SetupForm.model_fields


def test_run_curation_endpoint_should_use_server_directories(
    api_client: TestClient, server_dirs: tuple[Path, Path], client_dir: Path, monkeypatch: pytest.MonkeyPatch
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

    assert calls == [server_dirs]


def test_export_word_endpoint_should_ignore_client_main_dir(
    api_client: TestClient, server_dirs: tuple[Path, Path], client_dir: Path
) -> None:
    """Test that a project outside the server's MAIN_DIR can't be exported by naming its directory."""
    response = api_client.post('/api/export-word', params={'project_number': 'CUR-1', 'main_dir': str(client_dir)})

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize('project_kwargs', [{'project_number': ''}, {}], ids=['blank', 'omitted'])
def test_setup_form_should_require_project_number(project_kwargs: dict) -> None:
    """Test that a submitted form must name a project, so curation never works on MAIN_DIR/projects itself."""
    with pytest.raises(ValidationError, match='project_number'):
        SetupForm(pid='doi:10.5072/FK2/ABC', **project_kwargs)


@pytest.mark.parametrize('project_payload', [{'project_number': ''}, {}], ids=['blank', 'omitted'])
def test_run_curation_endpoint_should_not_start_curation_without_project_number(
    api_client: TestClient, server_dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, project_payload: dict
) -> None:
    """Test that the API rejects a blank or missing project number before force_delete can delete anything."""
    calls: list[SetupForm] = []

    async def fake_run_curation(body: SetupForm, **_dirs: Path) -> None:  # noqa: RUF029
        calls.append(body)

    monkeypatch.setattr(api, 'run_curation', fake_run_curation)

    response = api_client.post(
        '/api/run-curation', json={'pid': 'doi:10.5072/FK2/ABC', 'force_delete': True, **project_payload}
    )

    assert (response.status_code, calls) == (HTTPStatus.UNPROCESSABLE_ENTITY, [])


def test_run_curation_should_keep_existing_project_when_dataset_access_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that force_delete doesn't delete the old project when the new run can't reach the dataset."""
    marker = tmp_path / 'projects' / 'CUR-1' / 'keep.txt'
    marker.parent.mkdir(parents=True)
    marker.write_text('old project', encoding='utf-8')

    def deny(*_args: object) -> None:
        raise DatasetNotFoundError

    monkeypatch.setattr(curation, 'check_ds_read_access', deny)
    form = SetupForm(pid='doi:10.5072/FK2/ABC', project_number='CUR-1', force_delete=True)

    with pytest.raises(DatasetNotFoundError):
        asyncio.run(curation.run_curation(form, main_dir=tmp_path, res_dir=tmp_path))

    assert marker.exists()


def test_init_curation_should_keep_main_dir_when_project_number_is_main_dir_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that replacing a project named like MAIN_DIR keeps the database and other projects (GHSA-jgcw-v3hm-f549)."""
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    main_dir = tmp_path / 'workdir'
    other_project = main_dir / 'projects' / 'CUR-1' / 'keep.txt'
    other_project.parent.mkdir(parents=True)
    other_project.write_text('other project', encoding='utf-8')
    form = SetupForm(pid='doi:10.5072/FK2/ABC', project_number='workdir', force_delete=True)
    curation.init_curation(form, main_dir)
    db_file = main_dir / DirectoryManager.DB_SUBDIR / DirectoryManager.DB_FILE_NAME

    curation.init_curation(form, main_dir)

    assert (db_file.exists(), other_project.exists()) == (True, True)


def test_delete_project_should_not_delete_outside_projects_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that deleting a project named '..' from the UI leaves MAIN_DIR in place."""
    main_dir = tmp_path / 'workdir'
    db_file = main_dir / DirectoryManager.DB_SUBDIR / DirectoryManager.DB_FILE_NAME
    db_file.parent.mkdir(parents=True)
    db_file.touch()
    (main_dir / 'projects').mkdir()
    monkeypatch.setattr(helpers, 'get_db_type', lambda: 'duckdb')
    monkeypatch.setattr(helpers, 'get_database', lambda **_kwargs: SimpleNamespace(delete_project=lambda _pn: None))

    NiceGUIHelper.delete_project('..', main_dir)

    assert db_file.exists()
