"""The checker module provides functions to check the validity of data files and metadata."""

from collections.abc import Callable
from functools import partial

from loguru import logger

from pydatacuration.backend.models.setup_form import SetupForm
from pydatacuration.checker.check_result_writer import CheckResultWriter
from pydatacuration.checker.file_access_checker import FileAccessChecker
from pydatacuration.checker.file_format_checker import FileFormatChecker
from pydatacuration.checker.file_name_checker import FileNameChecker
from pydatacuration.checker.file_open_checker import FileOpenChecker
from pydatacuration.checker.metadata_checker import MetadataChecker
from pydatacuration.checker.misc_checker import MiscChecker
from pydatacuration.db.base import DatabaseBackend
from pydatacuration.services.api_calls.dataverse_client import DataverseClient
from pydatacuration.services.api_calls.httpx_client import HTTPXClient
from pydatacuration.utils.directory_manager import DirectoryManager


class Checker:
    """Checker class to validate the data files and metadata."""

    def __init__(
        self,
        ds_metadata: dict,
        db_instance: DatabaseBackend,
        setup_form_instance: SetupForm,
        directory_manager_instance: DirectoryManager,
    ) -> None:
        """Initialize the Checker class.

        Args:
            ds_metadata (dict): The dataset metadata.
            db_instance (DatabaseBackend): A database backend instance for database operations.
            setup_form_instance (SetupForm | None): An instance of the setup form.
            directory_manager_instance (DirectoryManager): An instance of the directory manager.
        """
        self.base_url = str(setup_form_instance.base_url) if setup_form_instance.base_url else ''
        self.api_token = str(setup_form_instance.api_token) if setup_form_instance.api_token else ''
        self.ds_metadata = ds_metadata
        self.collection_alias = setup_form_instance.collection_alias

        # Initialize the directory manager
        self.directory_manager = directory_manager_instance

        # API calls service
        self.dataverse_client = DataverseClient(HTTPXClient(self.base_url, self.api_token))

        # Initialize the check result writer
        self.check_result_writer = CheckResultWriter(db_instance)

        self.metadata_checker = MetadataChecker(ds_metadata, self.check_result_writer)

        self.file_name_checker = FileNameChecker(ds_metadata, self.check_result_writer)

        self.file_access_checker = FileAccessChecker(ds_metadata, self.check_result_writer)

        self.file_open_checker = FileOpenChecker(
            ds_metadata=ds_metadata,
            check_zip=setup_form_instance.check_zip,
            check_result_writer=self.check_result_writer,
            directory_manager=self.directory_manager,
        )

        # Misc checker for checks that do not fit into other categories
        self.misc_checker = MiscChecker(
            ds_metadata=ds_metadata,
            check_result_writer=self.check_result_writer,
            dataverse_client_instance=self.dataverse_client,
            res_dir=self.directory_manager.res_dir_path,
        )

        # File format checker
        self.file_format_checker = FileFormatChecker(
            ds_metadata=ds_metadata,
            res_dir=self.directory_manager.res_dir_path,
            check_result_writer=self.check_result_writer,
            directory_manager=self.directory_manager,
        )

    def _checks_by_id(self, check_ids: set[str]) -> dict[str, Callable[[], None]]:
        """Return each check ID, in the order the checks run, with the check that writes its result.

        Args:
            check_ids (set[str]): The IDs of the checks the checklist selects, for a check that writes two results.
        """
        # One scan finds both results, and writes those selected
        file_open_check = partial(self.file_open_checker.check_file_open, check_ids=check_ids)
        return {
            'filename_special_chars': self.file_name_checker.check_file_name_with_special_char,
            'missing_file_extensions': self.file_name_checker.check_file_missing_extension,
            'readme_files': self.file_name_checker.check_readme_file,
            'uncommon_file_formats': self.file_format_checker.check_common_file_format,
            'file_openability': file_open_check,
            'unsupported_files': file_open_check,
            'termsOfUse': self.metadata_checker.check_terms_of_use,
            'termsOfAccess': self.metadata_checker.check_terms_of_access,
            'keywords_existence': self.metadata_checker.check_keywords,
            'license': self.metadata_checker.check_license,
            'related_publications_entries': self.metadata_checker.check_related_publications,
            'related_datasets_entries': self.metadata_checker.check_related_datasets,
            'data_sources_entries': self.metadata_checker.check_data_sources,
            'missing_required_fields': self.metadata_checker.check_missing_required_fields,
            'authors_missing_affiliation': self.metadata_checker.check_missing_author_affiliation,
            'authors_missing_identifier': self.metadata_checker.check_missing_author_identifier,
            'authors_missing_scheme': self.metadata_checker.check_missing_author_identifier_scheme,
            'restricted_files': self.file_access_checker.check_restricted_files,
            'depositor_history': partial(
                self.misc_checker.check_depositor_record, collection_alias=self.collection_alias
            ),
            'potential_typos': self.misc_checker.check_spelling,
        }

    def run_checks(self, check_ids: set[str]) -> None:
        """Run the checks the checklist selects.

        Args:
            check_ids (set[str]): The IDs of the automated checks to run, from the checklist's items.
        """
        logger.info('Running the checks...')

        checks_by_id = self._checks_by_id(check_ids)
        if unknown_check_ids := check_ids - checks_by_id.keys():
            logger.warning(f'No automated check exists for these IDs in the checklist: {sorted(unknown_check_ids)}')

        # dict.fromkeys runs a check that writes two results once, and keeps the order
        for check in dict.fromkeys(check for check_id, check in checks_by_id.items() if check_id in check_ids):
            check()

        self.check_result_writer.flush()
