"""API endpoints for the pydatacuration backend."""

import asyncio
from typing import Annotated

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Query
from pydantic import AfterValidator

from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.backend.services.curation import get_database
from pydatacuration.backend.services.curation import run_curation
from pydatacuration.exceptions import DatasetAccessError
from pydatacuration.exceptions import DatasetNotFoundError
from pydatacuration.exceptions import DatasetUnauthorizedError
from pydatacuration.exceptions import DirectoryExistsError
from pydatacuration.exceptions import describe_error
from pydatacuration.i18n import t
from pydatacuration.services.exporter import Exporter
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.utils import validate_project_number


router = APIRouter()
app_settings = AppSettings()  # The only source of server directories; requests never choose them

# HTTP status for each known error; subclasses before their parent class. Other errors are 500.
ERROR_STATUS_CODES: dict[type[Exception], int] = {
    DirectoryExistsError: 409,
    DatasetUnauthorizedError: 401,
    DatasetNotFoundError: 404,
    DatasetAccessError: 503,
}

# Note: the endpoint is with /api prefix. So to trigger the endpoint the URL should be , for example, http://localhost:8000/api/run-curation.


@router.post('/run-curation')
async def run_curation_endpoint(body: SetupForm) -> dict[str, str]:
    """Runs the curation process and returns a status message.

    Args:
        body (SetupForm): The setup form containing the necessary information for running the curation process
    """
    try:
        await run_curation(body, main_dir=app_settings.main_dir, res_dir=app_settings.res_dir)
        return {'status': 'ok'}
    except Exception as exc:
        status_code = next((code for cls, code in ERROR_STATUS_CODES.items() if isinstance(exc, cls)), 500)
        raise HTTPException(status_code=status_code, detail=describe_error(exc)) from exc


@router.post('/export-word')
async def export_word_endpoint(
    # Not PROJECT_NUMBER_PATTERN: that only applies to new projects, and this one may predate it
    project_number: Annotated[str, Query(min_length=1), AfterValidator(validate_project_number)],
    word_template_name: str | None = Query(None),
) -> dict[str, str]:
    """Exports the curation report as a Word document saved to the project outputs directory.

    Args:
        project_number (str): The project number identifying the curation project.
        word_template_name (str | None): Optional custom Word template filename.
    """
    dirs = DirectoryManager.get_dir_manager_instance(project_number, app_settings.main_dir)
    if not dirs.project_dir.exists():
        raise HTTPException(status_code=404, detail=t('errors.project_not_found', project_number=project_number))

    db = get_database(db_file=dirs.db_path, project_number=project_number)
    exporter = Exporter(db, dirs)
    await asyncio.to_thread(exporter.export_word, word_template_name)

    return {'status': 'ok'}


@router.get('/health')
def health_check() -> dict:
    """Health check endpoint to verify that the API is running.

    Returns:
        dict: A dictionary containing the status of the API.
    """
    return {'status': 'ok'}
