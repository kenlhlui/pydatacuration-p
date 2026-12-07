"""Test that file-open checks still catch damaged files, return the file path and release what they open (#535)."""

import shutil
import subprocess
from pathlib import Path

import netCDF4
import pandas as pd
import pytest
from pyreadstat import pyreadstat

from pydatacuration.checker.services.files_opener import FilesOpener


needs_ffmpeg = pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg is not installed')


def _truncated_copy(path: Path) -> Path:
    """Copy the first half of a file, as an interrupted download would leave it.

    Returns:
        Path: The truncated copy.
    """
    truncated = path.with_name(f'truncated_{path.name}')
    data = path.read_bytes()
    truncated.write_bytes(data[: len(data) // 2])
    return truncated


@pytest.fixture
def table() -> pd.DataFrame:
    return pd.DataFrame({'a': [float(i) for i in range(1_000)], 'b': [0.5] * 1_000})


@pytest.fixture(params=['sav', 'dta'])
def stats_file(request: pytest.FixtureRequest, tmp_path: Path, table: pd.DataFrame) -> Path:
    path = tmp_path / f'data.{request.param}'
    writer = pyreadstat.write_sav if request.param == 'sav' else pyreadstat.write_dta
    writer(table, path)
    return path


@pytest.fixture
def xlsx_file(tmp_path: Path, table: pd.DataFrame) -> Path:
    path = tmp_path / 'data.xlsx'
    table.to_excel(path, index=False)
    return path


@pytest.fixture
def netcdf_file(tmp_path: Path) -> Path:
    path = tmp_path / 'data.nc'
    with netCDF4.Dataset(path, 'w') as ds:
        ds.createDimension('t', 3)
    return path


@pytest.fixture
def webm_file(tmp_path: Path) -> Path:
    # .webm, not .mkv: '.mkv' is not in FFMEPG_FILE_EXTENSIONS, so it is never sent to ffmpeg.
    path = tmp_path / 'clip.webm'
    subprocess.run(
        [
            'ffmpeg',
            '-v',
            'error',
            '-f',
            'lavfi',
            '-i',
            'testsrc=duration=5:size=320x240:rate=30',
            '-c:v',
            'libvpx',
            path,
        ],
        check=True,
    )
    return path


@pytest.fixture
def mp3_with_zeroed_bytes(tmp_path: Path) -> Path:
    # Same size as the original, with 1 KB overwritten mid-file, like the e2e corrupted mp3 sample.
    # The container still reads cleanly, so only decoding the frames finds the damage.
    path = tmp_path / 'tone.mp3'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'sine=duration=5', path], check=True)
    data = bytearray(path.read_bytes())
    middle = len(data) // 2
    data[middle : middle + 1024] = bytes(1024)
    path.write_bytes(data)
    return path


def test_should_return_file_path_for_valid_stats_file(stats_file: Path) -> None:
    assert FilesOpener(stats_file).open_file() == (True, stats_file)


def test_should_return_false_for_truncated_stats_file(stats_file: Path) -> None:
    status, _ = FilesOpener(_truncated_copy(stats_file)).open_file()

    assert status is False


def test_should_return_true_for_valid_xlsx(xlsx_file: Path) -> None:
    assert FilesOpener(xlsx_file).open_file() == (True, xlsx_file)


def test_should_return_false_for_truncated_xlsx(xlsx_file: Path) -> None:
    status, _ = FilesOpener(_truncated_copy(xlsx_file)).open_file()

    assert status is False


def test_should_return_true_for_valid_netcdf(netcdf_file: Path) -> None:
    assert FilesOpener(netcdf_file).open_file() == (True, netcdf_file)


def test_should_release_netcdf_file_after_check(netcdf_file: Path) -> None:
    FilesOpener(netcdf_file).open_file()

    # Raises an HDF error while the check still holds the file open.
    netCDF4.Dataset(netcdf_file, 'a').close()


@needs_ffmpeg
def test_should_return_true_for_valid_media_file(webm_file: Path) -> None:
    assert FilesOpener(webm_file).open_file() == (True, webm_file)


@needs_ffmpeg
def test_should_return_false_for_truncated_media_file(webm_file: Path) -> None:
    status, _ = FilesOpener(_truncated_copy(webm_file)).open_file()

    assert status is False


@needs_ffmpeg
def test_should_return_false_for_media_file_with_corrupted_frames(mp3_with_zeroed_bytes: Path) -> None:
    status, _ = FilesOpener(mp3_with_zeroed_bytes).open_file()

    assert status is False
