# Container Setup for dataset curation tool

This guide explains how to set up and run the **dataset curation tool**
using **Docker Compose**. Running the tool
in a containerized environment ensures consistent dependencies, easier
configuration, and simplified management.

> [!CAUTION]
> The container setup isn't covered by the automated tests and may be out of date.

------------------------------------------------------------------------

## Prerequisites

-   **Docker** installed on your machine.
    👉 [Get Docker](https://www.docker.com/get-started)
-   **Docker Compose** installed.
    
    > [!Note]
    > Docker Desktop includes Docker Compose by default.

------------------------------------------------------------------------

## Configuration

### `.env` File
1.  In the root directory of your project, create a `.env` file to store
    environment variables.

2.  Add the following variables and update them with your own values:

    ``` Dotenv
    API_TOKEN=your_api_token_here  # e.g., XXXX-XXXX-XXXX-XXXX
    BASE_URL=dataverse_base_url_here  # e.g., https://demo.borealisdata.ca/
    CURATOR_NAME=Your Name  # e.g., Paul Otlet
    CURATOR_EMAIL=your_email@example.com  # e.g., paul.otlet@example.com
    ```

3.  Make sure the environment variables match your setup before
    proceeding.

### Database Backend

The tool supports two database backends: **DuckDB** (default, file-based) and **PostgreSQL**
(server-based). Configure which one to use via the `.env` file.

#### DuckDB (Default)

No additional configuration is required. DuckDB stores data in local files inside the
`workdir` volume. This is the recommended option for simple setups.

```dotenv
# DB_TYPE defaults to duckdb — no entry needed, or set explicitly:
DB_TYPE=duckdb
```

#### PostgreSQL

To use PostgreSQL, set `DB_TYPE=postgresql` and provide the connection details.
When running with **Docker Compose**, a PostgreSQL service is available via the
`postgres` profile (see [Running with Docker Compose](#running-with-docker-compose)).

> [!WARNING]
> The bundled `postgres` and `pgAdmin` services are for local development only.
> For production, or a database shared by several people, set up a properly
> managed PostgreSQL server (with backups, access control and TLS) and point
> `DATABASE_URL` or `POSTGRES_HOST` at it instead.

```dotenv
DB_TYPE=postgresql

# Option A — single connection URL (takes priority over individual variables below)
DATABASE_URL=postgresql+psycopg://curation:YOUR_PASSWORD@postgres:5432/curation

# Option B — individual connection parameters
POSTGRES_USER=curation
POSTGRES_PASSWORD=YOUR_PASSWORD
POSTGRES_HOST=postgres   # use 'localhost' if connecting to an external instance
POSTGRES_PORT=5432
POSTGRES_DB=curation

# pgAdmin login (only for the bundled pgAdmin service)
PGADMIN_MAIL=curation@example.com  # optional, this is the default
PGADMIN_PW=YOUR_PGADMIN_PASSWORD
```

> [!Note]
> When using Docker Compose with the built-in `postgres` service, set
> `POSTGRES_HOST=postgres` (the service name). If you connect to an external
> PostgreSQL instance, replace it with the appropriate hostname or IP address.

> [!Important]
> The bundled `postgres` and `pgAdmin` services have no default passwords. They
> read `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` and `PGADMIN_PW` from
> `.env`, and won't start without a password. Set these variables even if you use
> `DATABASE_URL`.
>
> The app escapes special characters in `POSTGRES_USER` and `POSTGRES_PASSWORD`
> for you. In `DATABASE_URL`, percent-encode them yourself (for example, `@` as `%40`).

### `docker-compose.yml` File

1. You might change the `docker-compose.yml` file to adjust volume
   mappings and the location of the `.env` file if necessary.

    docker-compose.yml:
    ```yaml
        ...
        env_file:
        - ./.env  # Configure the path to your .env file if it's located elsewhere
        volumes:
        - ./new_dir:/app/workdir  # Configure the path on the left side of colon to your desired host directory
        - ./res:/app/res  # Configure the path for the res directory
        ...
    ```
------------------------------------------------------------------------

## Running with Docker Compose

1.  Open a terminal and navigate to the root directory of your project
    (where the `docker-compose.yml` file is located).

2.  Create the host directory specified in your `docker-compose.yml`
    under the `volumes` section. For example:

    ``` bash
    mkdir -p ./new_dir
    ```

3. The res folder should contain necessary resources. If it does not exist, create it:

    ``` bash
    mkdir -p ./res
    ```
    It should have the following files:
    ```
    common_file_formats.yaml
    check-list_template_high.yaml
    check-list_template_medium.yaml
    ```

4.  Start the container:

    ``` bash
    docker compose up -d
    ```

    To also start the bundled **PostgreSQL** and **pgAdmin** services (required when
    `DB_TYPE=postgresql` is set), add the `--profile postgres` flag:

    ``` bash
    docker compose --profile postgres up -d
    ```

    pgAdmin will be available at `http://localhost:5050`. Log in with
    `PGADMIN_MAIL` and `PGADMIN_PW` from your `.env`. PostgreSQL listens on
    `localhost:5432` only, so it can't be reached from other machines.

5.  To stop the container:

    ``` bash
    docker compose down
    ```

For development purposes, you can also use the following command to build and run the container in one step:
``` bash
docker compose down && \
docker compose build && \
docker compose up
```

### With `just`

If you have [just](https://github.com/casey/just) installed, you can simply run:

```sh
just docker-build-and-run -f           # The -f flag skips the confirmation prompts, including removing the existing './new_dir'
just docker-build-and-run postgres -f  # To include the postgres profile
```

To clean up the folders, run:

```sh
just clean
```

This will delete the `./workdir`, `./new_dir/` and `./pgadmin/` folders.

## Accessing the Application
Once the containers are running, you can access the dataset curation tool by navigating to `http://localhost:9005` in your web browser.

By default, Docker Compose publishes port 9005 on `127.0.0.1` only, so other machines can't connect. To share the app from a server, add this line to `.env` and restart the container:

```dotenv
APP_PUBLISH_HOST=0.0.0.0
```

> [!WARNING]
> The app has no login. With `APP_PUBLISH_HOST=0.0.0.0`, anyone who can reach port 9005 can use it. Limit access with a firewall or a reverse proxy that requires sign-in.