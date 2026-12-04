"""The base application settings."""

import re
from functools import cache
from typing import Literal
from typing import get_args

from pydantic import Field
from pydantic import field_validator
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict

from pydatacuration.backend.models.directory_defaults import DirectoryDefaults
from pydatacuration.i18n import available_locales
from pydatacuration.utils.utils import DEFAULT_PID_PATTERNS
from pydatacuration.utils.utils import PROJECT_NUMBER_CHARACTERS


allowed_logging_levels = Literal[
    'TRACE',
    'DEBUG',
    'INFO',
    'SUCCESS',
    'WARNING',
    'ERROR',
    'CRITICAL',
]


class PidSettings(BaseSettings):
    """The PID settings, kept apart so checking a PID doesn't need the app's directories to exist."""

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=False,
        extra='ignore',
    )

    pid_patterns: list[str] = Field(
        DEFAULT_PID_PATTERNS,
        description='Regular expressions for accepted dataset PIDs, as a JSON list. A PID is accepted if it fully '
        'matches any of them, ignoring case. The default accepts DOIs and Handles.',
    )

    @field_validator('pid_patterns')
    @classmethod
    def validate_pid_patterns(cls, v: list[str]) -> list[str]:
        """Validate that every PID pattern is a valid regular expression.

        Args:
            v (list[str]): The patterns to validate.

        Returns:
            list[str]: The validated patterns.

        """
        for pattern in v:
            try:
                re.compile(pattern)
            except re.error as e:
                msg = f'Invalid PID pattern {pattern!r}: {e}'
                raise ValueError(msg) from e
        return v


class ProjectNumberSettings(BaseSettings):
    """The project number setting, kept apart so checking a project number doesn't need the app's directories."""

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=False,
        extra='ignore',
    )

    project_number_pattern: str = Field(
        PROJECT_NUMBER_CHARACTERS,
        description='Regular expression for accepted new project numbers. A project number is accepted if it fully '
        'matches it, with case. Project numbers can only ever use letters, numbers, - and _, whatever this allows.',
    )

    @field_validator('project_number_pattern')
    @classmethod
    def validate_project_number_pattern(cls, v: str) -> str:
        """Validate that the project number pattern is a valid regular expression.

        Args:
            v (str): The pattern to validate.

        Returns:
            str: The validated pattern.

        """
        try:
            re.compile(v)
        except re.error as e:
            msg = f'Invalid project number pattern {v!r}: {e}'
            raise ValueError(msg) from e
        return v


class AppSettings(PidSettings, ProjectNumberSettings, DirectoryDefaults):
    """Application runtime settings."""

    app_host: str = Field(
        '127.0.0.1',
        description='The network address the NiceGUI app listens on. The default only accepts connections from '
        'this machine. Set 0.0.0.0 to accept connections from other machines, e.g. inside a container.',
    )
    app_port: int = Field(9005, description='The port number for the NiceGUI app to listen on.')
    app_title: str = Field('Dataverse Curation Review Tool', description='The title of the NiceGUI app.')
    app_favicon: str = Field('🔬', description='The favicon for the NiceGUI app.')
    log_level: allowed_logging_levels = Field('INFO', description='The logging level for the application.')
    app_reload: bool = Field(False, description='Whether to enable auto-reload for the NiceGUI app.')
    app_reconnect_timeout: int = Field(60, description='The timeout for reconnection attempts.')
    locale: str = Field(
        'en',
        description='The language of the text in the app, e.g. en. Must match a file in pydatacuration/locales/, '
        'e.g. en.yaml.',
    )

    @field_validator('log_level', mode='before')
    def validate_log_level(cls, v: str) -> str:
        """Validate that the log level is one of the allowed values.

        Args:
            v (str): The log level to validate.

        Returns:
            str: The validated log level.

        """
        v = v.upper()

        if v not in list(get_args(allowed_logging_levels)):
            msg = f'Invalid log level: {v}'
            raise ValueError(msg)
        return v

    @field_validator('locale')
    @classmethod
    def validate_locale(cls, v: str) -> str:
        """Validate that the locale has a message catalogue.

        Args:
            v (str): The locale to validate.

        Returns:
            str: The validated locale.

        """
        if v not in available_locales():
            msg = f'Invalid locale: {v}. Available: {", ".join(available_locales())}'
            raise ValueError(msg)
        return v


@cache
def get_pid_patterns() -> list[str]:
    """Return the PID patterns loaded on first use, shared by the /new page and the backend.

    Returns:
        list[str]: The accepted PID patterns.
    """
    return PidSettings().pid_patterns


@cache
def get_project_number_pattern() -> str:
    """Return the project number pattern loaded on first use, shared by the /new page and the backend.

    Returns:
        str: The accepted project number pattern.
    """
    return ProjectNumberSettings().project_number_pattern
