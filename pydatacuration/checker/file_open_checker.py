"""Class for checking if files in the dataset can be opened."""

from pathlib import Path

from loguru import logger

from pydatacuration.checker.check_result_writer import CheckResultWriter
from pydatacuration.checker.services.files_opener import FilesOpener
from pydatacuration.utils.directory_manager import DirectoryManager
from pydatacuration.utils.search_ds_meta import get_file_list_metadata
from pydatacuration.utils.search_ds_meta import get_file_name_from_file_list_metadata
from pydatacuration.utils.search_ds_meta import get_file_rel_path_from_file_list_metadata
from pydatacuration.utils.unzip import Unzipper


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
        """Extract the archives into the __UNZIPED_FILES__ folder.

        Args:
            archives (list[Path]): The archives' paths, relative to the files directory.

        Returns:
            tuple: Each extracted file's path in the results and its path on disk, and the archives that cannot be
                opened.
        """
        extracted_files = []
        damaged_archives = []
        for file_rel_path in archives:
            # Upper case the suffix and remove the leading dot
            output_dir = Path(
                self.directory_manager.files_dir,
                '__UNZIPED_FILES__',
                f'{file_rel_path.stem}_{file_rel_path.suffix[1:].upper()}',
            )
            try:
                extracted_file_rel_paths = Unzipper(
                    zip_file=Path(self.directory_manager.files_dir, file_rel_path),
                    output_dir=output_dir,
                ).main()
            except Exception as e:  # A damaged archive, or one with unsafe paths, cannot be opened.
                logger.error(f'Error extracting {file_rel_path}: {e}')
                damaged_archives.append(str(file_rel_path))
                continue
            # The extracted paths are relative to output_dir, not to the files directory.
            extracted_files.extend((rel_path, output_dir / rel_path) for rel_path in extracted_file_rel_paths)
        return extracted_files, damaged_archives

    def check_file_open(self) -> None:
        """Check if the file can be opened."""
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
        zip_file_extensions = {'.tar', '.tar.gz', '.tar.bz2', '.tar.xz', '.gz', '.bz2', '.xz', '.7z', '.zip'}
        if self.check_zip:
            extracted_files, damaged_archives = self._extract_archives(
                [file_rel_path for file_rel_path in file_list if file_rel_path.suffix in zip_file_extensions]
            )
            files.extend(extracted_files)
            inaccessible_files.extend(damaged_archives)
        # Only show the message if there's zip file(s) in the dataset
        elif not self.check_zip and any(file_rel_path.suffix in zip_file_extensions for file_rel_path in file_list):
            logger.info(
                'Skipping the unzipping of zip file(s). The zip file(s) and the content inside will not be checked.'
            )  # noqa: E501

        for file_rel_path, file_abs_path in files:
            # Pass if the file is a zip file
            if file_rel_path.suffix not in zip_file_extensions:
                result, *_ = self.files_opener(file_abs_path).open_file()
                if result is False:
                    logger.info(f'File cannot be opened: {file_abs_path}')
                    inaccessible_files.append(str(file_rel_path))
                elif result is None:
                    logger.info(f'File is not a supported file format (not checked by the script): {file_abs_path}')  # noqa: E501
                    unsupported_files.append(str(file_rel_path))

        self.check_result_writer.write(
            check_id='file_openability',
            results=inaccessible_files,
        )

        self.check_result_writer.write(
            check_id='unsupported_files',
            results=unsupported_files,
        )
