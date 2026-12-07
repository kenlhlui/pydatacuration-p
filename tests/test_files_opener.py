"""Test that file-open checks still catch damaged files, return the file path and release what they open (#535)."""

import shutil
from pathlib import Path

import ffmpeg
import netCDF4
import pandas as pd
import pytest
import shapefile
from odf.opendocument import OpenDocument
from odf.opendocument import OpenDocumentText
from pyreadstat import pyreadstat

from pydatacuration.checker.services.files_opener import FilesOpener


needs_ffmpeg = pytest.mark.skipif(shutil.which('ffmpeg') is None, reason='ffmpeg is not installed')

# The e2e mp3 samples, so the media tests need no optional ffmpeg encoders. The corrupted copy is the same
# size as the valid one, with about 1 KB overwritten mid-file: only decoding the frames finds the damage.
AUDIO_SAMPLES = Path(__file__).parent / 'e2e' / 'sample_data' / 'files' / 'audio'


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
def ods_file(tmp_path: Path, table: pd.DataFrame) -> Path:
    path = tmp_path / 'data.ods'
    table.to_excel(path, index=False)
    return path


@pytest.fixture
def netcdf_file(tmp_path: Path) -> Path:
    path = tmp_path / 'data.nc'
    with netCDF4.Dataset(path, 'w') as ds:
        ds.createDimension('t', 3)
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


def test_should_return_true_for_valid_ods(ods_file: Path) -> None:
    assert FilesOpener(ods_file).open_file() == (True, ods_file)


def test_should_return_false_for_truncated_ods(ods_file: Path) -> None:
    status, _ = FilesOpener(_truncated_copy(ods_file)).open_file()

    assert status is False


def test_should_return_true_for_valid_netcdf(netcdf_file: Path) -> None:
    assert FilesOpener(netcdf_file).open_file() == (True, netcdf_file)


def test_should_release_netcdf_file_after_check(netcdf_file: Path) -> None:
    FilesOpener(netcdf_file).open_file()

    # Raises an HDF error while the check still holds the file open.
    netCDF4.Dataset(netcdf_file, 'a').close()


@needs_ffmpeg
def test_should_return_true_for_valid_media_file() -> None:
    path = AUDIO_SAMPLES / 'sample_mp3_audio.mp3'

    assert FilesOpener(path).open_file() == (True, path)


@needs_ffmpeg
def test_should_return_false_for_media_file_with_corrupted_frames() -> None:
    status, _ = FilesOpener(AUDIO_SAMPLES / 'sample_mp3_audio.corrupted.mp3').open_file()

    assert status is False


def test_should_return_true_for_shapefile_without_records(tmp_path: Path) -> None:
    with shapefile.Writer(tmp_path / 'empty', shapeType=shapefile.POINT) as writer:
        writer.field('name', 'C')
    path = tmp_path / 'empty.shp'

    assert FilesOpener(path).open_file() == (True, path)


def test_should_not_check_text_document_as_spreadsheet(tmp_path: Path) -> None:
    path = tmp_path / 'document.odt'
    OpenDocumentText().save(path)

    status, _ = FilesOpener(path).open_file()

    assert status is None


def test_should_not_check_formula_document_as_spreadsheet(tmp_path: Path) -> None:
    # .odf is OpenDocument Formula (LibreOffice Math), which the spreadsheet reader would report as damaged.
    path = tmp_path / 'formula.odf'
    OpenDocument('application/vnd.oasis.opendocument.formula').save(path)

    status, _ = FilesOpener(path).open_file()

    assert status is None


@needs_ffmpeg
@pytest.mark.parametrize('suffix', ['.ts', '.mts'])
def test_should_not_check_typescript_file_as_media(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f'index{suffix}'
    path.write_text('export const answer: number = 42;\n')

    status, _ = FilesOpener(path).open_file()

    assert status is None


@needs_ffmpeg
@pytest.mark.parametrize(('suffix', 'm2ts_mode'), [('.ts', 0), ('.mts', 1)])
def test_should_return_true_for_valid_transport_stream(tmp_path: Path, suffix: str, m2ts_mode: int) -> None:
    # Remuxed without re-encoding; M2TS mode writes the 192-byte packets that cameras save as .mts.
    path = tmp_path / f'audio{suffix}'
    source = ffmpeg.input(str(AUDIO_SAMPLES / 'sample_mp3_audio.mp3'))
    source.output(str(path), c='copy', f='mpegts', mpegts_m2ts_mode=m2ts_mode).run(quiet=True)

    assert FilesOpener(path).open_file() == (True, path)
