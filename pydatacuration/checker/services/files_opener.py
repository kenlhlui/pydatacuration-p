"""Open different file types."""

import csv
from pathlib import Path

import ffmpeg
import netCDF4 as nc
import pandas as pd
import pypdf
import pyreadr
import shapefile
from loguru import logger
from PIL import Image
from pyreadstat import pyreadstat

from pydatacuration.utils.ffmepg_file_formats import FFmpegFileFormats


IMAGE_FILE_EXTENSIONS = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.tiff', '.tif']
NETCDF_FILE_EXTENSIONS = ['.nc']
# TEXT_FILE_EXTENSIONS = ['.txt', '.csv', '.tsv']  # Placeholder for text file extensions
SAV_FILE_EXTENSIONS = ['.sav']  # Placeholder for SPSS file extensions
CSV_FILE_EXTENSIONS = ['.csv']  # Placeholder for CSV file extensions
TSV_FILE_EXTENSIONS = ['.tsv']  # Placeholder for TSV file extensions
DTA_FILE_EXTENSIONS = ['.dta']  # Placeholder for Stata file extensions
RDATA_FILE_EXTENSIONS = ['.rdata', '.rds']  # Placeholder for R file extensions
FFMEPG_FILE_EXTENSIONS = FFmpegFileFormats().get_ffmpeg_formats()
SHAPE_FILE_EXTENSIONS = ['.shp', '.shx', '.dbf', '.prj', '.sbn', '.sbx', '.cpg']
SPREADSHEET_FILE_EXTENSIONS = ['.xls', '.xlsx', '.xlsm', '.xlsb', '.ods']
PDF_FILE_EXTENSIONS = ['.pdf']


def _read_image(path: Path) -> None:
    with Image.open(path):
        pass


def _read_netcdf(path: Path) -> None:
    with nc.Dataset(path, 'r'):
        pass


def _read_delimited(path: Path, delimiter: str) -> None:
    with path.open('r') as f:
        for _row in csv.reader(f, delimiter=delimiter):
            pass


def _read_media(path: Path) -> None:
    _, stderr = ffmpeg.input(path).output('null', f='null').global_args('-v', 'error').run(capture_stderr=True)
    if stderr:
        raise ValueError(stderr.decode(errors='replace'))


def _is_transport_stream(path: Path) -> bool:
    # MPEG-TS packets start with the sync byte 0x47 and are 188 bytes long, or 192 with a 4-byte prefix in the M2TS
    # files that cameras save as .mts.
    with path.open('rb') as f:
        head = f.read(200)
    return head[0:1] == head[188:189] == b'\x47' or head[4:5] == head[196:197] == b'\x47'


def _read_shapefile(path: Path) -> None:
    with shapefile.Reader(path):
        pass


def _read_spreadsheet(path: Path) -> None:
    # nrows only limits parsing for openpyxl (.xlsx); the default ODS reader still loads the whole workbook.
    engine = 'calamine' if path.suffix.lower() == '.ods' else None
    pd.read_excel(path, nrows=1, engine=engine)


# A reader raises if the file cannot be opened. Later entries win: '.gif' and '.nc' are also ffmpeg format names.
# usecols=[] still parses every row, so a truncated SAV or DTA file fails, but keeps no values.
READERS = {
    **dict.fromkeys(FFMEPG_FILE_EXTENSIONS, _read_media),
    **dict.fromkeys(IMAGE_FILE_EXTENSIONS, _read_image),
    **dict.fromkeys(NETCDF_FILE_EXTENSIONS, _read_netcdf),
    **dict.fromkeys(SAV_FILE_EXTENSIONS, lambda p: pyreadstat.read_sav(p, usecols=[])),
    **dict.fromkeys(CSV_FILE_EXTENSIONS, lambda p: _read_delimited(p, ',')),
    **dict.fromkeys(TSV_FILE_EXTENSIONS, lambda p: _read_delimited(p, '\t')),
    **dict.fromkeys(DTA_FILE_EXTENSIONS, lambda p: pyreadstat.read_dta(p, usecols=[])),
    **dict.fromkeys(RDATA_FILE_EXTENSIONS, pyreadr.read_r),
    **dict.fromkeys(SHAPE_FILE_EXTENSIONS, _read_shapefile),
    **dict.fromkeys(SPREADSHEET_FILE_EXTENSIONS, _read_spreadsheet),
    **dict.fromkeys(PDF_FILE_EXTENSIONS, lambda p: pypdf.PdfReader(p, strict=True)),
}


class FilesOpener:
    """Open different file types.

    Note: if the file can be correctly opened, return a tuple of (True, file_path). Otherwise, return (False, file_path).

    """

    def __init__(self, file: str | Path) -> None:
        """Initialize the FilesOpener class.

        Args:
            file (str | Path): The file path to open.
        """
        self.file = file

    def open_file(self) -> tuple[bool | None, str | Path]:
        """Open a file and check whether it can be correctly opened by Python.

        Returns:
            tuple: (True, file) if it opens, (False, file) if not, and (None, file) if it is missing or unsupported.
        """
        path = Path(self.file)
        suffix = path.suffix.lower()
        read = READERS.get(suffix)
        if read is None or not path.is_file():
            return None, self.file
        try:
            # TypeScript source files share these suffixes with MPEG transport streams.
            if suffix in {'.ts', '.mts'} and not _is_transport_stream(path):
                return None, self.file
            read(path)
        except Exception as e:  # Any failure means the file cannot be opened.
            logger.error(f'Error reading {path.name}: {e}')
            return False, self.file
        return True, self.file
