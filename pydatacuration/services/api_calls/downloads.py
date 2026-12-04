"""Downloads class to download a dataset's metadata and files from a Dataverse repository."""

import asyncio
from pathlib import Path
from urllib.parse import urljoin

from loguru import logger

from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.exceptions import UnsafeDownloadPathError
from pydatacuration.services.api_calls.dataverse_client import DataverseClient
from pydatacuration.services.api_calls.httpx_client import HTTPXClient
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.search_ds_meta import get_directory_set
from pydatacuration.utils.search_ds_meta import get_file_list
from pydatacuration.utils.utils import orjson_export
from pydatacuration.utils.utils import resolve_within


class Downloads:
    """Class to download a dataset from a Dataverse repository."""

    def __init__(
        self,
        base_url: str,
        api_token: str,
        pid: str,
        main_dir: Path,
        project_number: str,
    ) -> None:
        """Initialize the class.

        Args:
            base_url (str): Base URL of the Dataverse repository
            api_token (str): API token of the Dataverse repository
            pid (str): Persistent identifier of the dataset
            main_dir (Path): The directory to save the downloaded files
            project_number (str): The project number for the dataset, used for directory organization
        """
        self.base_url = base_url
        self.pid: str = pid

        self.httpx_client = HTTPXClient(base_url, api_token)
        self.dv_api_calls = DataverseClient(self.httpx_client)
        self.directory_manager = DirectoryManager(
            main_dir=main_dir,
            project_number=project_number,
        )

    @classmethod
    def from_setup_form(
        cls,
        setup_form: SetupForm,
        main_dir: Path,
    ) -> 'Downloads':
        """Create a Downloads instance from a SetupForm instance.

        Args:
            setup_form (SetupForm): An instance of the setup form containing base_url and api_token
            main_dir (Path): The directory to save the downloaded files
        """
        return cls(
            base_url=str(setup_form.base_url) if setup_form.base_url else '',
            api_token=str(setup_form.api_token) if setup_form.api_token else '',
            pid=setup_form.pid,
            main_dir=main_dir,
            project_number=setup_form.project_number,
        )

    def make_dir_structure(self, metadata: dict) -> None:
        """Make the directory structure for the dataset.

        Args:
            metadata (dict): Metadata of the dataset

        """
        dir_set = get_directory_set(metadata)

        if not dir_set:
            return

        base_path = Path(self.directory_manager.files_dir)

        for directory in dir_set:
            dir_path = resolve_within(base_path, directory)
            if dir_path is None:
                logger.warning(f'Skipping directory outside the files directory: {directory}')
                continue
            dir_path.mkdir(parents=True, exist_ok=True)

    async def _get_data_file_async(self, file_id: str, file_path: str) -> Path | None:
        """Get the data file of the dataset asynchronously."""
        api_endpoint = f'/api/access/datafile/{file_id}'
        file_path_obj = resolve_within(Path(self.directory_manager.files_dir), file_path)
        if file_path_obj is None:
            logger.warning(f'Skipping file outside the files directory: {file_path}')
            return None

        try:
            url = urljoin(self.base_url, api_endpoint)
            await self.httpx_client.async_download_file(url, file_path_obj, params={'format': 'original'})
            return file_path_obj
        except Exception as e:
            logger.warning(f'Error downloading {file_path}: {e!r}')
            return None

    async def save_files_async(self, file_list: list) -> list:
        """Download the files of the dataset asynchronously.

        Args:
            file_list (list): List of files to download

        Returns:
            list[Path]: Paths of the files that downloaded. Files that failed are logged and left out.
        """
        logger.info(f'Starting download of {len(file_list)} files...')
        tasks = [self._get_data_file_async(file_id, file_path) for file_id, file_path in file_list]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        downloaded = [r for r in results if isinstance(r, Path)]
        failed = [file_path for (_, file_path), r in zip(file_list, results, strict=True) if not isinstance(r, Path)]
        if failed:
            logger.error(f'Failed to download {len(failed)} of {len(file_list)} files: {failed}')
        logger.info(f'Downloaded {len(downloaded)} of {len(file_list)} files.')
        return downloaded

    def export_metadata(self, file_name: str, dictionary: dict) -> None:
        """Save the dataset metadata to a JSON file."""
        file_path = Path(self.directory_manager.metadata_dir, file_name)
        try:
            logger.info(f'Saving dataset metadata to {file_path}...')
            orjson_export(file_path, dictionary)

        except Exception as e:
            logger.error(f'An error occurred: {e}')

    def _check_paths_within_files_dir(self, file_list: list, ds_metadata: dict) -> None:
        """Raise UnsafeDownloadPathError if any file or directory path in the metadata escapes files_dir."""
        files_dir = Path(self.directory_manager.files_dir)
        paths = [file_path for _, file_path in file_list] + sorted(get_directory_set(ds_metadata) or ())
        unsafe = [path for path in paths if resolve_within(files_dir, path) is None]
        if unsafe:
            msg = f'Dataset metadata has paths outside {files_dir}: {unsafe}'
            raise UnsafeDownloadPathError(msg)

    async def downloader(self) -> dict:
        """Download the dataset and accompanying metadata from the Dataverse repository."""
        try:
            # Get the dataset metadata (sync HTTP — offloaded to thread to avoid blocking event loop)
            ds_metadata = await asyncio.to_thread(self.dv_api_calls.get_ds_metadata, self.pid)
            self.export_metadata('ds_metadata.json', ds_metadata)

            # Download the data files using async method
            file_list = get_file_list(ds_metadata)
            self._check_paths_within_files_dir(file_list, ds_metadata)
            await asyncio.to_thread(self.make_dir_structure, ds_metadata)
            await self.save_files_async(file_list)
        finally:
            await self.httpx_client.aclose()

        return ds_metadata
