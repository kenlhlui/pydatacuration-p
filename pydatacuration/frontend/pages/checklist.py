"""Checklist page implementation for pydatacuration frontend."""

# ruff: noqa: PLR1702
from html import escape
from pathlib import Path

from nicegui import ui

from pydatacuration.backend.models.app_settings import AppSettings

# Import the options models and loaders
from pydatacuration.checklist.priority_options import load_priority_options
from pydatacuration.db import DatabaseBackend
from pydatacuration.db import get_database

# Import exceptions for error handling
from pydatacuration.frontend.helpers import NiceGUIHelper
from pydatacuration.frontend.helpers import project_number_rule
from pydatacuration.frontend.models.status_options import load_status_options

# Import the standard pop-up messages
from pydatacuration.frontend.notifications import notify_unhandled_errors

# Import the reusable elements
from pydatacuration.frontend.reusable_elements import action_button
from pydatacuration.frontend.reusable_elements import dropdown_menu
from pydatacuration.frontend.reusable_elements import floating_menu
from pydatacuration.frontend.reusable_elements import form_section

# Import reusable components
from pydatacuration.frontend.reusable_elements import scroll_to_top_button

# Import styles and styled components
from pydatacuration.frontend.styles import apply_pdc_styles
from pydatacuration.frontend.styles import create_check_type_badge
from pydatacuration.frontend.styles import create_info_grid
from pydatacuration.frontend.styles import create_priority_badge
from pydatacuration.frontend.styles import create_status_select

# Import the message catalogue
from pydatacuration.i18n import has_message
from pydatacuration.i18n import t
from pydatacuration.utils import open_folder

# Import pydatacuration modules
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.utils import numeric_id_sort_key


# Create global settings instance
app_settings = AppSettings()

# Load environment variables
MAIN_DIR: Path = Path(app_settings.main_dir)
RES_DIR = Path(app_settings.res_dir)


# ============================================================================
# Checklist Page
# ============================================================================


@ui.page('/checklist')
async def checklist_page(project_number: str, view_only: bool = False) -> None:
    """Checklist page with exact styling match.

    Args:
        project_number (str): The project number to load data for.
        view_only (bool): If True, disables all interactive elements for read-only viewing.
    """
    notify_unhandled_errors()
    apply_pdc_styles()

    # The project number comes from the URL, so check it's a single folder name before using it
    if project_number_rule(project_number) is not None:
        ui.label(t('projects.invalid_project_number'))
        return

    # Initialize the db connection for this project number
    dir_manager = DirectoryManager(MAIN_DIR, project_number=project_number, res_dir=RES_DIR)
    db = get_database(db_file=dir_manager.db_path, project_number=project_number)
    helpers = NiceGUIHelper(db, project_number)

    # Load metadata from database
    project_metadata = db.read_project_metadata_record()

    # Load checklist results and checklist metadata from database
    check_results = db.read_check_results()
    checklist_metadata = db.read_checklist_metadata() or {}

    # Load the options for status and priority from the resource directory (with fallback to defaults)
    _status_opts = load_status_options(RES_DIR)
    status_options = list(_status_opts.model_dump(mode='python').values())
    status_color_map = _status_opts.color_map()
    priority_options = load_priority_options(RES_DIR).model_dump(mode='python')

    # Load the scroll to top button (using reusable component)
    scroll_to_top_button()

    # Sticky view-only banner — outside pdc-container so fixed positioning works correctly
    with (
        ui
        .element('div')
        .classes('warning-banner')
        .style(
            'position: sticky; top: 0; width: 100%; z-index: 1000; '
            'border-radius: 0; margin: 0; display: flex; align-items: center; gap: 10px;'
        ) as view_only_banner
    ):
        ui.label(t('checklist.view_only_banner')).style('flex: 1').classes('text-lg font-semibold')
        ui.button(t('common.edit'), icon='edit', on_click=lambda: toggle_view_only()).props('flat dense').style(  # noqa: PLW0108
            'color: #92400e;'
        )
    view_only_banner.set_visibility(view_only)

    with ui.column().classes('pdc-container'):
        # Logo
        ui.html(
            f'<img src="/static/UTL.png" alt="{escape(t("common.logo_alt"))}" class="utl-logo">',
            sanitize=False,
        )
        # Header using the checklist metadata name field (with fallback to "Unknown Checklist" if not available)
        ui.label(f'{checklist_metadata.get("name", t("checklist.unknown_checklist"))}').classes('pdc-header')

        def _open_file_explorer(path: Path | str = '.') -> ui.button:
            """Open a folder in the system's file explorer."""
            return action_button(t('checklist.open_files_directory'), on_click=lambda: open_folder(path))  # noqa: PLW0108

        # Metadata Display using our helper function
        with ui.row().classes('w-full justify-between items-center'):
            with ui.tabs() as tabs:
                project_metadata_tab = ui.tab(t('checklist.tab_project_metadata'))
                checklist_metadata_tab = ui.tab(t('checklist.tab_checklist_metadata'))
            _open_file_explorer(dir_manager.files_dir)
        with ui.tab_panels(tabs, value=project_metadata_tab).classes('w-full'):
            with ui.tab_panel(project_metadata_tab).classes('w-full'):
                create_info_grid(
                    project_metadata,
                    [
                        ('project_number', t('checklist.project_number')),
                        ('curator_name', t('checklist.curator_name')),
                        ('curator_email', t('checklist.curator_email')),
                        ('dataset_title', t('checklist.dataset_title')),
                        ('dataset_pid', t('checklist.dataset_pid')),
                        ('dataset_id', t('checklist.dataset_id')),
                        ('dataset_url', t('checklist.dataset_url')),
                        ('dataset_path', t('checklist.dataset_path')),
                    ],
                )
            with ui.tab_panel(checklist_metadata_tab).classes('w-full'):
                if checklist_metadata:
                    created_by = checklist_metadata.get('created_by') or []
                    display_metadata = {
                        **checklist_metadata,
                        'created_by': ', '.join(created_by) if created_by else t('common.not_available'),
                        'last_updated': str(checklist_metadata.get('last_updated', t('common.not_available'))),
                    }
                    create_info_grid(
                        display_metadata,
                        [
                            ('name', t('checklist.checklist_name')),
                            ('version', t('checklist.checklist_version')),
                            ('created_by', t('checklist.checklist_created_by')),
                            ('last_updated', t('checklist.checklist_last_updated')),
                            ('status', t('checklist.checklist_status')),
                        ],
                    )
                else:
                    ui.label(t('checklist.no_checklist_metadata')).classes('pdc-additional-info')

        # # Status Legend  # (commented out for cleaner UI); can be re-enabled for other content if needed
        # with ui.element('div').classes('pdc-status-legend'):
        #     ui.label('Status Explanation').classes('text-xl font-semibold')
        #     with ui.element('div').classes('pdc-status-list'):
        #         for code, meaning in [
        #             ('P', 'Passed'),
        #             ('F', 'Follow-up'),
        #             ('TBD', 'To Be Determined'),
        #             ('NA', 'Not Applicable'),
        #         ]:
        #             with ui.element('div').classes('pdc-status-item'):
        #                 ui.label(f'{code}:').classes('pdc-status-code')
        #                 ui.label(f' {meaning}')

        # View-only toggle state and element refs (populated by render_checklist_table)
        is_view_only = {'value': view_only}
        interactive_elements: list = []
        timer_buttons: list = []

        def toggle_view_only() -> None:
            is_view_only['value'] = not is_view_only['value']
            active = is_view_only['value']
            toggle_btn.set_text(t('common.edit') if active else t('checklist.switch_to_view_only'))
            toggle_btn.props('icon=edit' if active else 'icon=lock')
            view_only_banner.set_visibility(active)
            for el in interactive_elements:
                if active:
                    el.props('readonly')
                else:
                    el.props(remove='readonly')
            for btn in timer_buttons:
                btn.set_visibility(not active)

        # Read the checklist once; the dashboard and the table both use it
        checklist_items = helpers.get_checklist_items()

        checklist_items = sorted(checklist_items, key=lambda item: numeric_id_sort_key(str(item.id)))

        # Status and time dashboard with view-only toggle
        @ui.refreshable
        def status_progress_ui(items: list) -> None:
            with ui.row().classes('w-full items-end'):
                helpers.render_status_progress(items, color_map=status_color_map)
                helpers.render_comment_input_counter(items)
                with ui.column().classes('flex-1 items-center gap-1'):
                    with ui.element('div').classes('flex items-center justify-center').style('height: 120px'):
                        ui.label(helpers.get_total_time_str(items)).classes(
                            'text-5xl font-bold text-center w-full tabular-nums'
                        )
                    ui.label(
                        t('checklist.total_time_spent', counter=helpers._get_time_spent_input_count(items))
                    ).classes('text-sm text-center')

        _btn_ref: list = []

        def _render_toggle_btn() -> None:
            _btn_ref.append(
                action_button(
                    t('common.edit') if view_only else t('checklist.switch_to_view_only'),
                    icon='edit' if view_only else 'lock',
                    on_click=toggle_view_only,
                )
            )

        with form_section(t('checklist.dashboard'), header_slot=_render_toggle_btn):
            status_progress_ui(checklist_items)

        toggle_btn = _btn_ref[0]

        # Filters Section
        with form_section(t('common.filters')), ui.row().classes('gap-4').style('align-items: flex-end;'):
            status_filter = dropdown_menu(t('checklist.filter_by_status'), status_options)
            priority_filter = dropdown_menu(t('checklist.filter_by_priority'), priority_options)
            # Clear filters button
            action_button(t('common.clear_filters'), lambda: clear_filters())  # noqa: PLW0108

        # Dicts populated by render_checklist_table for visibility-based filtering
        # item_rows: {item_id: (row_element, item)}
        # section_header_rows: {section_name: row_element}
        item_rows: dict = {}
        section_header_rows: dict = {}

        # Render all rows once — never cleared, so timers are never interrupted
        await render_checklist_table(
            db,
            checklist_items,
            check_results,
            project_number,
            status_options=status_options,
            status_color_map=status_color_map,
            helpers=helpers,
            item_rows=item_rows,
            section_header_rows=section_header_rows,
            view_only=view_only,
            interactive_elements=interactive_elements,
            timer_buttons=timer_buttons,
        )

        # Filtering is a pure visibility toggle — no re-render needed
        def apply_filters() -> None:
            status_val = status_filter.value
            priority_val = priority_filter.value
            visible_sections: set[str] = set()
            for _, (row, item) in item_rows.items():
                visible = (not status_val or (item.status or '') == status_val) and (
                    not priority_val or item.priority == priority_val
                )
                row.set_visibility(visible)
                if visible:
                    visible_sections.add(item.section)
            for section, row in section_header_rows.items():
                row.set_visibility(section in visible_sections)

        def clear_filters() -> None:
            status_filter.value = None
            priority_filter.value = None
            apply_filters()

        # Set after render — depends on item_rows/section_header_rows closures built during render
        def on_status_change() -> None:
            apply_filters()
            # refresh() without arguments would reuse the items from the first render
            status_progress_ui.refresh(helpers.get_checklist_items())

        helpers.refresh_callback = on_status_change
        status_filter.on('update:model-value', apply_filters)
        priority_filter.on('update:model-value', apply_filters)

        # Floating menu
        floating_menu(
            {
                t('checklist.menu_download_word'): lambda: NiceGUIHelper.export_word(db, dir_manager),
                t('checklist.menu_export_yaml'): lambda: NiceGUIHelper.export_yaml_button(db, dir_manager),
                t('checklist.menu_new_dataset'): helpers.confirm_new_dataset,
            },
            t('checklist.menu_actions'),
            position='bottom',
            y_offset=20,
            direction='up',
            show_on_scroll=False,
        )


async def render_checklist_table(  # noqa: PLR0913, PLR0912, PLR0915, C901, PLR0917
    db_instance: DatabaseBackend,
    checklist_items: list,
    check_results: dict[str, list[dict]],
    project_number: str,
    status_options: list,
    status_color_map: dict[str, str] | None = None,
    helpers: NiceGUIHelper | None = None,
    item_rows: dict | None = None,
    section_header_rows: dict | None = None,
    view_only: bool = False,
    interactive_elements: list | None = None,
    timer_buttons: list | None = None,
) -> None:
    """Render checklist table with exact styling.

    Args:
        db_instance: DatabaseBackend instance
        checklist_items: List of checklist items
        check_results: Check results, as DatabaseBackend.read_check_results returns them
        project_number: Project number
        status_options: List of available status option labels
        status_color_map: Optional mapping of status label → (bg_color, text_color)
        helpers: NiceGUIHelper instance (shared from page to preserve timer state)
        item_rows: Dict populated with {item_id: (row_element, item)} for visibility filtering
        section_header_rows: Dict populated with {section: row_element} for visibility filtering
        interactive_elements: List populated with references to interactive elements for view-only toggling
        timer_buttons: List populated with references to timer buttons for view-only toggling
    """
    if helpers is None:
        helpers = NiceGUIHelper(db_instance, project_number)

    # With no stored results, read_check_results returns one placeholder row without a check_id
    check_results_by_id = {
        result['check_id']: result for result in check_results['check_results'] if result.get('check_id')
    }

    with (
        ui.element('div').classes('pdc-table-container'),
        ui.element('div').classes('pdc-table-scroll'),
        ui.element('table').classes('pdc-checklist-table'),
    ):
        # Table Header
        with ui.element('thead'), ui.element('tr'):
            for header in [
                t('checklist.col_id'),
                t('checklist.col_action_item'),
                t('checklist.col_information_location'),
                t('checklist.col_priority'),
                t('checklist.col_comments'),
                t('checklist.col_status'),
                t('checklist.col_time_spent'),
            ]:
                with ui.element('th'):
                    ui.label(header)

        # Table Body
        with ui.element('tbody'):
            current_section = None
            for item in checklist_items:
                # Section header row
                if item.section != current_section:
                    current_section = item.section
                    with (
                        ui.element('tr') as section_row,
                        ui.element('td').props('colspan=7').classes('pdc-section-header'),
                    ):  # noqa: E501
                        ui.label(item.section)
                    if section_header_rows is not None:
                        section_header_rows[item.section] = section_row

                # Item row
                with ui.element('tr').props(f'data-item-id="{item.id}"') as item_row:
                    # ID
                    with ui.element('td').classes('pdc-item-id'):
                        ui.label(item.id)

                    # Action & Instructions
                    with ui.element('td').classes('details-cell'):
                        with ui.element('div').classes('pdc-action-item'):
                            ui.markdown(item.action)
                        if item.instructions:
                            with ui.element('div').classes('pdc-instructions-header'):
                                ui.markdown('--')
                                ui.markdown(f'**{t("checklist.guidance")}**')
                            ui.markdown(item.instructions).classes('pdc-instructions')

                    # Information Location
                    with (
                        ui.element('td').classes('information-location-column'),
                        ui.element('div').classes('pdc-info-location-container'),
                    ):  # noqa: E501
                        # 1. Create check type badge if applicable
                        item_check_type = getattr(item, 'check_type', None)
                        if item_check_type:
                            create_check_type_badge(item_check_type)

                        # 2. Show tool execution and results - combined section
                        automated_check_ids = getattr(item, 'automated_check_ids', [])
                        tool_explanation = getattr(item, 'tool_explanation', None)

                        # Show for Automated checks or when check IDs exist
                        if item_check_type == 'Automated' or automated_check_ids:
                            with ui.element('div').classes('pdc-tool-execution'):
                                # Collect check info
                                checks_info = []

                                if automated_check_ids:
                                    # dict.fromkeys drops repeated IDs and keeps the configured order
                                    checks_info = [
                                        check_results_by_id[check_id]
                                        for check_id in dict.fromkeys(automated_check_ids)
                                        if check_id in check_results_by_id
                                    ]

                                # Display Tool Checks header with check names
                                with ui.element('div').classes('pdc-instructions-header'):
                                    ui.markdown(f'**{t("checklist.tool_checks")}**')
                                if checks_info:
                                    check_names = [
                                        f'- {check_text(info, "name", info["check_name"])}'
                                        for info in checks_info
                                        if info.get('check_name')
                                    ]
                                    checklist = '\n'.join(check_names)
                                    ui.markdown(checklist).classes('pdc-static-curator-check-item')
                                elif tool_explanation:
                                    ui.markdown(tool_explanation).classes('pdc-static-curator-check-item')
                                else:
                                    ui.markdown(f'*{t("checklist.no_automated_checks")}*').classes(
                                        'pdc-static-curator-check-item'
                                    )

                            # 3. Render actual check results
                            if checks_info:
                                results_displayed = False
                                for result in checks_info:
                                    if result and result.get('results') and len(result['results']) > 0:
                                        with ui.element('div').classes('pdc-dynamic-check-results'):
                                            render_check_results(result)
                                        results_displayed = True

                                # Show "no applicable result" if checks exist but no results
                                if not results_displayed:
                                    with ui.element('div').classes('pdc-dynamic-check-results'):
                                        ui.markdown(f'*{t("checklist.no_applicable_results")}*')

                        # 4. Finally, show any manually entered information location
                        curator_check_item = getattr(item, 'curator_check_item', None)
                        if curator_check_item:
                            with ui.element('div').classes('pdc-instructions-header'):
                                ui.markdown(f'**{t("checklist.curator_checks")}**')
                            ui.markdown(curator_check_item).classes('pdc-static-curator-check-item')

                    # Priority
                    with ui.element('td'), ui.element('div').classes('pdc-badge-container'):
                        create_priority_badge(item.priority)

                    # Comments
                    with ui.element('td'):
                        comments_input = ui.textarea(
                            value=item.comments or '', placeholder=t('checklist.comments_placeholder')
                        ).classes('pdc-comments-input')
                        comments_input.props(f'aria-label="{t("checklist.comments_aria", item_id=item.id)}"')
                        if view_only:
                            comments_input.props('readonly')
                        comments_input.on(
                            'change',
                            lambda e, iid=item.id: helpers.handle_comments_change(iid, e.sender.value),
                        )

                    # Status
                    with ui.element('td'):
                        status_el = create_status_select(
                            item.id,
                            status_options=status_options,
                            current_value=item.status or None,
                            on_change=lambda e, iid=item.id, it=item: [
                                setattr(it, 'status', e.value),
                                helpers.handle_status_change(iid, e.value),
                            ],
                            color_map=status_color_map,
                        )
                        if view_only:
                            status_el.props('readonly')

                    # Time Spent with Timer
                    with (
                        ui.element('td'),
                        ui.row().classes('gap-1').style('align-items: center;'),
                    ):
                        time_input = (
                            ui
                            .input(value=item.time_spent or '', placeholder=t('checklist.time_placeholder'))
                            .classes('pdc-time-input')
                            .on('change', lambda e, iid=item.id: helpers.handle_time_change(iid, e.sender.value))
                            .props(f'maxlength=5 aria-label="{t("checklist.time_aria", item_id=item.id)}"')
                            .style('flex: 1; min-width: 60px;')
                        )
                        if view_only:
                            time_input.props('readonly')

                        # Single toggle timer button — always rendered, visibility toggled
                        def create_timer_callback(item_id: str, time_inp: ui.input) -> ui.button:
                            timer_btn = (
                                ui
                                .button(icon='play_arrow', color=None)
                                .props(
                                    f'flat dense round size=sm '
                                    f'aria-label="{t("checklist.start_timer_aria", item_id=item_id)}"'
                                )
                                .style('color: #556B2F;')
                                .tooltip(t('checklist.timer_tooltip'))
                            )
                            timer_btn.on('click', lambda: helpers.toggle_timer(item_id, time_inp, timer_btn))
                            return timer_btn

                        t_btn = create_timer_callback(item.id, time_input)
                        t_btn.set_visibility(not view_only)
                        if timer_buttons is not None:
                            timer_buttons.append(t_btn)

                    if interactive_elements is not None:
                        interactive_elements.extend([status_el, comments_input, time_input])

                if item_rows is not None:
                    item_rows[item.id] = (item_row, item)


def check_text(result: dict, field: str, stored: str | None, **params: object) -> str | None:
    """Return a check's text from the catalogue (checks.<check_id>.<field>).

    Checks no longer in the catalogue (projects created by older versions) fall back to the stored text.

    Args:
        result (dict): The check result row.
        field (str): 'name', 'description' or 'found'.
        stored (str | None): The fallback text.
        **params: Values for the message's placeholders, e.g. count for 'found'.

    Returns:
        str | None: The text.
    """
    key = f'checks.{result.get("check_id")}.{field}'
    return t(key, **params) if has_message(key) else stored


def render_check_results(results: dict) -> None:
    """Render check results based on their type (list, dict, or other).

    Args:
        results (dict): The results data to render (can be list, dict, or other types).

    """
    result_row = results
    check_name = check_text(
        result_row, 'name', results.get('check_name') or results.get('check_id', t('checklist.unknown_check'))
    )
    check_description = check_text(result_row, 'description', results.get('description'))
    results = results.get('results', {})

    def found_text(count: int) -> str:
        return check_text(result_row, 'found', t('checklist.results_found', count=count), count=count)

    # Use the pdc-check-result class from nicegui_styles.py instead of inline styles
    with ui.element('div').classes('pdc-check-result'):
        # Header with check name and description
        ui.label(f'{check_name}').classes('pdc-check-result-header')
        if check_description:
            ui.label(check_description).classes('pdc-check-description')

        if isinstance(results, list):
            # Show count description
            ui.label(found_text(len(results))).classes('pdc-check-description')

            # Use pdc-check-details-list class for the numbered list
            with ui.element('ol').classes('pdc-check-details-list'):
                for item in results:
                    with ui.element('li').classes('result-item'):
                        if isinstance(item, dict):
                            # If list contains dicts, render key-value pairs
                            for k, v in item.items():
                                with ui.element('div'):
                                    ui.markdown(f'**{k}:** ')
                                    ui.label(str(v)).style('display: inline;')
                        else:
                            ui.label(str(item))

        elif isinstance(results, dict):
            # Show count description
            ui.label(found_text(len(results))).classes('pdc-check-description')

            # Use pdc-check-details-list class for the numbered list
            with ui.element('ol').classes('pdc-check-details-list'):
                for key, value in results.items():
                    with ui.element('li').classes('result-item'):
                        ui.markdown(f'**{key}:** {value}')

        else:
            # Render as plain text for other types
            ui.label(str(results)).classes('pdc-check-description')
