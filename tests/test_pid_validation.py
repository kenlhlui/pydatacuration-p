"""Test the PID format check (utils/utils.py, backend/models, frontend/helpers.py)."""

import importlib
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pydatacuration.backend import api
from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.backend.models.app_settings import get_pid_patterns
from pydatacuration.backend.models.setup_form import SetupDefaults
from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.backend.services.db_writer import write_project_metadata_to_db
from pydatacuration.db import get_database
from pydatacuration.frontend.helpers import pid_rule
from pydatacuration.frontend.pages import new_dataset
from pydatacuration.i18n import t
from pydatacuration.utils.utils import DEFAULT_PID_PATTERNS
from pydatacuration.utils.utils import validate_pid


@pytest.mark.parametrize(
    'pid',
    [
        'doi:10.80240/FK2/FCZB4A',
        'doi:10.1000.10/abc',
        'DOI:10.5683/SP3/ABC',
        'hdl:1902.1/12345',
        'hdl:20.500.12345/abc',
        '',
    ],
)
def test_validate_pid_should_accept_doi_and_handle_by_default(pid: str) -> None:
    """Test that DOIs, Handles and an empty value pass the default patterns."""
    assert validate_pid(pid, DEFAULT_PID_PATTERNS) == pid


@pytest.mark.parametrize(
    'pid',
    [
        'perma:ABC123',
        'https://doi.org/10.5683/SP3/ABC',
        '10.5683/SP3/ABC',
        'doi:10.5683',
        'doi:11.5683/SP3/ABC',
        'doi:10.5683/SP3/ABC DEF',
        'doi:10.5683/SP3/ABC\n',
        "doi:10.5683/SP3/ABC'; DROP TABLE project_metadata;--",
        'hdl:abc/def',
        'doi:10.１２３４/abc',
        'doi:10.١٢٣٤/abc',
        'hdl:１９０２.1/abc',
    ],
)
def test_validate_pid_should_reject_other_values_by_default(pid: str) -> None:
    """Test that other protocols, links, bare DOIs and whitespace fail the default patterns."""
    with pytest.raises(ValueError, match=re.escape(t('setup.pid_invalid'))):
        validate_pid(pid, DEFAULT_PID_PATTERNS)


def test_validate_pid_should_accept_match_of_any_pattern() -> None:
    """Test that a PID matching a later pattern in the list passes."""
    assert validate_pid('perma:ABC-123', [*DEFAULT_PID_PATTERNS, r'perma:ABC-\S+']) == 'perma:ABC-123'


def test_app_settings_should_reject_invalid_regex() -> None:
    """Test that a pattern that is not valid regex stops AppSettings from loading."""
    with pytest.raises(ValidationError, match='pid_patterns'):
        AppSettings(_env_file=None, pid_patterns=['doi:('])


def test_app_settings_should_read_pid_patterns_from_env_json(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that PID_PATTERNS is read from the environment as a JSON list."""
    monkeypatch.setenv('PID_PATTERNS', r'["perma:\\S+", "hdl:\\S+"]')

    assert AppSettings(_env_file=None).pid_patterns == [r'perma:\S+', r'hdl:\S+']


def test_setup_form_should_reject_pid_not_matching_patterns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the setup form payload checks the PID against PID_PATTERNS."""
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))

    with pytest.raises(ValidationError, match='pid'):
        SetupForm(pid='perma:ABC123')


def test_setup_form_should_accept_pid_matching_custom_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a custom PID_PATTERNS setting is used by the setup form."""
    monkeypatch.setenv('PID_PATTERNS', r'["perma:\\S+"]')

    assert SetupForm(pid='perma:ABC123').pid == 'perma:ABC123'


@pytest.mark.parametrize(
    ('value', 'expected'),
    [
        ('', t('common.required_field')),
        ('perma:ABC123', t('setup.pid_invalid')),
        ('doi:10.5683/SP3/ABC', None),
    ],
)
def test_pid_rule_should_return_form_message(value: str, expected: str | None) -> None:
    """Test the form rule: required, wrong format, and valid."""
    assert pid_rule(value, DEFAULT_PID_PATTERNS) == expected


DOCUMENTED_PID_PATTERNS = [*DEFAULT_PID_PATTERNS, r'perma:ABC-\S+']


@pytest.fixture
def documented_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write the PID_PATTERNS line from docs/app_settings/README.md to a .env file, with no inherited value.

    Returns:
        Path: The .env file.
    """
    monkeypatch.delenv('PID_PATTERNS', raising=False)
    readme = Path(__file__).parents[1] / 'docs' / 'app_settings' / 'README.md'
    line = next(x for x in readme.read_text(encoding='utf-8').splitlines() if x.startswith('PID_PATTERNS='))
    env_file = tmp_path / '.env'
    env_file.write_text(line + '\n', encoding='utf-8')
    return env_file


def test_documented_env_example_should_load_through_app_settings(documented_env_file: Path) -> None:
    """Test that the documented example loads when the app reads .env itself."""
    assert AppSettings(_env_file=documented_env_file).pid_patterns == DOCUMENTED_PID_PATTERNS


@pytest.mark.skipif(shutil.which('uv') is None, reason='uv is not installed')
def test_documented_env_example_should_load_through_uv_env_file(documented_env_file: Path) -> None:
    """Test that the documented example loads with `uv run --env-file .env`, the documented way to start the app."""
    script = 'import os, sys; sys.stdout.write(os.environ.get("PID_PATTERNS", ""))'
    result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        ['uv', 'run', '--no-project', '--env-file', str(documented_env_file), sys.executable, '-c', script],  # noqa: S607
        capture_output=True,
        text=True,
        check=True,
    )

    assert AppSettings(_env_file=None, pid_patterns=json.loads(result.stdout or 'null')).pid_patterns == (
        DOCUMENTED_PID_PATTERNS
    )


@pytest.fixture(autouse=True)
def fresh_app_settings() -> Iterator[None]:
    """Clear the shared settings snapshot around each test, so environment changes in a test take effect."""
    get_pid_patterns.cache_clear()
    yield
    get_pid_patterns.cache_clear()


def test_setup_form_should_use_pid_patterns_from_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the backend keeps the PID patterns loaded at startup, as the page does, after the setting changes."""
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))
    get_pid_patterns()
    monkeypatch.setenv('PID_PATTERNS', r'["perma:\\S+"]')

    assert SetupForm(project_number='CUR-1', pid='doi:10.5072/FK2/ABC').pid == 'doi:10.5072/FK2/ABC'


def test_setup_form_should_validate_pid_without_default_work_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that checking the PID doesn't need ./workdir when the form is given its own directories."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))

    form = SetupForm(project_number='CUR-1', pid='doi:10.5072/FK2/ABC', main_dir=tmp_path, res_dir=tmp_path)

    assert form.pid == 'doi:10.5072/FK2/ABC'


@pytest.fixture
def new_dataset_page(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the /new page module again with a blank PID prefill and the default PID patterns.

    Returns:
        ModuleType: The reloaded page module.
    """
    monkeypatch.setenv('PID', '')
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))
    return importlib.reload(new_dataset)


def test_new_dataset_page_should_load_with_blank_pid_prefill(new_dataset_page: ModuleType) -> None:
    """Test that /new starts with an empty PID field when PID isn't set in .env."""
    assert new_dataset_page.default_form.model_dump()['pid'] == ''


def test_new_dataset_page_should_share_settings_with_backend(new_dataset_page: ModuleType) -> None:
    """Test that /new checks PIDs against the same settings snapshot as the backend validator."""
    assert new_dataset_page.pid_patterns is get_pid_patterns()


@pytest.mark.parametrize('pid_kwargs', [{'pid': ''}, {}], ids=['blank', 'omitted'])
def test_setup_form_should_require_pid(pid_kwargs: dict) -> None:
    """Test that a submitted setup form must have a PID."""
    with pytest.raises(ValidationError, match='pid'):
        SetupForm(project_number='CUR-1', **pid_kwargs)


def test_setup_defaults_should_allow_missing_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the PID prefill in .env stays optional."""
    monkeypatch.delenv('PID', raising=False)

    assert SetupDefaults(_env_file=None).pid == ''


@pytest.fixture
def curation_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace run_curation in the API with a stub that records the PIDs it receives.

    Returns:
        list[str]: The PIDs passed to run_curation.
    """
    calls: list[str] = []

    async def fake_run_curation(body: SetupForm) -> None:  # noqa: RUF029 - matches the async signature
        calls.append(body.pid)

    monkeypatch.setattr(api, 'run_curation', fake_run_curation)
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))
    return calls


@pytest.fixture
def api_client() -> TestClient:
    """Return a client for the API router, mounted under /api as in app.py.

    Returns:
        TestClient: The client.
    """
    app = FastAPI()
    app.include_router(api.router, prefix='/api')
    return TestClient(app)


@pytest.mark.parametrize(
    'pid_payload', [{'pid': 'perma:ABC123'}, {'pid': ''}, {}], ids=['malformed', 'blank', 'omitted']
)
def test_run_curation_endpoint_should_return_422_for_bad_pid(
    api_client: TestClient, curation_calls: list[str], pid_payload: dict
) -> None:
    """Test that the API rejects a malformed, blank or missing PID."""
    response = api_client.post('/api/run-curation', json={'project_number': 'CUR-1', **pid_payload})

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


@pytest.mark.parametrize(
    'pid_payload', [{'pid': 'perma:ABC123'}, {'pid': ''}, {}], ids=['malformed', 'blank', 'omitted']
)
def test_run_curation_endpoint_should_not_start_curation_for_bad_pid(
    api_client: TestClient, curation_calls: list[str], pid_payload: dict
) -> None:
    """Test that a malformed, blank or missing PID never reaches curation, which would set up the project."""
    api_client.post('/api/run-curation', json={'project_number': 'CUR-1', **pid_payload})

    assert curation_calls == []


def test_run_curation_endpoint_should_start_curation_for_valid_pid(
    api_client: TestClient, curation_calls: list[str]
) -> None:
    """Test that a valid PID reaches curation."""
    api_client.post('/api/run-curation', json={'project_number': 'CUR-1', 'pid': 'doi:10.5072/FK2/ABC'})

    assert curation_calls == ['doi:10.5072/FK2/ABC']


def test_write_project_metadata_should_store_pid_exactly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a PID with quotes and SQL punctuation is stored unchanged by the real database writer."""
    pid = 'doi:10.5072/FK2/O\'Brien;--"%_\\'
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    monkeypatch.setenv('PID_PATTERNS', json.dumps(DEFAULT_PID_PATTERNS))
    db = get_database(db_file=tmp_path / 'db.duckdb', project_number='CUR-1')
    db.create_database()
    db.create_tables()
    checker = SimpleNamespace(
        ds_metadata={'data': {'latestVersion': {'datasetPersistentId': pid, 'id': 2, 'datasetId': 1}}},
        base_url='https://demo.borealisdata.ca/',
    )

    form = SetupForm(project_number='CUR-1', pid=pid, curator_name='Curator', curator_email='curator@example.com')

    write_project_metadata_to_db(db, checker, None, form)

    assert db.read_project_metadata_record()['dataset_pid'] == pid
