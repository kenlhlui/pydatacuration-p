"""HTTPX client for handing HTTP requests and responses."""

import asyncio
import uuid
from pathlib import Path
from urllib.parse import urljoin

import httpx2
from loguru import logger
from tenacity import RetryCallState
from tenacity import RetryError
from tenacity import retry
from tenacity import retry_if_exception
from tenacity import retry_if_result
from tenacity import stop_after_attempt
from tenacity import wait_fixed


CHUNK_SIZE = 1024 * 1024  # Write downloads 1 MiB at a time, so memory use doesn't grow with file size
MAX_ATTEMPTS = 3


def _is_retryable(exc: BaseException) -> bool:
    """Return whether a request error is worth retrying: dropped connections, timeouts and 5xx responses.

    Args:
        exc (BaseException): The error the request raised.

    Returns:
        bool: True to retry, False to fail at once (e.g. on 401 or 404).
    """
    if isinstance(exc, httpx2.HTTPStatusError):
        return exc.response.is_server_error
    # RemoteProtocolError: the server closed the connection before sending the whole response
    return isinstance(exc, (httpx2.NetworkError, httpx2.TimeoutException, httpx2.RemoteProtocolError))


def _is_server_error_response(result: object) -> bool:
    """Return whether a request returned a 5xx response instead of raising it (sync_get with raise_for_status=False).

    Args:
        result (object): What the request returned.

    Returns:
        bool: True to retry.
    """
    return isinstance(result, httpx2.Response) and result.is_server_error


def _log_retry(retry_state: RetryCallState) -> None:
    """Log the error or 5xx response that caused a retry."""
    outcome = retry_state.outcome
    problem = repr(outcome.exception()) if outcome.failed else f'HTTP {outcome.result().status_code}'
    logger.warning(f'Request failed: {problem}. Retrying (attempt {retry_state.attempt_number} of {MAX_ATTEMPTS})...')


def _give_up(retry_state: RetryCallState) -> object:
    """Once attempts run out, return the last 5xx response to the caller; for an error, raise RetryError as usual.

    Args:
        retry_state (RetryCallState): The state of the last attempt.

    Returns:
        object: The last response.

    Raises:
        RetryError: If the last attempt raised an error.
    """
    outcome = retry_state.outcome
    if outcome.failed:
        raise RetryError(outcome) from outcome.exception()
    return outcome.result()


retry_http = retry(
    retry=retry_if_exception(_is_retryable) | retry_if_result(_is_server_error_response),
    stop=stop_after_attempt(MAX_ATTEMPTS),
    wait=wait_fixed(5),
    before_sleep=_log_retry,
    retry_error_callback=_give_up,
)


class HTTPXClient:
    """HTTPX client for handling HTTP requests and responses."""

    def __init__(self, base_url: str, api_token: str) -> None:
        """Initialize the HTTPX client.

        Args:
            base_url (str): Base URL of the Dataverse repository
            api_token (str): API token of the Dataverse repository
        """
        self.base_url = base_url
        self.api_token = api_token
        self.headers = {'X-Dataverse-key': api_token}
        self.semaphore = asyncio.Semaphore(10)
        self.async_sleep_time = 0  # TODO: make this configurable

        # Create a single AsyncClient with the desired transport settings (IPv4 enforced)
        transport = httpx2.AsyncHTTPTransport(local_address='0.0.0.0')
        self._async_client = httpx2.AsyncClient(
            headers=self.headers,
            timeout=httpx2.Timeout(10.0, connect=5.0),
            follow_redirects=True,
            transport=transport,
            limits=httpx2.Limits(max_keepalive_connections=5, max_connections=10),
        )

    async def aclose(self) -> None:
        """Close the AsyncClient when it is no longer needed."""
        await self._async_client.aclose()

    @retry_http
    def sync_get(
        self,
        api_endpoint: str,
        params: dict | None = None,
        raise_for_status: bool = True,
    ) -> httpx2.Response:
        """Synchronous GET request, retried on network errors, timeouts and 5xx responses.

        Args:
            api_endpoint (str): API endpoint to be appended to the base URL.
            params (dict | None): Parameters to include in the request.
            raise_for_status (bool): Whether to raise an exception for non-2xx status codes.

        Returns:
            httpx2.Response: The response from the API.
        """
        url = urljoin(self.base_url, api_endpoint)

        limits = httpx2.Limits(max_keepalive_connections=5, max_connections=10)

        with httpx2.Client(
            headers=self.headers, timeout=httpx2.Timeout(10.0, connect=5.0), follow_redirects=True, limits=limits
        ) as client:
            response = client.get(url, params=params)
            if raise_for_status:
                response.raise_for_status()
            return response

    @retry_http
    async def async_download_file(self, url: str, file_path: Path, params: dict | None = None) -> None:
        """Stream a GET response straight to a file, retried on network errors, timeouts and 5xx responses.

        The body is written one chunk at a time, so memory use doesn't grow with the file size. An empty body
        still creates an empty file. The body goes to a temporary file beside the destination, which replaces
        the destination only once the download succeeds, so a failed download leaves an existing file untouched.

        Args:
            url (str): URL to download.
            file_path (Path): The file to write the response body to.
            params (dict | None): Optional query parameters to include in the request.
        """
        file_path.parent.mkdir(parents=True, exist_ok=True)
        # A short unique name, not derived from the destination's name, so a destination name at the filesystem's
        # 255-byte limit still works; not tempfile.mkstemp, which would give the file owner-only permissions
        part_path = file_path.with_name(f'.{uuid.uuid4().hex}.part')
        try:
            async with self.semaphore, self._async_client.stream('GET', url, params=params) as response:
                response.raise_for_status()
                with part_path.open('xb') as f:
                    async for chunk in response.aiter_bytes(chunk_size=CHUNK_SIZE):
                        await asyncio.to_thread(f.write, chunk)
            part_path.replace(file_path)
        finally:
            part_path.unlink(missing_ok=True)  # Nothing to remove once it has replaced the destination
