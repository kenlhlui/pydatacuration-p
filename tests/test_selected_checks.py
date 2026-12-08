"""Test that a curation runs only the automated checks its checklist selects (#316)."""

from pathlib import Path
from unittest.mock import MagicMock
from unittest.mock import call

import pytest
from loguru import logger

from pydatacuration.checklist.checklist_model import ChecklistYAML
from pydatacuration.checklist.utils import get_automated_check_ids
from pydatacuration.checklist.utils import get_checklist_content
from pydatacuration.checklist.utils import get_checklist_paths_from_res_dir
from pydatacuration.i18n import load_catalogue


RES_DIR = Path(__file__).parents[1] / 'res'

CATALOGUED_CHECK_IDS = sorted(load_catalogue()['checks'])


@pytest.fixture
def warnings():
    """Collect the messages logged at WARNING and above while the test runs."""
    messages = []
    sink_id = logger.add(messages.append, format='{message}', level='WARNING')
    yield messages
    logger.remove(sink_id)


def _check_calls(recorder: MagicMock) -> list:
    """Return the calls to the sub-checkers, leaving out those to the result writer.

    method_calls, unlike mock_calls, leaves out the __hash__ calls of run_checks putting the checks in a dict.
    """
    return [c for c in recorder.method_calls if not c[0].startswith('check_result_writer')]


def _checklist(*automated_check_ids: list[str] | None) -> ChecklistYAML:
    """Return a checklist with one item per argument, each selecting those automated checks."""
    return ChecklistYAML.model_validate(
        {
            'checklist_metadata': {'name': 'Test', 'version': '1', 'created_by': ['Tester'], 'status': 'draft'},
            'checklist': [
                {
                    'id': str(number),
                    'action': 'Action',
                    'priority': 'required',
                    'section': 'Section',
                    'check_type': 'Manual',
                    'automated_check_ids': check_ids,
                }
                for number, check_ids in enumerate(automated_check_ids, start=1)
            ],
        }
    )


def test_run_checks_should_run_only_the_selected_check(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({'license'})

    # Assert
    assert _check_calls(recorder) == [call.metadata_checker.check_license()]


def test_run_checks_should_run_a_check_that_writes_two_results_once(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({'file_openability', 'unsupported_files'})

    # Assert
    assert _check_calls(recorder) == [
        call.file_open_checker.check_file_open(check_ids={'file_openability', 'unsupported_files'})
    ]


@pytest.mark.parametrize('check_id', ['file_openability', 'unsupported_files'])
def test_run_checks_should_pass_the_file_open_check_only_its_selected_result(check_id, mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({check_id})

    # Assert
    assert _check_calls(recorder) == [call.file_open_checker.check_file_open(check_ids={check_id})]


def test_run_checks_should_run_selected_checks_in_the_usual_order(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({'potential_typos', 'readme_files'})

    # Assert
    assert _check_calls(recorder) == [call.file_name_checker.check_readme_file(), call.misc_checker.check_spelling()]


def test_run_checks_should_pass_the_collection_alias_to_the_depositor_check(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({'depositor_history'})

    # Assert
    assert _check_calls(recorder) == [call.misc_checker.check_depositor_record(collection_alias='my-collection')]


@pytest.mark.parametrize('check_id', CATALOGUED_CHECK_IDS)
def test_run_checks_should_run_a_check_for_every_catalogued_check_id(check_id, mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({check_id})

    # Assert
    assert len(_check_calls(recorder)) == 1


def test_run_checks_should_only_flush_when_no_check_is_selected(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks(set())

    # Assert
    assert recorder.mock_calls == [call.check_result_writer.flush()]


def test_run_checks_should_skip_an_unknown_check_id(mocked_checker):
    # Arrange
    checker, recorder = mocked_checker

    # Act
    checker.run_checks({'not_a_check'})

    # Assert
    assert recorder.mock_calls == [call.check_result_writer.flush()]


def test_run_checks_should_warn_about_an_unknown_check_id(warnings, mocked_checker):
    # Arrange
    checker, _ = mocked_checker

    # Act
    checker.run_checks({'not_a_check'})

    # Assert
    assert any('not_a_check' in message for message in warnings)


def test_get_automated_check_ids_should_collect_the_ids_of_every_item():
    # Arrange
    checklist = _checklist(['license', 'termsOfUse'], ['readme_files'])

    # Act
    check_ids = get_automated_check_ids(checklist)

    # Assert
    assert check_ids == {'license', 'termsOfUse', 'readme_files'}


def test_get_automated_check_ids_should_skip_items_without_ids():
    # Arrange
    checklist = _checklist(None, [])

    # Act
    check_ids = get_automated_check_ids(checklist)

    # Assert
    assert check_ids == set()


@pytest.mark.parametrize('path', get_checklist_paths_from_res_dir(RES_DIR), ids=lambda path: path.name)
def test_bundled_checklist_should_select_only_existing_checks(path):
    # Arrange
    checklist = get_checklist_content(path.name, RES_DIR)

    # Act
    check_ids = get_automated_check_ids(checklist)

    # Assert
    assert check_ids <= set(CATALOGUED_CHECK_IDS)


@pytest.mark.parametrize('checklist_filename', ['checklist-high.yaml', 'checklist-medium.yaml'])
def test_bundled_checklist_should_select_the_terms_of_access_check(checklist_filename):
    # Arrange
    checklist = get_checklist_content(checklist_filename, RES_DIR)

    # Act
    check_ids = get_automated_check_ids(checklist)

    # Assert
    assert 'termsOfAccess' in check_ids
