from __future__ import annotations

import contextlib
import io
import tarfile
import zipfile
from pathlib import Path

import pytest

from pydatacuration.utils.unzip import Unzipper


@pytest.mark.parametrize(
    ('zip_file_name'),
    [
        ('zip_file.zip'),
    ],
)
def test_main_unzips_and_returns_extracted_paths(tmp_path: Path, zip_file_name: str) -> None:
    """main extracts a zip and returns paths to extracted files.

    Args:
        tmp_path (Path): Temporary directory provided by pytest.

    Returns:
        None: This test does not return anything.

    """
    zip_path = tmp_path / zip_file_name
    out_dir = tmp_path / 'out'

    with zipfile.ZipFile(zip_path, 'w') as zf:
        zf.writestr('a.txt', 'hello')
        zf.writestr('nested/b.txt', 'world')

    unzipper = Unzipper(zip_path, out_dir)

    extracted = unzipper.main()

    assert (out_dir / 'a.txt').exists()
    assert (out_dir / 'nested' / 'b.txt').exists()
    assert sorted(extracted) == [Path('a.txt'), Path('nested/b.txt')]


@pytest.mark.parametrize(
    ('name', 'mode'), [('evil.tar', 'w'), ('evil.tar.gz', 'w:gz'), ('evil.tar.bz2', 'w:bz2'), ('evil.tar.xz', 'w:xz')]
)
def test_should_not_extract_tar_member_outside_output_dir(tmp_path: Path, name: str, mode: str) -> None:
    """An archive cannot write files outside the folder it is extracted into."""
    archive = tmp_path / name
    with tarfile.open(archive, mode) as tar:
        member = tarfile.TarInfo('../escaped.txt')
        member.size = 1
        tar.addfile(member, io.BytesIO(b'x'))

    with contextlib.suppress(tarfile.TarError):
        Unzipper(archive, tmp_path / 'out').main()

    assert not (tmp_path / 'escaped.txt').exists()
