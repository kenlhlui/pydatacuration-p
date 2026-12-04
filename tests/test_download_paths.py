"""Test that download paths from dataset metadata stay inside files_dir (GHSA-2f2c-5j8m-jjqc)."""

import asyncio
from pathlib import Path

import pytest

from pydatacuration.exceptions import UnsafeDownloadPathError
from pydatacuration.services.api_calls.downloads import Downloads
from pydatacuration.utils.utils import resolve_within


# '{tmp}' is replaced with the test's tmp_path so the absolute case stays inside the sandbox.
UNSAFE_PATHS = ['../escape.txt', 'sub/../../escape.txt', '{tmp}/abs_escape', '../../etc']


@pytest.fixture
def downloads(tmp_path: Path) -> Downloads:
    """Build a Downloads instance rooted in a temp directory."""
    return Downloads(
        base_url='https://dataverse.example.org',
        api_token='',
        pid='doi:10.0000/FAKE',
        main_dir=tmp_path,
        project_number='TEST-001',
    )


@pytest.mark.parametrize('rel_path', ['a.txt', 'sub/dir/a.txt', 'sub/../a.txt'])
def test_resolve_within_should_return_path_inside_base(tmp_path: Path, rel_path: str) -> None:
    """Relative paths that stay inside the base resolve to a path under it."""
    result = resolve_within(tmp_path, rel_path)

    assert result == (tmp_path / rel_path).resolve()


@pytest.mark.parametrize('rel_path', UNSAFE_PATHS)
def test_resolve_within_should_return_none_when_path_escapes(tmp_path: Path, rel_path: str) -> None:
    """Absolute paths and '..' traversal out of the base are rejected."""
    result = resolve_within(tmp_path / 'base', rel_path.format(tmp=tmp_path))

    assert result is None


def test_resolve_within_should_return_none_when_symlink_escapes(tmp_path: Path) -> None:
    """A symlink inside the base that points outside it is rejected."""
    base = tmp_path / 'base'
    base.mkdir()
    (base / 'link').symlink_to(tmp_path)

    result = resolve_within(base, 'link/escape.txt')

    assert result is None


@pytest.mark.parametrize('directory_label', UNSAFE_PATHS)
def test_make_dir_structure_should_not_create_dirs_outside_files_dir(
    downloads: Downloads, tmp_path: Path, directory_label: str
) -> None:
    """Unsafe directoryLabel values do not create directories outside files_dir."""
    label = directory_label.format(tmp=tmp_path)
    metadata = {'data': {'latestVersion': {'files': [{'directoryLabel': label}]}}}
    before = set(tmp_path.rglob('*'))

    downloads.make_dir_structure(metadata)

    created = set(tmp_path.rglob('*')) - before
    files_dir = downloads.directory_manager.files_dir.resolve()
    assert all(p.resolve().is_relative_to(files_dir) for p in created)


def test_make_dir_structure_should_create_safe_dirs(downloads: Downloads) -> None:
    """Safe directoryLabel values are still created under files_dir."""
    metadata = {'data': {'latestVersion': {'files': [{'directoryLabel': 'data/raw'}]}}}

    downloads.make_dir_structure(metadata)

    assert (downloads.directory_manager.files_dir / 'data' / 'raw').is_dir()


@pytest.mark.parametrize('file_path', UNSAFE_PATHS)
def test_get_data_file_async_should_skip_unsafe_path(
    downloads: Downloads, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, file_path: str
) -> None:
    """Unsafe file paths are skipped before any download or write happens."""
    calls: list[str] = []

    async def fake_download(url: str, file_path: Path, **_kwargs) -> None:
        calls.append(url)
        file_path.write_bytes(b'payload')

    monkeypatch.setattr(downloads.httpx_client, 'async_download_file', fake_download)

    result = asyncio.run(downloads._get_data_file_async('1', file_path.format(tmp=tmp_path)))

    assert (result, calls) == (None, [])


def test_get_data_file_async_should_write_safe_path(downloads: Downloads, monkeypatch: pytest.MonkeyPatch) -> None:
    """Safe file paths are downloaded and written under files_dir."""

    async def fake_download(url: str, file_path: Path, **_kwargs) -> None:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(b'payload')

    monkeypatch.setattr(downloads.httpx_client, 'async_download_file', fake_download)

    result = asyncio.run(downloads._get_data_file_async('1', 'sub/a.txt'))

    assert result is not None and result.read_bytes() == b'payload'


def _ds_metadata(directory_label: str | None, filename: str) -> dict:
    """Build minimal dataset metadata with one file."""
    file_meta = {'directoryLabel': directory_label, 'dataFile': {'id': 1, 'filename': filename, 'md5': 'x'}}
    return {'data': {'latestVersion': {'files': [file_meta]}}}


def _stub_network(downloads: Downloads, monkeypatch: pytest.MonkeyPatch, ds_metadata: dict) -> list[str]:
    """Stub the metadata and file requests; return the list that records file request URLs."""
    calls: list[str] = []

    async def fake_download(url: str, file_path: Path, **_kwargs) -> None:
        calls.append(url)
        file_path.write_bytes(b'payload')

    monkeypatch.setattr(downloads.dv_api_calls, 'get_ds_metadata', lambda _pid: ds_metadata)
    monkeypatch.setattr(downloads.httpx_client, 'async_download_file', fake_download)
    return calls


@pytest.mark.parametrize(
    ('directory_label', 'filename'),
    [
        ('../outside', 'a.txt'),
        ('{tmp}/abs_dir', 'a.txt'),
        (None, '../a.txt'),
        (None, '{tmp}/abs_file.txt'),
        ('../x', '../files/a.txt'),  # the directory escapes even though the file path lands back inside
    ],
)
def test_downloader_should_raise_before_any_download_when_path_is_unsafe(
    downloads: Downloads, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, directory_label: str | None, filename: str
) -> None:
    """Unsafe paths in the metadata stop the download before any file is requested."""
    label = directory_label.format(tmp=tmp_path) if directory_label else None
    calls = _stub_network(downloads, monkeypatch, _ds_metadata(label, filename.format(tmp=tmp_path)))

    with pytest.raises(UnsafeDownloadPathError):
        asyncio.run(downloads.downloader())

    assert calls == []


def test_downloader_should_download_when_paths_are_safe(downloads: Downloads, monkeypatch: pytest.MonkeyPatch) -> None:
    """Safe metadata is downloaded as before."""
    _stub_network(downloads, monkeypatch, _ds_metadata('data/raw', 'a.txt'))

    asyncio.run(downloads.downloader())

    assert (downloads.directory_manager.files_dir / 'data' / 'raw' / 'a.txt').read_bytes() == b'payload'
