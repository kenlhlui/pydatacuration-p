"""Fixtures for the end-to-end tests: run the curation pipeline once against a live Dataverse."""

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path

import pytest
from db_choice import e2e_db_env
from loguru import logger

from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.backend.services.curation import run_curation
from pydatacuration.db import get_database
from pydatacuration.services.exporter import Exporter
from pydatacuration.utils.directory_manager import DirectoryManager


PROJECT_NUMBER = 'E2E-001'
RES_DIR = Path('res')


@dataclass(frozen=True)
class CuratedProject:
    """Outcome of one curation run: its directories, the check results keyed by check_id and the checklist item IDs."""

    dirs: DirectoryManager
    results: dict[str, list]
    checklist_item_ids: set[str]


@pytest.fixture(scope='session')
def curated_project(tmp_path_factory: pytest.TempPathFactory) -> CuratedProject:
    """Curate the seeded dataset and export the Word report, once per test session."""
    db_env = e2e_db_env()  # First: a missing database setting stops the run before anything is set up.
    main_dir = tmp_path_factory.mktemp('workdir')
    logs_dir = main_dir / 'logs'
    logs_dir.mkdir()

    form = SetupForm(
        base_url=os.environ['E2E_BASE_URL'],
        api_token=os.environ['E2E_API_TOKEN'],
        pid=os.environ['E2E_PID'],
        project_number=PROJECT_NUMBER,
        curator_name='E2E CI',
        curator_email='e2e@example.org',  # project_metadata.curator_email is NOT NULL
        checklist='checklist-high.yaml',
        check_zip=True,
        force_delete=True,
    )
    with pytest.MonkeyPatch.context() as mp:
        for name, value in db_env.items():  # Never the database in .env, which may be a real one.
            mp.setenv(name, value)

        # Added just before the try, so every failure after it still removes it.
        sink_id = logger.add(logs_dir / 'e2e.log', level='DEBUG')  # The pipeline deletes the project dir on failure.
        try:
            asyncio.run(run_curation(form, main_dir=main_dir, res_dir=RES_DIR))
            dirs = DirectoryManager.get_dir_manager_instance(PROJECT_NUMBER, main_dir, res_dir=RES_DIR)
            db = get_database(db_file=dirs.db_path, project_number=PROJECT_NUMBER)
            Exporter(db, dirs).export_word()
        finally:
            logger.remove(sink_id)  # Keep later unit tests' logs out of e2e.log.

        # read_table_records returns one empty placeholder row when nothing was written; skip it.
        rows = db.read_check_results()['check_results']
        results = {row['check_id']: row['results'] for row in rows if row.get('check_id')}
        (main_dir / 'check_results.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
        checklist_item_ids = {item.id for item in db.read_checklist()}
    return CuratedProject(dirs=dirs, results=results, checklist_item_ids=checklist_item_ids)
