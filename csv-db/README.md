# `csv-db` (DuckDB CSV View Service & UI)

**`csv-db`** is a standalone Python service powered by **DuckDB** that recursively scans exported **Passepartout Mexal** `.csv` archives from the shared `mex_puppet_files` Docker volume (`/app/files/downloads`), exposes them as queryable SQL views, executes custom `.sql` view scripts, and serves the interactive **DuckDB UI** in the browser.

> **Object-Oriented Design**: For the UML class diagram and detailed class/method reference, see **[`design.md`](./design.md)**.

---

## Key Features

- **Automatic Recursive CSV Discovery**: Scans `DOWNLOAD_DIR` (including dated subdirectories such as `2026-12-12/`, while skipping `tmp/` and hidden folders) and automatically detects UTF-8 vs Windows-1252 (`cp1252`) file encoding.
- **Unified In-Memory Group Tables & Latest Views**:
  - **Unified Historical Group Table (`<group>_all`)**: Loads all `;`-delimited CSV snapshots for each group directly into a single columnar DuckDB table (persisted to `/app/files/duckdb/csv_db.duckdb` in Docker Compose, or `:memory:` when run locally with defaults) with pre-computed `file_name`, `row_number`, and filename-derived metadata (`reference_date`, `date_from`, `date_to`, `export_ts`), sorted by the group's primary key columns for tight DuckDB min/max zone maps (preserving leading zeros and Italian number formatting as `VARCHAR`).
  - **Latest-Snapshot Group View (`<group>`)**: Lightweight view filtering `<group>_all` to the most recent snapshot's `file_name`.
  - **Incremental Sync (`_csv_loaded_files`)**: Tracks file `(size, mtime_ns)` metadata in DuckDB so workspace refreshes only load new/modified CSVs and remove rows for deleted CSVs.
- **Custom SQL Views (`sql/`)**: Automatically loads and executes all `.sql` scripts in `SQL_SCRIPT_DIR` in alphabetical order (statements separated by `===` header lines), such as view/column comments in [`sql/000__comment_group_views.sql`](./sql/000__comment_group_views.sql) and `foglio_articoli_no_formule` / `foglio_articoli` from [`sql/001__compute_foglio_articoli.sql`](./sql/001__compute_foglio_articoli.sql).
- **Live Workspace Refresh**: Polls `DOWNLOAD_DIR` and `SQL_SCRIPT_DIR` every `REFRESH_INTERVAL_SEC` seconds (default `30s`) and automatically refreshes DuckDB views whenever CSV or SQL files are added, modified, or removed.
- **Built-In DuckDB UI**: Starts DuckDB's embedded web UI (`CALL start_ui_server();`) and bridges it across the internal Docker network via a lightweight TCP proxy (`0.0.0.0:4214 -> localhost:4213`), making it accessible from the host through the `front-end` Nginx reverse proxy at `http://duckdb.localhost:8080/` without publishing any extra host port.
- **Built-In Dash (`gropaul/dash`) Workbench**: Loads the `dash` DuckDB community extension (`CALL start_dash('0.0.0.0', 4200, ...);`), persists dashboards in the `dash_data` Docker volume (`/home/appuser/.duckdb/extension_data/dash`), and exposes the interactive visual SQL canvas and dashboard builder via `front-end` at `http://dash.localhost:8080/`.
- **Italian-Locale CSV Export**: `DuckDbInitializer.exportViewToCsv()` streams any DuckDB view to UTF-8 `;`-delimited CSV with comma decimal separators, ISO dates (`YYYY-MM-DD`), and `Europe/Rome` timestamps.

---

## Directory Structure

```text
csv-db/
├── README.md                                  # This documentation file
├── design.md                                  # UML class diagram and OO design specification
├── requirements.txt                           # Python dependencies (duckdb==1.5.6)
├── sql/
│   ├── 000__comment_group_views.sql           # DuckDB COMMENT ON VIEW/COLUMN metadata for all group views (<group> & <group>_all)
│   ├── 001__compute_foglio_articoli.sql       # Custom DuckDB views (foglio_articoli_no_formule, foglio_articoli)
│   ├── 002__inventory_description_changes.sql # Per-article before/after description change history (inventory_description_changes)
│   └── 003__mexal_document_types.sql          # Mexal document code lookup view (mexal_document_types)
└── src/
    ├── __init__.py
    ├── main.py                                # Long-running daemon, workspace watcher, DuckDB UI & TCP proxy
    ├── DuckDbInitializer.py                   # Orchestrator for CSV view registration, SQL scripts & CSV export
    ├── SqlClient.py                           # DuckDB connection lifecycle, query & batch iteration wrapper
    ├── CsvRepository.py                       # Recursive CSV scanner, encoding detector & header reader
    ├── CsvGroup.py                            # Mexal CSV filename classification & metadata parser
    ├── CsvInfo.py                             # Immutable metadata value object for a discovered CSV
    ├── Csv2ViewTransformerFactory.py          # Validates CsvInfo and creates Csv2ViewTransformer instances
    ├── Csv2ViewTransformer.py                 # Identifier sanitizer and DuckDB group-table DDL/INSERT generator (<group>_all)
    ├── SqlScriptRepository.py                 # Discovers and splits ===-delimited .sql script files
    ├── SqlStatement.py                        # Immutable parsed SQL statement value object
    └── errors.py                              # Domain exceptions (InvalidFileName, CsvInfoNotSupported)
```

---

## Supported CSV Export Groups

| `CsvGroup` | Filename Pattern | Historical View | Latest View |
| :--- | :--- | :--- | :--- |
| `ARTICLE_ALIAS` | `alias_articles_<YYYY-MM-DD>_<HH-MM>.csv` | `alias_articles_all` | `alias_articles` |
| `ARTICLE_1_ANAGRAPHIC` | `articles_1_anag_<YYYY-MM-DD>_<HH-MM>.csv` | `articles_1_anag_all` | `articles_1_anag` |
| `ARTICLE_5_PRICES` | `articles_5_prices_<YYYY-MM-DD>_<HH-MM>.csv` | `articles_5_prices_all` | `articles_5_prices` |
| `INVENTORY` | `inventory_<YYYYMMDD>_<YYYY-MM-DD>_<HH-MM>.csv` | `inventory_all` | `inventory` |
| `WAREHOUSE_JOURNAL` | `warehouse_journal_<YYYYMMDD>_<YYYYMMDD>_<YYYY-MM-DD>_<HH-MM>.csv` | `warehouse_journal_all` | `warehouse_journal` |
| `SUPPLIERS` | `(?:fornitori\|suppliers)_<YYYY-MM-DD>_<HH-MM>.csv` | `suppliers_all` | `suppliers` |
| `ARTICLES_NATURES` | `articles_natures_<YYYY-MM-DD>_<HH-MM>.csv` | `articles_natures_all` | `articles_natures` |
| `ARTICLES_CATEGORIES` | `articles_categories_<YYYY-MM-DD>_<HH-MM>.csv` | `articles_categories_all` | `articles_categories` |

Files not matching one of the above patterns are logged and skipped without interrupting initialization.

---

## Running `csv-db`

### 1. Via Docker / Podman Compose (`analytic` Profile)

`csv-db` is assigned to the **`analytic`** Compose profile in [`docker-compose.yml`](../docker-compose.yml), so it is optional and only starts when the `analytic` profile is enabled.

#### Using `.env` + `build_and_run.sh`
Uncomment or set `COMPOSE_PROFILES=analytic` in your root `.env` file (see [`env.template`](../env.template)):

```dotenv
COMPOSE_PROFILES=analytic
```

Then run from the repository root:

```bash
./build_and_run.sh
```

Leave `COMPOSE_PROFILES` empty or commented out to run only `front-end` and `mex-puppet`.

#### Using Docker Compose Directly
```bash
# Start front-end, mex-puppet, and csv-db:
docker compose --profile analytic up --build

# Start only csv-db:
docker compose --profile analytic up --build csv-db
```

### 2. Accessing DuckDB UI & Dash

When `csv-db` is running inside Docker Compose, open either UI through `front-end`:
- **DuckDB UI (via `front-end` Nginx proxy)**: `http://duckdb.localhost:8080/`
- **Dash Data Canvas & Dashboards (via `front-end` Nginx proxy)**: `http://dash.localhost:8080/` *(automatically redirects `/` to `/?api=http` so Dash connects to the container's DuckDB HTTP server)*
*(No port is published directly on `csv-db`; only `front-end` exposes port `8080` to the host.)*

Example queries inside the DuckDB UI:
```sql
SHOW TABLES;

-- Latest computed articles sheet (from sql/001__compute_foglio_articoli.sql)
SELECT * FROM foglio_articoli LIMIT 20;

-- Latest inventory snapshot
SELECT file_name, row_number, reference_date, export_ts, "Codice_articolo", "Descrizione_articolo", "Esistenza"
FROM inventory
LIMIT 20;

-- Historical inventory across all snapshots
SELECT reference_date, COUNT(*) AS rows
FROM inventory_all
GROUP BY reference_date
ORDER BY reference_date DESC;
```

### 3. Running Locally (Without Containers)

Requires **Python 3.9+** (container uses `3.14.8`) and the dependencies in `requirements.txt`:

```bash
pip install -r csv-db/requirements.txt

# Start daemon with DuckDB UI pointing at local ./downloads:
python3 csv-db/src/main.py \
  --csv-folder ./downloads \
  --sql-script-folder ./csv-db/sql

# Run a single initialization pass and exit (no UI / no polling):
python3 csv-db/src/main.py \
  --csv-folder ./downloads \
  --sql-script-folder ./csv-db/sql \
  --once --no-ui
```

---

## Configuration Reference

All options can be configured via environment variables (used by [`docker-compose.yml`](../docker-compose.yml)) or CLI flags passed to `src/main.py`:

| Environment Variable | CLI Flag | Default | Description |
| :--- | :--- | :--- | :--- |
| `DOWNLOAD_DIR` | `--csv-folder` | `/app/files/downloads` | Directory scanned recursively for `.csv` exports (mounted from `mex_puppet_files`). |
| `SQL_SCRIPT_DIR` | `--sql-script-folder` | `/app/sql` (`csv-db/sql`) | Directory containing `===`-delimited `.sql` scripts executed in alphabetical order. |
| `DATABASE_PATH` | `--database-path` | `/app/files/duckdb/csv_db.duckdb` *(Docker)* / `:memory:` *(CLI)* | DuckDB database file path (parent directory is created automatically; or `:memory:` for in-memory tables and views). |
| `REFRESH_INTERVAL_SEC` | `--refresh-interval` | `30` | Seconds between workspace change checks (`0` disables periodic polling). |
| `RECREATE_TABLES` | `--recreate-tables` / `--no-recreate-tables` | `false` | Force full reload of all `<group>_all` tables on each refresh (`false` incrementally syncs new/modified/deleted CSVs). |
| `DUCKDB_UI_ENABLED` | `--ui` / `--no-ui` | `true` | Enable or disable the embedded DuckDB UI HTTP server. |
| `DUCKDB_UI_INTERNAL_PORT` | `--ui-port` | `4213` | Internal loopback port used by DuckDB's `ui` extension (`ui_local_port`). |
| `DUCKDB_UI_PROXY_PORT` | `--ui-proxy-port` | `4214` | Container-wide TCP proxy port forwarding to `localhost:<ui-port>` (`0` disables proxy). |
| `DASH_ENABLED` | `--dash` / `--no-dash` | `true` | Enable or disable the `gropaul/dash` DuckDB community extension HTTP server. |
| `DASH_HOST` | `--dash-host` | `0.0.0.0` | Bind host for the Dash HTTP server. |
| `DASH_PORT` | `--dash-port` | `4200` | Listen port for the Dash HTTP server. |
| `DASH_ENABLE_CORS` | `--dash-enable-cors` / `--no-dash-enable-cors` | `false` | Enable CORS headers on the Dash HTTP server. |
| `DASH_API_KEY` | `--dash-api-key` | *(empty)* | Optional API key passed to `start_dash(..., api_key=...)`. |
| *(CLI only)* | `--once` | `false` | Run one view initialization pass and exit immediately. |

---

## Notes on CPU Architecture (`duckdb==1.5.6`)

`requirements.txt` pins `duckdb==1.5.6` because DuckDB 2.x manylinux wheels require AVX2 (`x86-64-v3`) instructions and crash with `SIGILL` on older `x86-64-v2` CPUs.
