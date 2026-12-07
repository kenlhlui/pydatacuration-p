"""Test that an archive cannot write files outside the folder it is extracted into."""

import contextlib
import io
import tarfile
from pathlib import Path

import pytest

from pydatacuration.utils.unzip import Unzipper


@pytest.mark.parametrize(
    ('name', 'mode'), [('evil.tar', 'w'), ('evil.tar.gz', 'w:gz'), ('evil.tar.bz2', 'w:bz2'), ('evil.tar.xz', 'w:xz')]
)
def test_should_not_extract_tar_member_outside_output_dir(tmp_path: Path, name: str, mode: str) -> None:
    archive = tmp_path / name
    with tarfile.open(archive, mode) as tar:
        member = tarfile.TarInfo('../escaped.txt')
        member.size = 1
        tar.addfile(member, io.BytesIO(b'x'))

    with contextlib.suppress(tarfile.TarError):
        Unzipper(archive, tmp_path / 'out').main()

    assert not (tmp_path / 'escaped.txt').exists()
