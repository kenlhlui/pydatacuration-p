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


def test_should_not_read_spellcheck_exclusions_before_the_check_runs(tmp_path: Path, warnings: list[str]):
    # Arrange: the resources directory has no spellcheck_exclusions.txt, which check_spelling warns about

    # Act
    MiscChecker(_ds_metadata('A title'), MagicMock(), MagicMock(), res_dir=tmp_path)

    # Assert
    assert warnings == []


def test_check_spelling_should_read_spellcheck_exclusions_from_the_resources_directory(res_dir: Path):
    # Arrange
    writer = MagicMock()
    checker = MiscChecker(_ds_metadata('qwertyuiopz zxcvbnmlkj'), writer, MagicMock(), res_dir=res_dir)

    # Act
    checker.check_spelling()

    # Assert
    assert {typo['typo'] for typo in writer.write.call_args.kwargs['results']} == {'zxcvbnmlkj'}


def test_check_spelling_should_flag_typos_when_there_is_no_exclusions_file(tmp_path: Path):
    # Arrange: the resources directory has no spellcheck_exclusions.txt
    writer = MagicMock()
    checker = MiscChecker(_ds_metadata('qwertyuiopz'), writer, MagicMock(), res_dir=tmp_path)

    # Act
    checker.check_spelling()

    # Assert
    assert {typo['typo'] for typo in writer.write.call_args.kwargs['results']} == {'qwertyuiopz'}


def test_check_spelling_should_warn_when_there_is_no_exclusions_file(tmp_path: Path, warnings: list[str]):
    # Arrange
    checker = MiscChecker(_ds_metadata('A title'), MagicMock(), MagicMock(), res_dir=tmp_path)

    # Act
    checker.check_spelling()

    # Assert
    assert any('spellcheck_exclusions.txt' in message for message in warnings)
