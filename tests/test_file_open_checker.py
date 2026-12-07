"""Test that FileOpenChecker opens the files it extracts from archives."""

import random
import tarfile
import zipfile
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import py7zr
import pytest
from PIL import Image

from pydatacuration.checker.file_open_checker import FileOpenChecker


def _png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new('RGB', (1, 1)).save(buffer, format='PNG')
    return buffer.getvalue()


def _check(files_dir: Path, file_names: list[str]) -> dict[str, list[str]]:
    ds_metadata = {'data': {'latestVersion': {'files': [{'dataFile': {'filename': name}} for name in file_names]}}}
    writer = MagicMock()

    FileOpenChecker(
        ds_metadata, check_zip=True, check_result_writer=writer, directory_manager=MagicMock(files_dir=files_dir)
    ).check_file_open()

    return {c.kwargs['check_id']: c.kwargs['results'] for c in writer.write.call_args_list}


def _write_truncated_archive(path: Path) -> None:
    """Write an archive holding one file, then cut it in half as an interrupted download would."""
    data = random.Random(0).randbytes(100_000)
    if path.suffix == '.zip':
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('data.bin', data)
    elif path.suffix == '.gz':
        with tarfile.open(path, 'w:gz') as archive:
            member = tarfile.TarInfo('data.bin')
            member.size = len(data)
            archive.addfile(member, BytesIO(data))
    else:
        with py7zr.SevenZipFile(path, 'w') as archive:
            archive.writestr(data, 'data.bin')
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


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

    return _check(files_dir, ['images.zip'])


def test_should_open_valid_file_extracted_from_zip(results: dict[str, list[str]]) -> None:
    assert 'valid.png' not in results['unsupported_files']


def test_should_flag_broken_file_extracted_from_zip(results: dict[str, list[str]]) -> None:
    assert 'broken.png' in results['file_openability']


@pytest.mark.parametrize('name', ['data.zip', 'data.tar.gz', 'data.7z'])
def test_should_flag_truncated_archive_as_unopenable(tmp_path: Path, name: str) -> None:
    _write_truncated_archive(tmp_path / name)

    results = _check(tmp_path, [name])

    assert name in results['file_openability']
