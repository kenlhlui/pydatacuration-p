"""Test the checklist page's database reads and dashboard counters (#536)."""

from collections import Counter
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import date
from datetime import datetime
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing import user_simulation

from pydatacuration.db import DatabaseBackend
from pydatacuration.db import get_database
from pydatacuration.db.sqlmodels import Checklist
from pydatacuration.db.sqlmodels import ChecklistMetadata
from pydatacuration.db.sqlmodels import CheckResult
from pydatacuration.db.sqlmodels import ProjectMetadata
from pydatacuration.frontend.pages import checklist


pytestmark = pytest.mark.anyio

PROJECT = 'P-1'


def _item(item_id: str, **fields: Any) -> Checklist:
    return Checklist(project_number=PROJECT, id=item_id, section='S', action='Act', priority='info', **fields)


@pytest.fixture
def automated_check_ids() -> list[str]:
    """Item 1.0's automated check IDs; override with parametrize."""
    return ['probe_check']


@pytest.fixture
def check_results() -> list[CheckResult]:
    """The stored check results; override with parametrize."""
    return [
        CheckResult(
            project_number=PROJECT,
            check_id='probe_check',
            check_name='Probe check',
            description='',
            unit='',
            results=['probe-result.txt'],
        )
    ]


@pytest.fixture
def db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    automated_check_ids: list[str],
    check_results: list[CheckResult],
) -> DatabaseBackend:
    """Create a project with 3 checklist items.

    1.0 has a comment, 1:30 spent and the automated checks; 1.1 has a whitespace-only comment and 0:00 spent;
    1.2 has nothing.
    """
    monkeypatch.setenv('DB_TYPE', 'duckdb')
    db_file = tmp_path / 'db.duckdb'
    setup = get_database(db_file=db_file)
    setup.create_database()
    setup.create_tables()
    setup.merge_records_to_table(
        ProjectMetadata(
            project_number=PROJECT,
            dataset_id=1,
            datasetid=1,
            log_init_date=date(2026, 1, 1),
            last_modified_datetime=datetime(2026, 1, 1),  # noqa: DTZ001 - column is naive DATETIME
        )
    )
    setup.merge_records_to_table(ChecklistMetadata(project_number=PROJECT, name='Test checklist'))
    for item in (
        _item(
            '1.0',
            status='Pass',
            comments='done',
            time_spent=timedelta(minutes=1, seconds=30),
            automated_check_ids=automated_check_ids,
        ),
        _item('1.1', status='Follow-up', comments='  \n', time_spent=timedelta(0)),
        _item('1.2'),
        *check_results,
    ):
        setup.merge_records_to_table(item)
    return get_database(db_file=db_file, project_number=PROJECT)


@pytest.fixture
def reads(db: DatabaseBackend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Counter[str]:
    """Point the checklist page at the fixture database and count its checklist and check-result reads."""
    reads: Counter[str] = Counter()
    for name in ('read_checklist', 'read_with_in_filter'):
        read = getattr(db, name)

        def spy(*args, _name=name, _read=read, **kwargs):
            reads[_name] += 1
            return _read(*args, **kwargs)

        monkeypatch.setattr(db, name, spy)
    monkeypatch.setattr(checklist, 'get_database', lambda **_: db)
    monkeypatch.setattr(checklist, 'MAIN_DIR', tmp_path)
    return reads


@asynccontextmanager
async def open_checklist_page() -> AsyncGenerator[User]:
    async def root() -> None:
        await checklist.checklist_page(PROJECT)

    async with user_simulation(root=root) as user:
        await user.open('/')
        yield user


async def clear_time_spent(user: User) -> None:
    """Clear item 1.0's time spent, which refreshes the dashboard, and wait for the refresh."""
    time_input = user.find(kind=ui.input, content='1:30')
    for element in time_input.elements:
        element.value = ''
    time_input.trigger('change')
    await user.should_see('Total Time Spent (1/3)')


async def test_page_load_should_read_checklist_once(reads: Counter[str]) -> None:
    async with open_checklist_page():
        assert reads['read_checklist'] == 1


async def test_page_load_should_not_query_check_results_per_item(reads: Counter[str]) -> None:
    async with open_checklist_page():
        assert reads['read_with_in_filter'] == 0


@pytest.mark.usefixtures('reads')
async def test_page_should_show_stored_check_results() -> None:
    async with open_checklist_page() as user:
        await user.should_see('probe-result.txt')


@pytest.mark.usefixtures('reads')
@pytest.mark.parametrize('check_results', [[]])
async def test_page_should_open_when_no_check_results_are_stored() -> None:
    async with open_checklist_page() as user:
        await user.should_see('No automated checks configured')


@pytest.mark.usefixtures('reads')
@pytest.mark.parametrize('automated_check_ids', [['probe_check', 'probe_check']])
async def test_page_should_show_repeated_check_once() -> None:
    async with open_checklist_page() as user:
        await user.should_see('probe-result.txt')
        assert len(user.find(content='probe-result.txt').elements) == 1


async def test_dashboard_refresh_should_read_checklist_once(reads: Counter[str]) -> None:
    async with open_checklist_page() as user:
        reads.clear()
        await clear_time_spent(user)
        assert reads['read_checklist'] == 1


@pytest.mark.usefixtures('reads')
async def test_dashboard_refresh_should_show_updated_total_time() -> None:
    async with open_checklist_page() as user:
        await clear_time_spent(user)
        await user.should_see('00:00:00')


@pytest.mark.usefixtures('reads')
async def test_dashboard_should_not_count_whitespace_only_comments() -> None:
    async with open_checklist_page() as user:
        await user.should_see('1/3')


@pytest.mark.usefixtures('reads')
async def test_dashboard_should_count_zero_time_as_time_input() -> None:
    async with open_checklist_page() as user:
        await user.should_see('Total Time Spent (2/3)')


@pytest.mark.usefixtures('reads')
async def test_dashboard_should_count_items_by_status() -> None:
    async with open_checklist_page() as user:
        await user.should_see('Pass (33.3%)')
