"""Fixtures shared by the tests."""

from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest
from loguru import logger

from pydatacuration.checker.checker import Checker


@pytest.fixture
def warnings() -> Iterator[list[str]]:
    """Collect the messages logged at WARNING and above while the test runs.

    Yields:
        list[str]: The messages, in the order they were logged.
    """
    messages = []
    sink_id = logger.add(messages.append, format='{message}', level='WARNING')
    yield messages
    logger.remove(sink_id)


@pytest.fixture
def mocked_checker() -> tuple[Checker, MagicMock]:
    """Return a Checker whose sub-checkers and result writer are mocks, and the mock that records their calls.

    Returns:
        tuple: The checker, and the parent mock: its method_calls hold the calls to all of them, in order.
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
    checker.collection_alias = 'my-collection'
    return checker, recorder
