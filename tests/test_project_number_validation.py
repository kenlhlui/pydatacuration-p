"""Test the project number format check (utils/utils.py, backend/models, backend/api.py, frontend/helpers.py)."""

import importlib
import re
from collections.abc import Iterator
from http import HTTPStatus
from pathlib import Path
from types import ModuleType

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from pydatacuration.backend import api
from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.backend.models.app_settings import get_project_number_pattern
from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.frontend.helpers import NiceGUIHelper
from pydatacuration.frontend.helpers import project_number_rule
from pydatacuration.frontend.pages import new_dataset
from pydatacuration.i18n import t
from pydatacuration.utils.utils import PROJECT_NUMBER_CHARACTERS
from pydatacuration.utils.utils import validate_project_number


# Values that must never become a folder name under MAIN_DIR/projects, whatever PROJECT_NUMBER_PATTERN allows
UNSAFE_PROJECT_NUMBERS = ['.', '..', 'a/b', '../CUR-1', 'a\\b', 'CUR 1', 'CUR-1\n', 'ＣＵＲ-1', 'CUR.1']


@pytest.fixture(autouse=True)
def fresh_project_number_pattern() -> Iterator[None]:
    """Clear the shared pattern snapshot around each test, so environment changes in a test take effect."""
    get_project_number_pattern.cache_clear()
    yield
    get_project_number_pattern.cache_clear()


@pytest.mark.parametrize('project_number', ['CUR-999', 'abc_1', 'workdir', ''])
def test_validate_project_number_should_accept_letters_numbers_hyphens_underscores(project_number: str) -> None:
    """Test that the default rule accepts letters, numbers, - and _, and an empty value."""
    assert validate_project_number(project_number) == project_number


@pytest.mark.parametrize('project_number', UNSAFE_PROJECT_NUMBERS)
def test_validate_project_number_should_reject_other_characters(project_number: str) -> None:
    """Test that dots, slashes, whitespace and non-ASCII characters are rejected."""
    with pytest.raises(ValueError, match=re.escape(t('setup.project_number_invalid'))):
        validate_project_number(project_number)


def test_validate_project_number_should_accept_match_of_custom_pattern() -> None:
    """Test that a project number matching the configured pattern passes."""
    assert validate_project_number('CUR-12', 'CUR-[0-9]+') == 'CUR-12'


@pytest.mark.parametrize('project_number', ['ABC-12', 'CUR-12x', 'cur-12'])
def test_validate_project_number_should_reject_value_not_matching_custom_pattern(project_number: str) -> None:
    """Test that the configured pattern must match the whole value, with case."""
    with pytest.raises(ValueError, match=re.escape(t('setup.project_number_invalid'))):
        validate_project_number(project_number, 'CUR-[0-9]+')


@pytest.mark.parametrize('project_number', UNSAFE_PROJECT_NUMBERS)
def test_validate_project_number_should_reject_unsafe_value_even_if_pattern_allows_it(project_number: str) -> None:
    """Test that a pattern can't widen the rule to values that aren't a single folder name."""
    with pytest.raises(ValueError, match=re.escape(t('setup.project_number_invalid'))):
        validate_project_number(project_number, r'(?s).*')


def test_app_settings_should_default_project_number_pattern_to_allowed_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test that the default pattern is the fixed rule, so behaviour is unchanged when the setting isn't set."""
    monkeypatch.delenv('PROJECT_NUMBER_PATTERN', raising=False)

    assert AppSettings(_env_file=None).project_number_pattern == PROJECT_NUMBER_CHARACTERS


def test_app_settings_should_reject_invalid_project_number_regex() -> None:
    """Test that a pattern that is not valid regex stops AppSettings from loading."""
    with pytest.raises(ValidationError, match='project_number_pattern'):
        AppSettings(_env_file=None, project_number_pattern='CUR-(')


def test_app_settings_should_read_project_number_pattern_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that PROJECT_NUMBER_PATTERN is read from the environment."""
    monkeypatch.setenv('PROJECT_NUMBER_PATTERN', 'CUR-[0-9]+')

    assert AppSettings(_env_file=None).project_number_pattern == 'CUR-[0-9]+'


def test_documented_env_example_should_load_through_app_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that the PROJECT_NUMBER_PATTERN line in docs/app_settings/README.md loads as written."""
    monkeypatch.delenv('PROJECT_NUMBER_PATTERN', raising=False)
    readme = Path(__file__).parents[1] / 'docs' / 'app_settings' / 'README.md'
    line = next(x for x in readme.read_text(encoding='utf-8').splitlines() if x.startswith('PROJECT_NUMBER_PATTERN='))
    env_file = tmp_path / '.env'
    env_file.write_text(line + '\n', encoding='utf-8')

    assert AppSettings(_env_file=env_file).project_number_pattern == 'CUR-[0-9]+'


def test_setup_form_should_reject_project_number_not_matching_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that the setup form payload checks the project number against PROJECT_NUMBER_PATTERN."""
    monkeypatch.setenv('PROJECT_NUMBER_PATTERN', 'CUR-[0-9]+')

    with pytest.raises(ValidationError, match='project_number'):
        SetupForm(pid='doi:10.5072/FK2/ABC', project_number='ABC-1')


def test_setup_form_should_accept_project_number_matching_pattern(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a project number matching PROJECT_NUMBER_PATTERN passes the setup form."""
    monkeypatch.setenv('PROJECT_NUMBER_PATTERN', 'CUR-[0-9]+')

    assert SetupForm(pid='doi:10.5072/FK2/ABC', project_number='CUR-1').project_number == 'CUR-1'


@pytest.mark.parametrize(
    ('value', 'pattern', 'expected'),
    [
        ('', PROJECT_NUMBER_CHARACTERS, t('common.required_field')),
        ('a/b', PROJECT_NUMBER_CHARACTERS, t('setup.project_number_invalid')),
        ('ABC-1', 'CUR-[0-9]+', t('setup.project_number_invalid')),
        ('CUR-1', 'CUR-[0-9]+', None),
        ('CUR-1', None, None),
    ],
)
def test_project_number_rule_should_return_form_message(value: str, pattern: str | None, expected: str | None) -> None:
    """Test the form rule: required, unsafe, not matching the pattern, and valid."""
    assert project_number_rule(value, pattern) == expected


@pytest.fixture
def new_dataset_page(monkeypatch: pytest.MonkeyPatch) -> Iterator[ModuleType]:
    """Load the /new page module again with a custom project number pattern, then restore it for later tests.

    Yields:
        ModuleType: The reloaded page module.
    """
    monkeypatch.setenv('PROJECT_NUMBER_PATTERN', 'CUR-[0-9]+')
    monkeypatch.setenv('PROJECT_NUMBER', '')
    yield importlib.reload(new_dataset)
    monkeypatch.undo()
    get_project_number_pattern.cache_clear()
    importlib.reload(new_dataset)


def test_new_dataset_page_should_share_project_number_pattern_with_backend(new_dataset_page: ModuleType) -> None:
    """Test that /new checks project numbers against the same snapshot as the backend validator."""
    assert new_dataset_page.project_number_pattern is get_project_number_pattern()


@pytest.fixture
def api_client() -> TestClient:
    """Return a client for the API router, mounted under /api as in app.py.

    Returns:
        TestClient: The client.
    """
    app = FastAPI()
    app.include_router(api.router, prefix='/api')
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize('project_number', ['', *UNSAFE_PROJECT_NUMBERS])
def test_export_word_endpoint_should_return_422_for_bad_project_number(
    api_client: TestClient, project_number: str
) -> None:
    """Test that the export endpoint rejects a blank or unsafe project number before using it as a folder."""
    response = api_client.post('/api/export-word', params={'project_number': project_number})

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_export_word_endpoint_should_not_apply_custom_pattern(
    api_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that an existing project whose number doesn't match a newer PROJECT_NUMBER_PATTERN can still be found."""
    monkeypatch.setenv('PROJECT_NUMBER_PATTERN', 'CUR-[0-9]+')
    monkeypatch.setattr(api, 'app_settings', AppSettings(main_dir=tmp_path, res_dir=tmp_path))

    response = api_client.post('/api/export-word', params={'project_number': 'OLD-1'})

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize('project_number', ['', *UNSAFE_PROJECT_NUMBERS])
def test_delete_project_should_refuse_bad_project_number(tmp_path: Path, project_number: str) -> None:
    """Test that the project table's delete action refuses a blank or unsafe project number."""
    result = NiceGUIHelper.delete_project(project_number, tmp_path)

    assert result == (False, t('projects.invalid_project_number'))
