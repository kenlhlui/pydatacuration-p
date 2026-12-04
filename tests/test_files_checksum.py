"""Tests that file checksums are computed without reading whole files into memory (#534)."""

import hashlib
import tracemalloc
from pathlib import Path

from pydatacuration.utils.files_checksum import FilesChecksum


MIB = 1024 * 1024


def test_get_md5_should_match_md5_of_file_contents(tmp_path: Path) -> None:
    data = bytes(range(256)) * 9000
    file_path = tmp_path / 'data.bin'
    file_path.write_bytes(data)

    assert FilesChecksum._get_md5(file_path) == hashlib.md5(data, usedforsecurity=False).hexdigest()


def test_get_md5_should_not_read_whole_file_into_memory(tmp_path: Path) -> None:
    file_path = tmp_path / 'big.bin'
    file_path.write_bytes(bytes(32 * MIB))
    tracemalloc.start()

    try:
        FilesChecksum._get_md5(file_path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 8 * MIB
