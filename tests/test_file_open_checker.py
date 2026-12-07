"""Test that FileOpenChecker opens the files it extracts from archives."""

import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

from pydatacuration.checker.file_open_checker import FileOpenChecker


def _png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new('RGB', (1, 1)).save(buffer, format='PNG')
    return buffer.getvalue()


@pytest.fixture
def results(tmp_path: Path) -> dict[str, list[str]]:
    """Check a dataset holding one zip file, with a valid and a broken PNG inside.

    Returns:
        dict[str, list[str]]: The results of each check, by check id.
    """
    files_dir = tmp_path / 'files'
    files_dir.mkdir()
    with zipfile.ZipFile(files_dir / 'images.zip', 'w') as archive:
        archive.writestr('valid.png', _png_bytes())
        archive.writestr('broken.png', b'not a png')
    ds_metadata = {'data': {'latestVersion': {'files': [{'dataFile': {'filename': 'images.zip'}}]}}}
    writer = MagicMock()

    FileOpenChecker(
        ds_metadata, check_zip=True, check_result_writer=writer, directory_manager=MagicMock(files_dir=files_dir)
    ).check_file_open()

    return {c.kwargs['check_id']: c.kwargs['results'] for c in writer.write.call_args_list}


def test_should_open_valid_file_extracted_from_zip(results: dict[str, list[str]]) -> None:
    assert 'valid.png' not in results['unsupported_files']


def test_should_flag_broken_file_extracted_from_zip(results: dict[str, list[str]]) -> None:
    assert 'broken.png' in results['file_openability']
