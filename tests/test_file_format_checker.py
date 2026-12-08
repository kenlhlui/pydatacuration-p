"""Test the file_format_checker.py module."""

from pathlib import Path
from unittest.mock import MagicMock
from unittest.mock import call

from pydatacuration.checker.file_format_checker import FileFormatChecker


def _ds_metadata(*file_names: str) -> dict:
    """Return dataset metadata listing files with these names, at the top of the dataset."""
    return {'data': {'latestVersion': {'files': [{'dataFile': {'filename': name}} for name in file_names]}}}


def test_should_not_read_common_file_formats_before_the_check_runs(tmp_path: Path) -> None:
    # Arrange: a configuration without file_formats, which the check can't read
    (tmp_path / 'common_file_formats.yaml').write_text('{}', encoding='utf-8')

    # Act / Assert: a checklist that doesn't select the check can still build the checker
    FileFormatChecker(_ds_metadata('data.xyz'), tmp_path, MagicMock(), MagicMock(files_dir=tmp_path))


def test_check_common_file_format_should_flag_formats_missing_from_common_file_formats(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / 'common_file_formats.yaml').write_text('file_formats:\n  tabular:\n    - .csv\n', encoding='utf-8')
    writer = MagicMock()
    checker = FileFormatChecker(_ds_metadata('table.csv', 'data.xyz'), tmp_path, writer, MagicMock(files_dir=tmp_path))

    # Act
    checker.check_common_file_format()

    # Assert
    assert writer.write.call_args_list == [call(check_id='uncommon_file_formats', results=['data.xyz'])]
