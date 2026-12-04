"""Tests for HTTPXClient: streaming downloads to disk and which failures get retried (#534)."""

import asyncio
import tracemalloc
from collections.abc import AsyncIterator
from collections.abc import Callable
from pathlib import Path

import httpx2
import pytest
from tenacity import RetryError
from tenacity import wait_none

from pydatacuration.services.api_calls import httpx_client as httpx_client_module
from pydatacuration.services.api_calls.httpx_client import HTTPXClient


BASE_URL = 'https://dataverse.example.org'
FILE_URL = f'{BASE_URL}/api/access/datafile/1'
MIB = 1024 * 1024

# An outcome is a factory for the response to send, or an exception class to raise.
Outcome = Callable[[], httpx2.Response] | type[httpx2.TransportError]


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip the 5 s wait between retries."""
    for method in (HTTPXClient.sync_get, HTTPXClient.async_download_file):
        monkeypatch.setattr(method.retry, 'wait', wait_none())


def _route(monkeypatch: pytest.MonkeyPatch, *outcomes: Outcome) -> list[httpx2.Request]:
    """Answer HTTPXClient requests with each outcome in turn, repeating the last; return the requests received."""
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        outcome = outcomes[min(len(requests), len(outcomes)) - 1]
        if isinstance(outcome, type):
            msg = 'mock failure'
            raise outcome(msg, request=request)
        return outcome()

    transport = httpx2.MockTransport(handler)
    real_client = httpx2.Client
    monkeypatch.setattr(httpx_client_module.httpx2, 'AsyncHTTPTransport', lambda **_kwargs: transport)
    monkeypatch.setattr(
        httpx_client_module.httpx2, 'Client', lambda **kwargs: real_client(transport=transport, **kwargs)
    )
    return requests


def _download(file_path: Path) -> None:
    """Download FILE_URL to file_path with a fresh client."""
    asyncio.run(HTTPXClient(BASE_URL, api_token='dummy-token').async_download_file(FILE_URL, file_path))


async def _lazy_body(size_mib: int) -> AsyncIterator[bytes]:
    """Yield a body one MiB at a time, so only the client under test could hold all of it."""
    for _ in range(size_mib):
        yield bytes(MIB)


async def _broken_body(error: type[httpx2.TransportError] = httpx2.ReadError) -> AsyncIterator[bytes]:
    """Yield part of a body, then fail the way a dropped connection does."""
    yield b'partial'
    msg = 'connection dropped'
    raise error(msg)


# async_download_file


def test_async_download_file_should_write_body_to_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    body = bytes(range(256)) * 9000  # just over 2 MiB, so more than one chunk
    _route(monkeypatch, lambda: httpx2.Response(200, content=body))
    file_path = tmp_path / 'sub' / 'data.bin'

    _download(file_path)

    assert file_path.read_bytes() == body


def test_async_download_file_should_write_file_with_longest_allowed_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(200, content=b'ok'))
    file_path = tmp_path / ('a' * 251 + '.txt')  # 255 bytes, the longest name ext4, APFS and NTFS allow

    _download(file_path)

    assert file_path.read_bytes() == b'ok'


def test_async_download_file_should_write_empty_file_when_body_is_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(200, content=b''))
    file_path = tmp_path / 'empty.txt'

    _download(file_path)

    assert file_path.read_bytes() == b''


def test_async_download_file_should_not_hold_whole_body_in_memory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(200, content=_lazy_body(32)))
    tracemalloc.start()

    try:
        _download(tmp_path / 'big.bin')
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 8 * MIB


def test_async_download_file_should_not_retry_when_status_is_404(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    requests = _route(monkeypatch, lambda: httpx2.Response(404))

    with pytest.raises(httpx2.HTTPStatusError):
        _download(tmp_path / 'missing.txt')

    assert len(requests) == 1


def test_async_download_file_should_retry_when_status_is_503(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _route(monkeypatch, lambda: httpx2.Response(503), lambda: httpx2.Response(200, content=b'ok'))
    file_path = tmp_path / 'data.txt'

    _download(file_path)

    assert file_path.read_bytes() == b'ok'


def test_async_download_file_should_retry_when_connection_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, httpx2.ConnectError, lambda: httpx2.Response(200, content=b'ok'))
    file_path = tmp_path / 'data.txt'

    _download(file_path)

    assert file_path.read_bytes() == b'ok'


def test_async_download_file_should_retry_when_server_closes_connection_early(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(
        monkeypatch,
        lambda: httpx2.Response(200, content=_broken_body(httpx2.RemoteProtocolError)),
        lambda: httpx2.Response(200, content=b'ok'),
    )
    file_path = tmp_path / 'data.txt'

    _download(file_path)

    assert file_path.read_bytes() == b'ok'


def test_async_download_file_should_leave_no_partial_file_when_stream_breaks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(200, content=_broken_body()))

    with pytest.raises(RetryError):
        _download(tmp_path / 'data.txt')

    assert list(tmp_path.iterdir()) == []


def test_async_download_file_should_keep_existing_file_when_request_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(404))
    file_path = tmp_path / 'data.txt'
    file_path.write_bytes(b'complete')

    with pytest.raises(httpx2.HTTPStatusError):
        _download(file_path)

    assert file_path.read_bytes() == b'complete'


def test_async_download_file_should_replace_existing_file_when_download_succeeds(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _route(monkeypatch, lambda: httpx2.Response(200, content=b'new'))
    file_path = tmp_path / 'data.txt'
    file_path.write_bytes(b'old')

    _download(file_path)

    assert file_path.read_bytes() == b'new'


# sync_get


def test_sync_get_should_not_retry_when_status_is_404(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = _route(monkeypatch, lambda: httpx2.Response(404))

    with pytest.raises(httpx2.HTTPStatusError):
        HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1')

    assert len(requests) == 1


def test_sync_get_should_retry_when_status_is_503(monkeypatch: pytest.MonkeyPatch) -> None:
    _route(monkeypatch, lambda: httpx2.Response(503), lambda: httpx2.Response(200))

    response = HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1')

    assert response.status_code == httpx2.codes.OK


def test_sync_get_should_retry_when_connection_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _route(monkeypatch, httpx2.ConnectError, lambda: httpx2.Response(200))

    response = HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1')

    assert response.status_code == httpx2.codes.OK


def test_sync_get_should_raise_retry_error_when_connection_keeps_failing(monkeypatch: pytest.MonkeyPatch) -> None:
    _route(monkeypatch, httpx2.ConnectError)

    with pytest.raises(RetryError):
        HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1')


def test_sync_get_should_retry_5xx_when_not_raising_for_status(monkeypatch: pytest.MonkeyPatch) -> None:
    _route(monkeypatch, lambda: httpx2.Response(503), lambda: httpx2.Response(200))

    response = HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1', raise_for_status=False)

    assert response.status_code == httpx2.codes.OK


def test_sync_get_should_return_last_5xx_response_when_retries_run_out(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = _route(monkeypatch, lambda: httpx2.Response(503))

    response = HTTPXClient(BASE_URL, api_token='dummy-token').sync_get('/api/datasets/1', raise_for_status=False)

    assert (response.status_code, len(requests)) == (httpx2.codes.SERVICE_UNAVAILABLE, 3)
