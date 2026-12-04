# App Settings (Environment Variables)

Configuration is loaded from a `.env` file in the working directory (or via environment variables). Variable names are case-insensitive, and so are `LOG_LEVEL` values: `LOG_LEVEL=debug` works the same as `LOG_LEVEL=DEBUG`.

## Application

The table below is generated from the [`AppSettings` model]({{ repo_blob }}/pydatacuration/backend/models/app_settings.py) at build time, so it always matches the code. Each field maps to an environment variable of the same name in uppercase; for example, `app_port` is set with `APP_PORT`.

::: pydatacuration.backend.models.app_settings.AppSettings

### `LOG_LEVEL` values
See [loguru's documentation on severity levels](https://loguru.readthedocs.io/en/stable/api/logger.html#logging-levels) for more details:

| Value | Description |
|---|---|
| `TRACE` | Most verbose — low-level tracing |
| `DEBUG` | Detailed diagnostic information |
| `INFO` | General operational messages (default) |
| `SUCCESS` | Successful operation confirmations |
| `WARNING` | Unexpected but recoverable situations |
| `ERROR` | Errors that affect functionality |
| `CRITICAL` | Severe errors, application may not continue |

### `PID_PATTERNS` values
`PID_PATTERNS` sets which dataset PIDs the new dataset form accepts. It's a JSON list of [Python regular expressions](https://docs.python.org/3/library/re.html#regular-expression-syntax). A PID is accepted if it matches the whole of any pattern, ignoring case, so you don't need `^` or `$`. The app won't start if a pattern isn't a valid regular expression.

The default accepts DOIs and Handles:

| Pattern | Accepts | Example |
|---|---|---|
| `doi:10\.[0-9]+(?:\.[0-9]+)*/\S+` | DOIs ([ISO 26324](https://www.doi.org/doi-handbook/html/index.html)) | `doi:10.80240/FK2/FCZB4A` |
| `hdl:[0-9]+(?:\.[0-9]+)*/\S+` | Handles ([RFC 3650](https://www.rfc-editor.org/rfc/rfc3650)) | `hdl:1902.1/12345` |

To accept another kind of PID, such as a Dataverse [PermaLink](https://guides.dataverse.org/en/latest/installation/config.html#permalinks), set the full list, including the default patterns you want to keep. In `.env`, put the whole list in double quotes, and escape it twice: once for the `.env` file and once for JSON.

- Write each `"` in the list as `\"`.
- Write each `\` in a pattern as `\\\\`. For example, `\S` becomes `\\\\S`.

```dotenv
PID_PATTERNS="[\"doi:10\\\\.[0-9]+(?:\\\\.[0-9]+)*/\\\\S+\", \"hdl:[0-9]+(?:\\\\.[0-9]+)*/\\\\S+\", \"perma:ABC-\\\\S+\"]"
```

> [!WARNING]
> Without the outer double quotes, `uv run --env-file .env` can't read the line. It skips `PID_PATTERNS` and every setting after it in the file.

### `PROJECT_NUMBER_PATTERN` values
`PROJECT_NUMBER_PATTERN` sets which project numbers the new dataset form and `/api/run-curation` accept. It's one [Python regular expression](https://docs.python.org/3/library/re.html#regular-expression-syntax). A project number is accepted if it matches the whole pattern, with case, so you don't need `^` or `$`. The app won't start if the pattern isn't a valid regular expression.

The default, `[A-Za-z0-9_-]+`, accepts letters, numbers, `-` and `_`. Each project number becomes a folder name, so a project number can only ever use those characters, even if the pattern allows others. The pattern can only narrow what's accepted.

For example, to accept only project numbers like `CUR-999`:

```dotenv
PROJECT_NUMBER_PATTERN=CUR-[0-9]+
```

The pattern only applies when a project is created. Existing projects whose numbers don't match a newer pattern can still be opened, exported and deleted.

## Database

The table below is generated from the [`DBSettings` model]({{ repo_blob }}/pydatacuration/db/settings.py), and its names map to environment variables the same way. DuckDB is the default and needs no settings. The `POSTGRES_*` and `DATABASE_URL` settings are only used when `DB_TYPE=postgresql`.

> [!WARNING]
> PostgreSQL support isn't maintained or tested.

For setup steps, see [PostgreSQL in the Local Setup Guide](../local_setup/README.md#postgresql-alternative) or [PostgreSQL in the Container Guide](../container/README.md#postgresql).

::: pydatacuration.db.settings.DBSettings

## New Dataset Form Defaults

These settings prefill the new dataset form, so you don't have to type the same values for every project. All of them are optional, and the prefilled values can still be changed in the form. The table below is generated from the [`SetupDefaults` model]({{ repo_blob }}/pydatacuration/backend/models/setup_form.py), and its names map to environment variables the same way.

::: pydatacuration.backend.models.setup_form.SetupDefaults

## Example `.env`

```dotenv
APP_PORT=9005
LOG_LEVEL=DEBUG
MAIN_DIR=workdir
RES_DIR=res
```