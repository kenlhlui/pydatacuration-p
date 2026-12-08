"""Test that check results and checklist items are written in one commit, not one per record (#522)."""

from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock
from unittest.mock import call

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pydatacuration.backend.services.db_writer import write_checklist_items_to_db
from pydatacuration.checker.check_result_writer import CheckResultWriter
from pydatacuration.checker.checker import Checker
from pydatacuration.checklist.utils import get_checklist_content
from pydatacuration.db import DatabaseBackend
from pydatacuration.db import get_database
from pydatacuration.db.sqlmodels import CheckResult
from pydatacuration.db.sqlmodels import ProjectMetadata


PROJECT_NUMBER = 'P-1'


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DatabaseBackend:
    """Create a DuckDB file holding one project, and return a backend bound to it.

    Returns:
        DatabaseBackend: The backend, bound to PROJECT_NUMBER.
    """
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    db = get_database(db_file=tmp_path / 'db.duckdb', project_number=PROJECT_NUMBER)
    db.create_database()
    db.create_tables()
    db.merge_records_to_table(ProjectMetadata(project_number=PROJECT_NUMBER, dataset_id=1, datasetid=1))
    return db


def _result(check_id: str, project_number: str = PROJECT_NUMBER, results: list[str] | None = None) -> CheckResult:
    return CheckResult(
        project_number=project_number,
        check_id=check_id,
        check_name=check_id,
        description='',
        unit='',
        results=results or [],
    )


@pytest.fixture
def commits(db: DatabaseBackend) -> Generator[list[None]]:  # noqa: ARG001 - db: count only after its setup writes
    """Count the session commits made during the test.

    Yields:
        list[None]: Grows by one item per commit.
    """
    committed: list[None] = []

    def count(_session: Session) -> None:
        committed.append(None)

    event.listen(Session, 'after_commit', count)
    yield committed
    event.remove(Session, 'after_commit', count)


def _check_ids(db: DatabaseBackend) -> set[str]:
    # read_check_results returns one empty placeholder row when the table has none; skip it.
    return {row['check_id'] for row in db.read_check_results()['check_results'] if row.get('check_id')}


def test_merge_records_batch_should_write_all_records(db: DatabaseBackend) -> None:
    """Test that every record in the batch is written."""
    db.merge_records_batch([_result('c1'), _result('c2')])

    assert _check_ids(db) == {'c1', 'c2'}


def test_merge_records_batch_should_update_existing_record(db: DatabaseBackend) -> None:
    """Test that a record with an existing primary key replaces the old one."""
    db.merge_records_batch([_result('c1', results=['old'])])

    db.merge_records_batch([_result('c1', results=['new'])])

    assert (db.read_row(CheckResult, 'check_id', 'c1') or {}).get('results') == ['new']


def test_merge_records_batch_should_raise_when_a_record_fails(db: DatabaseBackend) -> None:
    """Test that a failed batch raises, so the caller knows the results were not saved."""
    with pytest.raises(IntegrityError):
        db.merge_records_batch([_result('c1'), _result('c2', project_number='NO-SUCH-PROJECT')])


def test_merge_records_batch_should_write_nothing_when_a_record_fails(db: DatabaseBackend) -> None:
    """Test that the batch is one transaction: a foreign key violation in the last record undoes the first."""
    with pytest.raises(IntegrityError):
        db.merge_records_batch([_result('c1'), _result('c2', project_number='NO-SUCH-PROJECT')])

    assert _check_ids(db) == set()


def test_merge_records_batch_should_succeed_while_a_reader_is_open(db: DatabaseBackend) -> None:
    """Test that a page reading the database does not block the batch."""
    with db.get_readonly_connection() as (_session, engine), engine.connect():
        db.merge_records_batch([_result('c1')])

    assert _check_ids(db) == {'c1'}


def test_delete_project_should_succeed_while_a_reader_is_open(db: DatabaseBackend) -> None:
    """Test that a reader does not block the cleanup of a failed run either, which would orphan the project."""
    with db.get_readonly_connection() as (_session, engine), engine.connect():
        db.delete_project(PROJECT_NUMBER)

    assert db.read_all_project_metadata_records() == []


def test_check_result_writer_should_not_write_before_flush(db: DatabaseBackend) -> None:
    """Test that write() only collects the result."""
    writer = CheckResultWriter(db)

    writer.write(check_id='license', results=['CC0'])

    assert _check_ids(db) == set()


def test_check_result_writer_flush_should_write_all_results(db: DatabaseBackend) -> None:
    """Test that flush() writes every collected result."""
    writer = CheckResultWriter(db)
    writer.write(check_id='license', results=['CC0'])
    writer.write(check_id='keywords_existence', results=None)

    writer.flush()

    assert _check_ids(db) == {'license', 'keywords_existence'}


def test_check_result_writer_flush_should_commit_once(db: DatabaseBackend, commits: list[None]) -> None:
    """Test that flush() writes all collected results in a single commit."""
    writer = CheckResultWriter(db)
    writer.write(check_id='license', results=['CC0'])
    writer.write(check_id='keywords_existence', results=None)

    writer.flush()

    assert len(commits) == 1


def _run_checks_with_mocked_checkers() -> MagicMock:
    """Run Checker.run_checks() with every sub-checker and the result writer replaced by mocks.

    Returns:
        MagicMock: The parent mock; its mock_calls hold the calls to all of them, in order.
    """
    checker = object.__new__(Checker)  # Skip __init__: the sub-checkers are replaced by mocks.
    recorder = MagicMock()
    for name in (
        'file_name_checker',
        'file_format_checker',
        'file_open_checker',
        'metadata_checker',
        'file_access_checker',
        'misc_checker',
        'check_result_writer',
    ):
        setattr(checker, name, getattr(recorder, name))
    checker.collection_alias = None
    checker.run_checks({'license', 'potential_typos'})
    return recorder


def test_run_checks_should_flush_results_exactly_once() -> None:
    """Test that run_checks() saves the collected results once, not once per check."""
    recorder = _run_checks_with_mocked_checkers()

    assert recorder.mock_calls.count(call.check_result_writer.flush()) == 1


def test_run_checks_should_flush_results_after_the_last_check() -> None:
    """Test that run_checks() saves the collected results once all the checks have run."""
    recorder = _run_checks_with_mocked_checkers()

    assert recorder.mock_calls[-1] == call.check_result_writer.flush()


def test_write_checklist_items_should_write_all_items(db: DatabaseBackend) -> None:
    """Test that every checklist item is written."""
    checklist = get_checklist_content('checklist-high.yaml', Path('res'))

    write_checklist_items_to_db(db, checklist)

    assert {item.id for item in db.read_checklist()} == {item.id for item in checklist.checklist}


def test_write_checklist_items_should_commit_once(db: DatabaseBackend, commits: list[None]) -> None:
    """Test that the checklist items are written in a single commit, not one per item."""
    checklist = get_checklist_content('checklist-high.yaml', Path('res'))

    write_checklist_items_to_db(db, checklist)

    assert len(commits) == 1
