"""Helper functions for NiceGUI components."""

import re
import time
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from loguru import logger
from nicegui import app
from nicegui import ui

from pydatacuration.checklist.utils import discover_checklist_files
from pydatacuration.db import DatabaseBackend
from pydatacuration.db import get_database
from pydatacuration.db import get_db_type
from pydatacuration.db.sqlmodels import Checklist
from pydatacuration.frontend.models.status_options import StatusOptions
from pydatacuration.frontend.reusable_elements import action_button
from pydatacuration.i18n import t
from pydatacuration.services.exporter import Exporter
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.utils import validate_pid
from pydatacuration.utils.utils import validate_project_number


class NiceGUIHelper:  # noqa: PLR0904
    """Helper class for NiceGUI components."""

    def __init__(self, db: DatabaseBackend, project_number: str) -> None:
        """Initialize NiceGUIHelper.

        Args:
            db (DatabaseBackend): Database backend instance.
            project_number (str): Project number to work with.
        """
        self.db: DatabaseBackend = db
        self.project_number: str = project_number
        # Timer tracking: {item_id: {'start_time': timestamp, 'elapsed': seconds}}
        self.timers: dict[str, dict] = {}
        self.refresh_callback: Callable | None = None

    def get_checklist_items(self) -> list[Checklist]:
        """Get all checklist items from the database database for the specified project.

        The checklist type is determined by what was stored in the database during setup.

        Args:
            project_number (str): Project number to get checklist items for.

        Returns:
            list[Checklist]: List of checklist items with their details.

        """
        checklist_items = self.db.read_checklist()

        # Change the timedelta to MM:SS format for each item to prevent JSON serialization issues
        for item in checklist_items:
            time_spent = item.time_spent
            if isinstance(time_spent, timedelta):
                total_seconds = int(time_spent.total_seconds())
                minutes = total_seconds // 60
                seconds = total_seconds % 60
                item.time_spent = f'{minutes}:{seconds:02d}'
            elif time_spent is None:
                item.time_spent = ''

        return checklist_items

    def handle_status_change(self, item_id: str, new_status: str) -> None:
        """Handle status change with auto-save."""
        self.db.update_checklist_item(item_id=item_id, status=new_status)
        ui.notify(
            t('checklist.status_updated', item_id=item_id), type='positive', position='top-right', close_button=True
        )
        if self.refresh_callback:
            self.refresh_callback()

    def handle_comments_change(self, item_id: str, new_comments: str) -> None:
        """Handle comments change."""
        self.db.update_checklist_item(item_id=item_id, comments=new_comments)
        ui.notify(
            t('checklist.comments_updated', item_id=item_id), type='positive', position='top-right', close_button=True
        )
        if self.refresh_callback:
            self.refresh_callback()

    def handle_time_change(self, item_id: str, time_spent_input: str) -> None:
        """Handle time change with validation."""
        if not time_spent_input:
            self.db.update_checklist_item(item_id=item_id, clear_time_spent=True)
            ui.notify(
                t('checklist.time_cleared', item_id=item_id), type='positive', position='top-right', close_button=True
            )
            if self.refresh_callback:
                self.refresh_callback()
        elif self.validate_time_format(time_spent_input):
            parts = time_spent_input.split(':')
            time_spent_delta: timedelta = timedelta(minutes=int(parts[0]), seconds=int(parts[1]))
            self.db.update_checklist_item(item_id=item_id, time_spent=time_spent_delta)
            ui.notify(
                t('checklist.time_updated', item_id=item_id), type='positive', position='top-right', close_button=True
            )
            if self.refresh_callback:
                self.refresh_callback()
        else:
            ui.notify(t('checklist.time_format_invalid'), type='negative')

    def render_status_progress(self, color_map: dict[str, str] | None = None) -> None:
        """Render circular progress indicators for each status count."""
        status_counts = self.db.get_status_count()
        total = sum(status_counts.values())

        # Reorder status_counts to match the order of StatusOptions model fields (None = 'No Status' last),
        # and fill in missing statuses with 0
        keys = [f.alias for f in StatusOptions.model_fields.values()] + [None]
        status_counts = {k: status_counts.get(k, 0) for k in keys}

        logger.debug(f'The status_counts are: {status_counts}')

        for status, count in status_counts.items():
            label = status or t('checklist.no_status')
            value = round((count / total * 100), 1) if total > 0 else 0
            color = color_map[label] if (color_map and label in color_map) else 'primary'
            with ui.column().classes('flex-1 items-center gap-1'):
                with ui.element('div').classes('relative'):
                    ui.circular_progress(
                        value=value,
                        min=0,
                        max=100,
                        size='120px',
                        color=color,
                    ).props(f'show-value=false aria-label="{label}"')  # if supported by your version

                    ui.label(f'{count}').classes(
                        'absolute inset-0 flex items-center justify-center text-2xl font-bold'
                    ).style(f'color: {color}')

                ui.label(f'{label} ({value}%)').classes('text-sm text-center')

    def render_comment_input_counter(self) -> None:
        """Render comment input counter."""
        comment_input_count = self.db.get_comment_input_count()
        total_items = len(self.get_checklist_items())
        comment_input_counter = f'{comment_input_count}/{total_items}' if total_items > 0 else '0/0'
        with ui.column().classes('flex-1 items-center gap-1'):
            with ui.element('div').classes('flex items-center justify-center').style('height: 120px'):
                ui.label(f'{comment_input_counter}').classes('text-5xl font-bold text-center w-full')
            ui.label(t('checklist.items_with_comments')).classes('text-sm text-center')

    def _get_time_spent_input_count(self) -> str:
        """Get count of checklist items that have time spent input.

        Return:
            str: A string in the format "X/Y" where X is the count of items with time spent input and Y is the total number of items.

        """  # noqa: E501
        time_spent_count = self.db.get_time_spent_input_count()
        items = self.get_checklist_items()

        counter = f'{time_spent_count}/{len(items)}' if items else '0/0'
        return counter

    def get_total_time_str(self) -> str:
        """Return total time spent across all checklist items as H:MM string."""
        items = self.get_checklist_items()
        total_seconds = 0
        for item in items:
            if item.time_spent:
                try:
                    parts = item.time_spent.split(':')
                    total_seconds += int(parts[0]) * 60 + int(parts[1])
                except (ValueError, IndexError):
                    continue
        hours = total_seconds // 3600
        minutes = (total_seconds % 3600) // 60
        seconds = total_seconds % 60
        return f'{hours:02d}:{minutes:02d}:{seconds:02d}'

    @staticmethod
    def validate_time_format(time_str: str) -> bool:
        """Validate MM:SS format."""
        return bool(re.match(r'^[0-9]{1,2}:[0-5][0-9]$', time_str)) if time_str else True

    def is_timer_running(self, item_id: str) -> bool:
        """Check if a timer is currently running for an item.

        Args:
            item_id (str): The checklist item ID to check.

        Returns:
            bool: True if timer is running, False otherwise.
        """
        return item_id in self.timers

    def start_timer(self, item_id: str, time_input: ui.input | None = None) -> None:
        """Start a timer for a specific checklist item.

        Args:
            item_id (str): The checklist item ID to start timer for.
            time_input (ui.input | None): Optional input field to update in real-time.
        """
        if item_id in self.timers:
            ui.notify(t('checklist.timer_already_running', item_id=item_id), type='warning')
            return

        self.timers[item_id] = {'start_time': time.time(), 'elapsed': 0, 'input': time_input}
        ui.notify(
            t('checklist.timer_started', item_id=item_id), type='positive', position='top-right', close_button=True
        )

        # Start a background timer to update the display every second
        if time_input:
            self._update_timer_display(item_id)

    def _update_timer_display(self, item_id: str) -> None:
        """Update the timer display every second.

        Args:
            item_id (str): The checklist item ID to update display for.
        """
        if item_id not in self.timers:
            return

        timer_data = self.timers[item_id]
        elapsed_seconds = int(time.time() - timer_data['start_time']) + timer_data['elapsed']
        time_str = self.format_elapsed_time(elapsed_seconds)

        # Update the input field if available
        if timer_data.get('input'):
            timer_data['input'].value = time_str

        # Schedule next update if timer is still running
        if item_id in self.timers:
            ui.timer(1.0, lambda: self._update_timer_display(item_id), once=True)

    def stop_timer(self, item_id: str, time_input: ui.input | None = None) -> None:
        """Stop a timer and save the elapsed time.

        Args:
            item_id (str): The checklist item ID to stop timer for.
            time_input (ui.input | None): The input field to update with the elapsed time.
        """
        if item_id not in self.timers:
            ui.notify(t('checklist.timer_not_running', item_id=item_id), type='warning')
            return

        timer_data = self.timers[item_id]
        elapsed_seconds = int(time.time() - timer_data['start_time']) + timer_data['elapsed']

        # Convert to MM:SS format for display
        minutes = elapsed_seconds // 60
        seconds = elapsed_seconds % 60
        time_str = f'{minutes}:{seconds:02d}'

        # Update the input field
        if time_input:
            time_input.value = time_str

        # Save to database as timedelta
        time_delta = timedelta(seconds=elapsed_seconds)
        self.db.update_checklist_item(item_id=item_id, time_spent=time_delta)

        # Remove from active timers
        del self.timers[item_id]

        ui.notify(
            t('checklist.timer_stopped', item_id=item_id, time=time_str),
            type='positive',
            position='top-right',
            close_button=True,
        )
        if self.refresh_callback:
            self.refresh_callback()

    def toggle_timer(self, item_id: str, time_input: ui.input, button: ui.button) -> None:
        """Toggle timer start/stop for a checklist item.

        Args:
            item_id (str): The checklist item ID.
            time_input (ui.input): The input field to update with elapsed time.
            button (ui.button): The button to update icon/color.
        """
        if self.is_timer_running(item_id):
            # Stop the timer
            self.stop_timer(item_id, time_input)
            # Update button to "Start" state
            button.props(f'icon=play_arrow aria-label="{t("checklist.start_timer_aria", item_id=item_id)}"')
            button.style(replace='color: #556B2F;')
            button._props['icon'] = 'play_arrow'
            button.update()
        else:
            # Start the timer
            self.start_timer(item_id, time_input)
            # Update button to "Stop" state
            button.props(f'icon=stop aria-label="{t("checklist.stop_timer_aria", item_id=item_id)}"')
            button.style(replace='color: #C8102E;')
            button._props['icon'] = 'stop'
            button.update()

    @staticmethod
    def format_elapsed_time(elapsed_seconds: int) -> str:
        """Format elapsed seconds into MM:SS format.

        Args:
            elapsed_seconds (int): Number of elapsed seconds.

        Returns:
            str: Time formatted as MM:SS.
        """
        minutes = elapsed_seconds // 60
        seconds = elapsed_seconds % 60
        return f'{minutes}:{seconds:02d}'

    @staticmethod
    def confirm_new_dataset() -> None:
        """Confirm and navigate to new dataset."""

        def handle_confirm() -> None:
            app.storage.user.clear()
            ui.navigate.to('/')

        with ui.dialog() as dialog, ui.card().style('min-width: min(400px, 90vw);'):
            ui.label(t('checklist.confirm_new_dataset')).classes('text-xl font-semibold')
            with ui.row().classes('w-full justify-end gap-2').style('margin-top: 20px;'):
                action_button(t('common.continue'), on_click=lambda: [dialog.close(), handle_confirm()], color='red')
                action_button(t('common.cancel'), on_click=dialog.close)
        dialog.open()

    @staticmethod
    def get_all_schemas(main_dir: Path) -> list[dict]:
        """Get all available schemas (projects) from the database.

        Returns:
            list[dict]: List of schemas with metadata
        """
        try:
            backend = get_db_type()

            # For DuckDB, we need the file to exist
            db_file: Path | None = None
            if backend == 'duckdb':
                db_dir = Path(main_dir) / 'db'
                db_file = db_dir / DirectoryManager.DB_FILE_NAME
                if not db_file.exists():
                    return []

            # One backend instance; all project metadata records are read in one query
            db = get_database(db_file=db_file)
            project_metadata_schema = db.read_all_project_metadata_records()

            # Sort by last modified (most recent first). The table page shows it in the browser's time zone.
            project_metadata_schema.sort(key=lambda x: x['last_modified_datetime'], reverse=True)

            return project_metadata_schema

        except Exception as e:
            logger.error(f'Error fetching schemas: {e}')
            return []

    @staticmethod
    def delete_project(project_number: str | None, main_dir: Path) -> tuple[bool, str]:
        """Delete a specific project by removing its database records and the project directory.

        Args:
            project_number (str | None): Project number of the project to delete.
            main_dir (Path): Main directory where the database, logs, and project directories are stored.

        """
        if not project_number:
            return False, t('projects.invalid_project_number')

        def delete_project_records(project_number: str) -> tuple[bool, str]:
            """Delete a specific project's records from the database.

            Args:
                project_number (str): Project number of the project to delete.

            Returns:
                tuple[bool, str]: Success status and message
            """
            try:
                from pydatacuration.db import get_db_type

                backend = get_db_type()

                db_file: Path | None = None
                if backend == 'duckdb':
                    db_dir = Path(main_dir) / DirectoryManager.DB_SUBDIR
                    db_file = db_dir / DirectoryManager.DB_FILE_NAME
                    if not db_file.exists():
                        return False, 'Database file not found'

                db = get_database(db_file=db_file)
                db.delete_project(project_number)

                return True, f'Project records for {project_number} deleted successfully'

            except Exception as e:
                return False, f'Error deleting project records: {str(e)}'

        def delete_project_directory(project_number: str) -> None:
            """Delete the project directory for a specific project number.

            Args:
                project_number (str): Project number of the project to delete.

            """
            try:
                dir_manager = DirectoryManager(main_dir=main_dir, project_number=project_number)
                dir_manager.delete_dir(main_dir / 'projects' / project_number)
            except Exception as e:
                logger.error(f'Error deleting project directory for {project_number}: {e}')

        delete_project_directory(project_number)
        delete_project_records(project_number)
        return True, t('projects.deleted', project_number=project_number)

    @staticmethod
    def export_word(db: DatabaseBackend, dir_manager: DirectoryManager, word_template_name: str | None = None) -> None:
        """Save curation report to Word."""
        exporter = Exporter(db, dir_manager)
        exporter.export_word(word_template_name=word_template_name)
        docx_file_name = exporter.get_docx_file_name()

        ui.download.file(
            Path(dir_manager.outputs_dir, 'curation_report.docx'),
            docx_file_name,
        )

        ui.notify(t('checklist.report_saved'), type='positive')

    @staticmethod
    def export_yaml_button(db: DatabaseBackend, dir_manager: DirectoryManager) -> None:
        """Export YAML file from the project directory."""
        exporter = Exporter(db, dir_manager)
        exporter.export_yaml()

        ui.notify(t('checklist.yaml_exported'), type='positive')


# ============================================================================
# Functions for returning dictionary for returning options
# ============================================================================


def checklist_options(res_dir: Path) -> dict[str, str]:
    """Get checklist options for select input by discovering available checklist files.

    Returns:
        dict[str, str]: Dictionary mapping checklist identifiers to display names.
    """
    # Discover available checklist files
    options = discover_checklist_files(res_dir)

    # Add blank option as the first option
    return {'': t('setup.checklist_placeholder'), **options}


def back_to_main_menu_button() -> None:
    """Create a centered 'Back to Main Menu' button."""
    with ui.row().classes('justify-left my-4'):
        action_button(t('common.back'), on_click=lambda: ui.navigate.to('/'))


def create_checklist_select(res_dir: Path, current_value: str, on_change=None) -> ui.select:
    """Create a checklist selection list with proper styling.

    Args:
        res_dir (Path): Path to the resources directory
        current_value (str): Current checklist
        on_change: Callback function for value changes

    Returns:
        NiceGUI select element
    """
    # TODO: consider whether this should be read from a database, rather than a yaml file.
    # Create label outside the select
    ui.label(t('setup.checklist_label')).classes('pdc-form-label')

    # Create select without internal label - display capitalized but use lowercase values
    select = (
        ui.select(options=checklist_options(res_dir), value=current_value).classes('pdc-input').style('width: 100%')
    )

    if on_change:
        select.on_value_change(on_change)

    return select


# ============================================================================
# Validation functions for NiceGUI inputs
# ============================================================================
def project_number_rule(v: str) -> str | None:
    """Validate project number input for NiceGUI forms.

     - Must not be empty
     - Must match the expected format (validated by validate_project_number)

    Args:
        v (str): The project number input value.

    Returns:
        str | None: An error message if validation fails, or None if validation passes.
    """
    if not v:
        return t('common.required_field')
    try:
        validate_project_number(v)
        return None
    except ValueError as e:
        return str(e)


def pid_rule(v: str, patterns: list[str]) -> str | None:
    """Validate PID input for NiceGUI forms.

     - Must not be empty
     - Must match one of the patterns (validated by validate_pid)

    Args:
        v (str): The PID input value.
        patterns (list[str]): The accepted PID patterns, from the PID_PATTERNS setting.

    Returns:
        str | None: An error message if validation fails, or None if validation passes.
    """
    if not v:
        return t('common.required_field')
    try:
        validate_pid(v, patterns)
        return None
    except ValueError as e:
        return str(e)
