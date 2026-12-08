"""Test the misc_checker.py module."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pydatacuration.checker.misc_checker import MiscChecker


def _ds_metadata(title: str) -> dict:
    """Return dataset metadata with this title."""
    return {
        'data': {'latestVersion': {'metadataBlocks': {'citation': {'fields': [{'typeName': 'title', 'value': title}]}}}}
    }


@pytest.fixture
def res_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make a resources directory, and work from another folder, which has no res folder.

    Returns:
        Path: The resources directory, holding spellcheck_exclusions.txt that excludes 'qwertyuiopz'.
    """
    path = tmp_path / 'resources'
    path.mkdir()
    (path / 'spellcheck_exclusions.txt').write_text('qwertyuiopz\n', encoding='utf-8')
    working_dir = tmp_path / 'working_dir'
    working_dir.mkdir()
    monkeypatch.chdir(working_dir)
    return path


def test_should_not_read_spellcheck_exclusions_before_the_check_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    # Arrange: neither the working folder nor the resources directory holds spellcheck_exclusions.txt
    monkeypatch.chdir(tmp_path)

    # Act / Assert: a checklist that doesn't select the spelling check can still build the checker
    MiscChecker(_ds_metadata('A title'), MagicMock(), MagicMock(), res_dir=tmp_path)


def test_check_spelling_should_read_spellcheck_exclusions_from_the_resources_directory(res_dir: Path):
    # Arrange
    writer = MagicMock()
    checker = MiscChecker(_ds_metadata('qwertyuiopz zxcvbnmlkj'), writer, MagicMock(), res_dir=res_dir)

    # Act
    checker.check_spelling()

    # Assert
    assert {typo['typo'] for typo in writer.write.call_args.kwargs['results']} == {'zxcvbnmlkj'}
