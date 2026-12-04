"""Tests for how a dataset download reports failed files and cleans up after itself (#534)."""

import asyncio
import threading
from pathlib import Path

import pytest
from loguru import logger

from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.backend.services import curation
from pydatacuration.services.api_calls.downloads import Downloads


EMPTY_DS_METADATA = {'data': {'latestVersion': {'files': []}}}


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


@pytest.fixture
def one_file_fails(downloads: Downloads, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """Make the download of file 2 raise; return a two-file list for save_files_async."""

    async def fake_get(file_id: str, file_path: str) -> Path:
        if file_id == '2':
            msg = 'boom'
            raise RuntimeError(msg)
        return Path(file_path)

    monkeypatch.setattr(downloads, '_get_data_file_async', fake_get)
    return [('1', 'a.txt'), ('2', 'b.txt')]


@pytest.fixture
def closed(downloads: Downloads, monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Record each call to the HTTP client's aclose()."""
    calls: list[bool] = []

    async def fake_aclose() -> None:
        calls.append(True)

    monkeypatch.setattr(downloads.httpx_client, 'aclose', fake_aclose)
    return calls


# save_files_async


def test_save_files_async_should_return_only_downloaded_paths_when_a_download_raises(
    downloads: Downloads, one_file_fails: list[tuple[str, str]]
) -> None:
    result = asyncio.run(downloads.save_files_async(one_file_fails))

    assert result == [Path('a.txt')]


def test_save_files_async_should_log_failed_files(downloads: Downloads, one_file_fails: list[tuple[str, str]]) -> None:
    errors: list[str] = []
    sink_id = logger.add(errors.append, level='ERROR')

    try:
        asyncio.run(downloads.save_files_async(one_file_fails))
    finally:
        logger.remove(sink_id)

    assert any('b.txt' in message for message in errors)


# downloader


def test_downloader_should_close_async_client(
    downloads: Downloads, closed: list[bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(downloads.dv_api_calls, 'get_ds_metadata', lambda _pid: EMPTY_DS_METADATA)

    asyncio.run(downloads.downloader())

    assert closed == [True]


def test_downloader_should_close_async_client_when_download_fails(
    downloads: Downloads, closed: list[bool], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_pid: str) -> dict:
        msg = 'metadata request failed'
        raise RuntimeError(msg)

    monkeypatch.setattr(downloads.dv_api_calls, 'get_ds_metadata', fail)

    with pytest.raises(RuntimeError):
        asyncio.run(downloads.downloader())

    assert closed == [True]


# fetch_curation


def test_fetch_curation_should_verify_files_off_the_event_loop_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    verify_threads: list[threading.Thread] = []

    class FakeDownloads:
        async def downloader(self) -> dict:
            return EMPTY_DS_METADATA

    class FakeVerify:
        def __init__(self, **_kwargs) -> None:
            pass

        def verify(self) -> list:
            verify_threads.append(threading.current_thread())
            return []

    monkeypatch.setattr(curation, 'get_database', lambda **_kwargs: None)
    monkeypatch.setattr(curation.Downloads, 'from_setup_form', lambda _body, _main_dir: FakeDownloads())
    monkeypatch.setattr(curation, 'VerifyDownloadFiles', FakeVerify)
    form = SetupForm(pid='doi:10.0000/FAKE', project_number='CUR-1')

    asyncio.run(curation.fetch_curation(form, tmp_path))

    assert [thread is threading.main_thread() for thread in verify_threads] == [False]
