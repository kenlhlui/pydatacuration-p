"""Test that FileOpenChecker opens the files it extracts from archives, and reports damaged archives."""

import errno
import os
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
from pydatacuration.checker.services.files_opener import FilesOpener


BROKEN_PNG = b'not a png'

# The results check_file_open writes
FILE_OPEN_CHECK_IDS = ('file_openability', 'unsupported_files')


def _png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new('RGB', (1, 1)).save(buffer, format='PNG')
    return buffer.getvalue()


def _write_zip(path: Path, members: dict[str, bytes]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, 'w') as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def _write_tar(path: Path, mode: str, members: dict[str, bytes]) -> None:
    with tarfile.open(path, mode) as archive:
        for name, data in members.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, BytesIO(data))


def _check(
    files_dir: Path, rel_paths: list[str], check_ids: frozenset[str] = frozenset(FILE_OPEN_CHECK_IDS)
) -> tuple[dict[str, list[str]], dict[str, bool | None]]:
    """Run the check on dataset files, given by their paths relative to files_dir, writing the results of check_ids.

    Returns:
        tuple: The results of each check, by check id, and the status of each file the checker opened, by file name.
    """
    files = [
        {'dataFile': {'filename': Path(p).name}, 'directoryLabel': str(Path(p).parent) if '/' in p else ''}
        for p in rel_paths
    ]
    writer = MagicMock()
    opened = {}

    class RecordingOpener(FilesOpener):
        def open_file(self) -> tuple[bool | None, str | Path]:
            status, file = super().open_file()
            opened[Path(file).name] = status
            return status, file

    checker = FileOpenChecker(
        {'data': {'latestVersion': {'files': files}}},
        check_zip=True,
        check_result_writer=writer,
        directory_manager=MagicMock(files_dir=files_dir, extracted_files_dir=files_dir.parent / 'extracted_files'),
    )
    checker.files_opener = RecordingOpener
    checker.check_file_open(check_ids=check_ids)

    return {c.kwargs['check_id']: c.kwargs['results'] for c in writer.write.call_args_list}, opened


@pytest.mark.parametrize('check_id', FILE_OPEN_CHECK_IDS)
def test_should_write_only_the_selected_result(files_dir: Path, check_id: str) -> None:
    # Arrange
    (files_dir / 'broken.png').write_bytes(BROKEN_PNG)
    (files_dir / 'data.est').write_bytes(b'unsupported')

    # Act
    results, _ = _check(files_dir, ['broken.png', 'data.est'], check_ids=frozenset({check_id}))

    # Assert
    assert set(results) == {check_id}


def _write_truncated_archive(path: Path) -> None:
    """Write an archive holding one file, then cut it in half as an interrupted download would."""
    data = random.Random(0).randbytes(100_000)
    if path.suffix == '.zip':
        _write_zip(path, {'data.bin': data})
    elif path.suffix == '.gz':
        _write_tar(path, 'w:gz', {'data.bin': data})
    else:
        with py7zr.SevenZipFile(path, 'w') as archive:
            archive.writestr(data, 'data.bin')
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])


def _contents(folder: Path) -> dict[Path, bytes]:
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob('*') if path.is_file()}


@pytest.fixture
def files_dir(tmp_path: Path) -> Path:
    """Make the folder that holds a project's downloaded files.

    Returns:
        Path: The folder, empty.
    """
    path = tmp_path / 'files'
    path.mkdir()
    return path


@pytest.fixture
def zip_check(files_dir: Path) -> tuple[dict[str, list[str]], dict[str, bool | None]]:
    """Check a dataset holding one zip file, with a valid and a broken PNG inside.

    Returns:
        tuple: What _check returns.
    """
    _write_zip(files_dir / 'images.zip', {'valid.png': _png_bytes(), 'broken.png': BROKEN_PNG})

    return _check(files_dir, ['images.zip'])


def test_should_open_valid_file_extracted_from_zip(zip_check: tuple) -> None:
    _, opened = zip_check

    assert opened['valid.png'] is True


def test_should_flag_broken_file_extracted_from_zip(zip_check: tuple) -> None:
    results, _ = zip_check

    assert 'images.zip/broken.png' in results['file_openability']


def test_should_not_let_archives_with_the_same_name_overwrite_each_other(files_dir: Path) -> None:
    _write_zip(files_dir / 'one' / 'images.zip', {'figure.png': BROKEN_PNG})
    _write_zip(files_dir / 'two' / 'images.zip', {'figure.png': _png_bytes()})

    results, _ = _check(files_dir, ['one/images.zip', 'two/images.zip'])

    assert 'one/images.zip/figure.png' in results['file_openability']


@pytest.mark.parametrize(
    ('name', 'mode'), [('data.tgz', 'w:gz'), ('data.tbz2', 'w:bz2'), ('data.txz', 'w:xz'), ('DATA.TAR.GZ', 'w:gz')]
)
def test_should_check_files_in_every_tar_archive_name(files_dir: Path, name: str, mode: str) -> None:
    _write_tar(files_dir / name, mode, {'broken.png': BROKEN_PNG})

    results, _ = _check(files_dir, [name])

    assert f'{name}/broken.png' in results['file_openability']


def test_should_check_files_in_zip_with_upper_case_suffix(files_dir: Path) -> None:
    _write_zip(files_dir / 'IMAGES.ZIP', {'broken.png': BROKEN_PNG})

    results, _ = _check(files_dir, ['IMAGES.ZIP'])

    assert 'IMAGES.ZIP/broken.png' in results['file_openability']


@pytest.mark.parametrize('name', ['data.zip', 'data.tar.gz', 'data.7z'])
def test_should_flag_truncated_archive_as_unopenable(files_dir: Path, name: str) -> None:
    _write_truncated_archive(files_dir / name)

    results, _ = _check(files_dir, [name])

    assert name in results['file_openability']


@pytest.mark.parametrize(
    ('name', 'mode'), [('data.tar.gz', 'w:gz'), ('data.tar.bz2', 'w:bz2'), ('data.tar.xz', 'w:xz')]
)
def test_should_flag_compressed_tar_without_end_of_stream_as_unopenable(files_dir: Path, name: str, mode: str) -> None:
    path = files_dir / name
    _write_tar(path, mode, {'figure.png': _png_bytes()})
    # The last bytes hold the compressed stream's checksum and end marker.
    path.write_bytes(path.read_bytes()[:-8])

    results, _ = _check(files_dir, [name])

    assert name in results['file_openability']


def test_should_flag_compressed_file_with_bad_data_as_unopenable(files_dir: Path) -> None:
    # bz2 reports bad data as an OSError without an errno.
    (files_dir / 'data.csv.bz2').write_bytes(b'BZh9' + bytes(100))

    results, _ = _check(files_dir, ['data.csv.bz2'])

    assert 'data.csv.bz2' in results['file_openability']


@pytest.mark.parametrize('code', [errno.ENOSPC, errno.EACCES])
def test_should_fail_the_check_when_extracted_files_cannot_be_written(
    files_dir: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    _write_zip(files_dir / 'images.zip', {'figure.png': _png_bytes()})

    def fail(*_args: object, **_kwargs: object) -> None:
        # The error names the file being created, which is not yet on disk.
        raise OSError(code, os.strerror(code), str(files_dir.parent / 'extracted_files' / 'images.zip' / 'figure.png'))

    monkeypatch.setattr(zipfile.ZipFile, 'extractall', fail)

    with pytest.raises(OSError, match=os.strerror(code)):
        _check(files_dir, ['images.zip'])


@pytest.mark.parametrize(
    'members',
    [
        {'figure': b'x', 'figure/data.csv': b'y'},
        {'figure/data.csv': b'y', 'figure': b'x'},
        {'n' * 300 + '.csv': b'x'},
    ],
    ids=['file-then-folder-of-the-same-name', 'folder-then-file-of-the-same-name', 'name-too-long'],
)
def test_should_flag_archive_whose_member_paths_cannot_be_extracted(files_dir: Path, members: dict[str, bytes]) -> None:
    _write_zip(files_dir / 'data.zip', members)

    results, _ = _check(files_dir, ['data.zip'])

    assert 'data.zip' in results['file_openability']


def test_should_not_write_into_the_downloaded_files_folder(files_dir: Path) -> None:
    _write_zip(files_dir / 'images.zip', {'figure.png': _png_bytes()})
    # A dataset file can sit anywhere in files_dir, such as where extracted files used to go.
    downloaded = files_dir / '__UNZIPED_FILES__' / 'images.zip' / 'figure.png'
    downloaded.parent.mkdir(parents=True)
    downloaded.write_bytes(BROKEN_PNG)
    before = _contents(files_dir)

    _check(files_dir, ['images.zip', '__UNZIPED_FILES__/images.zip/figure.png'])

    assert _contents(files_dir) == before


def test_should_flag_zip_with_file_named_like_a_folder_on_windows(
    files_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Where Linux raises IsADirectoryError for writing a file over a folder, Windows raises PermissionError.
    extractall = zipfile.ZipFile.extractall

    def extractall_as_on_windows(self: zipfile.ZipFile, *args: object, **kwargs: object) -> None:
        try:
            extractall(self, *args, **kwargs)
        except IsADirectoryError as e:
            raise PermissionError(errno.EACCES, 'Permission denied', e.filename) from e

    monkeypatch.setattr(zipfile.ZipFile, 'extractall', extractall_as_on_windows)
    _write_zip(files_dir / 'data.zip', {'figure/data.csv': b'y', 'figure': b'x'})

    results, _ = _check(files_dir, ['data.zip'])

    assert 'data.zip' in results['file_openability']
