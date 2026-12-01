"""Utility functions for project management pages."""

from pathlib import Path

from pydatacuration.backend.models.app_settings import AppSettings
from pydatacuration.frontend.helpers import NiceGUIHelper
from pydatacuration.frontend.notifications import confirm_dialog
from pydatacuration.frontend.notifications import notify
from pydatacuration.frontend.notifications import notify_exception
from pydatacuration.i18n import t


# Create global settings instance
app_settings = AppSettings()

# Load environment variables
MAIN_DIR: Path = Path(app_settings.main_dir)


def confirm_delete_project(schema: dict, refresh_callback) -> None:
    """Show confirmation dialog before deleting a project."""

    async def handle_delete() -> None:
        try:
            success, message = NiceGUIHelper.delete_project(schema.get('project_number'), MAIN_DIR)
        except Exception as e:  # noqa: BLE001
            notify_exception(e)
            return
        if success:
            notify(message, kind='success')
            await refresh_callback()
        else:
            notify(message, kind='error')

    confirm_dialog(
        t('projects.confirm_delete_title', project_number=schema['project_number']),
        handle_delete,
        confirm_label=t('projects.confirm_delete_button'),
        warning=t('projects.confirm_delete_warning'),
    )
