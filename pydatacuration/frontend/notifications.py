"""The standard pop-up messages: notifications and confirm dialogs.

All pop-ups go through this module so they look and behave the same on every page.
"""

import inspect
from collections.abc import Callable
from typing import Any
from typing import Literal

from nicegui import ui

from pydatacuration.exceptions import describe_error
from pydatacuration.frontend.reusable_elements import action_button
from pydatacuration.i18n import t


Kind = Literal['success', 'info', 'warning', 'error']

POSITION = 'top-right'
_STYLE: dict[str, dict[str, Any]] = {
    'success': {'type': 'positive', 'timeout': 3000},
    'info': {'type': 'info', 'timeout': 3000},
    'warning': {'type': 'warning', 'timeout': 5000, 'textColor': 'white'},  # Quasar defaults to dark text
    'error': {'type': 'negative', 'timeout': 0},  # stays until closed
}


def notify(message: str, *, kind: Kind = 'info', sticky: bool = False) -> None:
    """Show a notification.

    Args:
        message (str): The text to show.
        kind (Kind): success, info, warning or error; sets the colour and how long it stays.
        sticky (bool): Keep it until the user closes it, whatever the kind.
    """
    style = {**_STYLE[kind], **({'timeout': 0} if sticky else {})}
    ui.notify(message, position=POSITION, close_button=True, multi_line=True, **style)


def notify_exception(exc: BaseException, *, kind: Kind = 'error') -> None:
    """Log an error under a reference ID and show the generic message; it stays so the ID can be reported.

    Args:
        exc (BaseException): The error.
        kind (Kind): The kind of notification, e.g. warning for an expected error.
    """
    notify(describe_error(exc), kind=kind, sticky=True)


def notify_unhandled_errors() -> None:
    """Show an error notification for any exception in this page's event handlers. Call at the top of each page."""
    ui.on_exception(notify_exception)


def confirm_dialog(
    title: str,
    on_confirm: Callable[[], Any],
    *,
    confirm_label: str | None = None,
    warning: str | None = None,
) -> None:
    """Open a dialog asking the user to confirm an action.

    Args:
        title (str): The question to ask.
        on_confirm (Callable[[], Any]): Run after the dialog closes, if the user confirms. May be async.
        confirm_label (str | None): Text of the confirm button; defaults to Continue.
        warning (str | None): Optional warning shown under the title.
    """

    async def handle_confirm() -> None:
        dialog.close()
        result = on_confirm()
        if inspect.isawaitable(result):
            await result

    with ui.dialog() as dialog, ui.card().style('min-width: min(400px, 90vw);'):
        ui.label(title).classes('text-xl font-semibold')
        if warning:
            ui.label(warning).classes('text-red-600')
        with ui.row().classes('w-full justify-end gap-2').style('margin-top: 20px;'):
            action_button(confirm_label or t('common.continue'), on_click=handle_confirm, color='red')
            action_button(t('common.cancel'), on_click=dialog.close)
    dialog.open()
