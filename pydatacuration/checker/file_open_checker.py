"""Class for checking if files in the dataset can be opened."""

import errno
from collections.abc import Collection
from pathlib import Path

from loguru import logger

from pydatacuration.checker.check_result_writer import CheckResultWriter
from pydatacuration.checker.services.files_opener import FilesOpener
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.search_ds_meta import get_file_list_metadata
from pydatacuration.utils.search_ds_meta import get_file_name_from_file_list_metadata
from pydatacuration.utils.search_ds_meta import get_file_rel_path_from_file_list_metadata
from pydatacuration.utils.unzip import Unzipper
from pydatacuration.utils.unzip import is_archive


# Errors of the system rather than of an archive. The archive may be fine, so the check itself fails.
INFRASTRUCTURE_ERRNOS = {
    errno.ENOSPC,  # No space left on the disk
    errno.EDQUOT,  # Disk quota exceeded
    errno.EROFS,  # Read-only file system
    errno.EIO,  # Input/output error
    errno.EACCES,  # Permission denied
    errno.EPERM,  # Operation not permitted
    errno.ENOMEM,  # Out of memory
    errno.EMFILE,  # Too many open files in the process
    errno.ENFILE,  # Too many open files in the system
}


def _is_infrastructure_error(error: Exception) -> bool:
    """Tell a failure of the system, such as a full disk, from an error caused by the archive.

    Args:
        error (Exception): What extracting the archive raised.

    Returns:
        bool: True if the archive may be fine, so the check itself failed.
    """
    if not isinstance(error, OSError) or error.errno not in INFRASTRUCTURE_ERRNOS:
        return False
    # Windows denies permission to write a file over an existing folder, where Linux raises IsADirectoryError: a
    # member path of the archive, not the system, is at fault. A genuine permission failure names a path that is not
    # yet a folder, such as the file being created.
    return not (isinstance(error, PermissionError) and error.filename and Path(error.filename).is_dir())


class FileOpenChecker:
    """Class for checking if files in the dataset can be opened."""

    def __init__(
        self,
        ds_metadata: dict,
        check_zip: bool,
        check_result_writer: CheckResultWriter,
        directory_manager: DirectoryManager,
    ) -> None:
        """Initialize the class."""
        self.file_list_metadata = get_file_list_metadata(ds_metadata)
        self.check_zip = check_zip
        self.directory_manager = directory_manager
        self.check_result_writer = check_result_writer
        self.files_opener = FilesOpener

    def _extract_archives(self, archives: list[Path]) -> tuple[list[tuple[Path, Path]], list[str]]:
        """Extract the archives into the extracted files folder, apart from the downloaded files.

        Args:
            archives (list[Path]): The archives' paths, relative to the files directory.

        Returns:
            tuple: Each extracted file's path in the results, such as 'one/images.zip/figure.png', and its path on
                disk, and the archives that cannot be opened.

        Raises:
            OSError: If the system fails, such as with a full disk: see INFRASTRUCTURE_ERRNOS.
        """
        extracted_files = []
        damaged_archives = []
        for file_rel_path in archives:
            # One folder per archive path, so that archives with the same name in different folders stay apart.
            output_dir = Path(self.directory_manager.extracted_files_dir, file_rel_path)
            try:
                extracted_file_rel_paths = Unzipper(
                    zip_file=Path(self.directory_manager.files_dir, file_rel_path),
                    output_dir=output_dir,
                ).main()
            except Exception as e:
                # Any other error means the archive cannot be opened: damaged data, or member paths that cannot be
                # written, such as a file and a folder of the same name.
                if _is_infrastructure_error(e):
                    logger.error(f'Could not extract {file_rel_path}, so the files cannot be checked: {e}')
                    raise
                logger.error(f'Error extracting {file_rel_path}: {e}')
                damaged_archives.append(file_rel_path.as_posix())
                continue
            # The extracted paths are relative to output_dir, not to the files directory.
            extracted_files.extend(
                (file_rel_path / rel_path, output_dir / rel_path) for rel_path in extracted_file_rel_paths
            )
        return extracted_files, damaged_archives

    def check_file_open(self, check_ids: Collection[str]) -> None:
        """Check if the files can be opened, and write the results of file_openability and unsupported_files.

        Args:
            check_ids (Collection[str]): The IDs of the checks the checklist selects. Only the results of those are
                written, though one scan finds both.
        """
        file_list = []
        inaccessible_files = []
        unsupported_files = []
        # To generate paths for the relative files in the dataset
        for file in self.file_list_metadata:
            file_name = get_file_name_from_file_list_metadata(file)
            file_rel_path = get_file_rel_path_from_file_list_metadata(file, file_name)
            file_list.append(file_rel_path)
        # Each file's path in the results, and its path on disk.
        files = [(file_rel_path, Path(self.directory_manager.files_dir, file_rel_path)) for file_rel_path in file_list]

        # Unzip the files and append the unzipped files to the files to check
        if self.check_zip:
            extracted_files, damaged_archives = self._extract_archives(
                [file_rel_path for file_rel_path in file_list if is_archive(file_rel_path)]
            )
            files.extend(extracted_files)
            inaccessible_files.extend(damaged_archives)
        # Only show the message if there's zip file(s) in the dataset
        elif not self.check_zip and any(is_archive(file_rel_path) for file_rel_path in file_list):
            logger.info(
                'Skipping the unzipping of zip file(s). The zip file(s) and the content inside will not be checked.'
            )  # noqa: E501

        for file_rel_path, file_abs_path in files:
            # Pass if the file is a zip file
            if not is_archive(file_rel_path):
                result, *_ = self.files_opener(file_abs_path).open_file()
                if result is False:
                    logger.info(f'File cannot be opened: {file_abs_path}')
                    inaccessible_files.append(file_rel_path.as_posix())
                elif result is None:
                    logger.info(f'File is not a supported file format (not checked by the script): {file_abs_path}')  # noqa: E501
                    unsupported_files.append(file_rel_path.as_posix())

        if 'file_openability' in check_ids:
            self.check_result_writer.write(
                check_id='file_openability',
                results=inaccessible_files,
            )

        if 'unsupported_files' in check_ids:
            self.check_result_writer.write(
                check_id='unsupported_files',
                results=unsupported_files,
            )
