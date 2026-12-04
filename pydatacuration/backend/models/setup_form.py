"""The setup form models."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from pydantic import EmailStr
from pydantic import Field
from pydantic import HttpUrl
from pydantic import TypeAdapter
from pydantic import ValidationError
from pydantic import field_serializer
from pydantic import field_validator
from pydantic_settings import BaseSettings
from pydantic_settings import SettingsConfigDict

from pydatacuration.backend.models.app_settings import get_pid_patterns
from pydatacuration.backend.models.app_settings import get_project_number_pattern
from pydatacuration.i18n import t
from pydatacuration.utils.utils import validate_pid
from pydatacuration.utils.utils import validate_project_number


class SetupBase(BaseModel):
    """Shared fields for setup models."""

    base_url: HttpUrl | None = Field(
        None, description='URL of the Dataverse installation. Prefills Dataverse Base URL.'
    )
    api_token: UUID | None = Field(
        None, description='Dataverse API token. Used whenever the API Token field is left blank.'
    )

    pid: str = Field(
        '', description='Dataset persistent identifier, e.g. doi:10.80240/FK2/FCZB4A. Prefills Dataset PID.'
    )
    project_number: str = Field(
        '',
        description='Curation project ID, e.g. CUR-999. Letters, numbers, - and _ only, and must match '
        'PROJECT_NUMBER_PATTERN. Prefills Project Number.',
    )
    collection_alias: str | None = Field(None, description='Prefills Dataverse Collection Alias.')

    curator_name: str = Field('', description='Prefills Curator Name.')
    curator_email: EmailStr | None = Field(None, description='Prefills Curator Email.')

    force_delete: bool = Field(False, description='Prefills the "Replace existing project (if exists)" option.')
    check_zip: bool = Field(True, description='Prefills the "Unzip archive files and check contents" option.')
    checklist: str = Field(
        '', description='File name of a checklist in RES_DIR, e.g. checklist-high.yaml. Prefills the checklist.'
    )

    @field_validator('project_number')
    @classmethod
    def validate_project_number(cls, value: str) -> str:
        """Validate the project number against the PROJECT_NUMBER_PATTERN setting, as loaded at startup."""
        return validate_project_number(value, get_project_number_pattern())

    @field_validator('pid')
    @classmethod
    def validate_pid(cls, value: str) -> str:
        """Validate the PID against the PID_PATTERNS setting, as loaded at startup."""
        return validate_pid(value, get_pid_patterns())


class SetupForm(SetupBase):
    """Setup form payload. The directories come from the server's AppSettings, never from the form."""

    pid: str = Field(min_length=1, description='Dataset persistent identifier, e.g. doi:10.80240/FK2/FCZB4A.')
    project_number: str = Field(
        min_length=1,
        description='Curation project ID, e.g. CUR-999. Letters, numbers, - and _ only, and must match '
        'PROJECT_NUMBER_PATTERN.',
    )

    @field_serializer('base_url')
    def serialize_base_url(self, v: HttpUrl | None) -> str | None:  # noqa: PLR6301
        """Serialize HttpUrl to string.

        Args:
            v (HttpUrl | None): URL value.

        Returns:
            str | None: String URL.
        """
        return str(v) if v else None


class SetupDefaults(SetupBase, BaseSettings):
    """Environment-based default values for the setup form."""

    model_config = SettingsConfigDict(
        env_file='.env',
        env_file_encoding='utf-8',
        case_sensitive=False,
        extra='ignore',
    )


def validate_setup_form_input(
    model_cls: type[BaseModel], field_name: str, *, required: bool = False, invalid_message: str | None = None
) -> Callable[[Any], str | None]:
    """Shortcut for a standalone field validator.

    Args:
        model_cls (type[BaseModel]): The model that defines the field.
        field_name (str): The field to validate.
        required (bool): Whether an empty value is an error.
        invalid_message (str | None): Message for a value that fails validation; defaults to a generic message.

    Returns:
        Callable[[Any], str | None]: A rule returning the error message, or None if the value is valid.
    """
    field = model_cls.model_fields[field_name]
    adapter = TypeAdapter(field.annotation)

    def rule(value: Any) -> str | None:  # noqa: ANN401
        if required and not value:
            return t('common.required_field')
        try:
            adapter.validate_python(value)
            return None
        except ValidationError:
            return invalid_message or t('common.invalid_value')

    return rule
