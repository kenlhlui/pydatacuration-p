"""Tests for the standard pop-up messages: one position, per-kind timeouts, generic errors with a reference ID."""

import re
from pathlib import Path

import pytest
from nicegui import ui

from pydatacuration.frontend import helpers
from pydatacuration.frontend import notifications
from pydatacuration.frontend.notifications import notify
from pydatacuration.frontend.notifications import notify_exception
from pydatacuration.i18n import t


SECRET_DETAIL = 'connection to /srv/private/path failed: token=abc123'
REFERENCE = re.compile(r'\b[0-9a-f]{8}\b')
KINDS = ['success', 'info', 'warning', 'error']


@pytest.fixture
def shown(monkeypatch):
    """Record what ui.notify is called with, instead of sending it to a browser."""
    calls: list[dict] = []
    monkeypatch.setattr(ui, 'notify', lambda message, **kwargs: calls.append({'message': message, **kwargs}))
    return calls


# ---------------------------------------------------------------------------
# notify
# ---------------------------------------------------------------------------


@pytest.mark.parametrize('kind', KINDS)
def test_notify_should_use_top_right_for_every_kind(shown, kind):
    notify('Saved', kind=kind)
    assert shown[0]['position'] == 'top-right'


@pytest.mark.parametrize('kind', KINDS)
def test_notify_should_always_show_close_button(shown, kind):
    notify('Saved', kind=kind)
    assert shown[0]['close_button'] is True


@pytest.mark.parametrize(
    ('kind', 'quasar_type'),
    [('success', 'positive'), ('info', 'info'), ('warning', 'warning'), ('error', 'negative')],
)
def test_notify_should_map_kind_to_quasar_type(shown, kind, quasar_type):
    notify('Saved', kind=kind)
    assert shown[0]['type'] == quasar_type


def test_notify_error_should_not_time_out(shown):
    notify('Failed', kind='error')
    assert shown[0]['timeout'] == 0


def test_notify_success_should_time_out_after_3s(shown):
    notify('Saved', kind='success')
    assert shown[0]['timeout'] == 3000


def test_notify_warning_should_time_out_after_5s(shown):
    notify('Careful', kind='warning')
    assert shown[0]['timeout'] == 5000


def test_notify_warning_should_use_white_text_on_dark_amber(shown):
    notify('Careful', kind='warning')
    assert shown[0]['textColor'] == 'white'


def test_notify_sticky_should_not_time_out(shown):
    notify('Careful', kind='warning', sticky=True)
    assert shown[0]['timeout'] == 0


# ---------------------------------------------------------------------------
# notify_exception
# ---------------------------------------------------------------------------


def test_notify_exception_should_show_generic_message_with_reference(shown):
    notify_exception(RuntimeError(SECRET_DETAIL))
    assert shown[0]['message'].startswith(t('errors.unexpected'))


def test_notify_exception_should_include_reference_id(shown):
    notify_exception(RuntimeError(SECRET_DETAIL))
    assert REFERENCE.search(shown[0]['message'])


def test_notify_exception_should_not_show_exception_text(shown):
    notify_exception(RuntimeError(SECRET_DETAIL))
    assert SECRET_DETAIL not in shown[0]['message']


def test_notify_exception_with_reference_should_not_time_out_for_warning(shown):
    notify_exception(RuntimeError(SECRET_DETAIL), kind='warning')
    assert shown[0]['timeout'] == 0


# ---------------------------------------------------------------------------
# Callers
# ---------------------------------------------------------------------------


def test_delete_project_should_raise_when_record_deletion_fails(monkeypatch, tmp_path):
    def fail(**_kwargs):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(helpers, 'get_db_type', lambda: 'postgresql')
    monkeypatch.setattr(helpers, 'get_database', fail)
    with pytest.raises(RuntimeError):
        helpers.NiceGUIHelper.delete_project('CUR-1', tmp_path)


def test_get_all_schemas_should_show_error_when_database_fails(monkeypatch, shown, tmp_path):
    def fail(**_kwargs):
        raise RuntimeError(SECRET_DETAIL)

    monkeypatch.setattr(helpers, 'get_db_type', lambda: 'postgresql')
    monkeypatch.setattr(helpers, 'get_database', fail)
    helpers.NiceGUIHelper.get_all_schemas(tmp_path)
    assert shown[0]['type'] == 'negative'


def test_no_ui_notify_outside_notifications_module():
    package_dir = Path(notifications.__file__).parents[1]
    offenders = [
        str(path.relative_to(package_dir))
        for path in package_dir.rglob('*.py')
        if path != Path(notifications.__file__) and 'ui.notify(' in path.read_text(encoding='utf-8')
    ]
    assert offenders == []
