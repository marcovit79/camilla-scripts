# `csv-db` — Object-Oriented Design

This document describes the object-oriented design of the standalone **`csv-db`** Python service. Running in its own container with the shared `mex_puppet_files` volume mounted at `/app/files` (`DOWNLOAD_DIR=/app/files/downloads`), `csv-db` recursively discovers semicolon-delimited Mexal `.csv` exports, incrementally loads them into unified zone-map-sorted DuckDB group tables (`<group>_all`, tracked via `_csv_loaded_files`), registers latest-snapshot views (`<group>`) and custom SQL views from `csv-db/sql/`, and exposes the embedded **DuckDB UI** and **Dash** HTTP servers.

## Class Diagram

```mermaid
classDiagram
  class CsvInfoNotSupported {
    +string message [readOnly]
  }
  CsvInfoNotSupported --|> Exception

  class InvalidFileName {
    +string message [readOnly]
  }
  InvalidFileName --|> Exception

  class CsvGroup {
    <<enumeration>>
    +ARTICLE_ALIAS
    +ARTICLE_1_ANAGRAPHIC
    +ARTICLE_5_PRICES
    +INVENTORY
    +WAREHOUSE_JOURNAL
    +SUPPLIERS
    +ARTICLES_NATURES
    +ARTICLES_CATEGORIES

    +[static] selectGroupByFileName( string fullName ) CsvGroup
    +getGroupName() string
    +getSortColumns() string[]
    +getMetadataColumns() string[]
    +getLatestSnapshotKey( Map~string,string~ args, string fullName ) string[]
    +parseFileName( string fullName ) Map~string,string~
    +defineViewColumnsFromFileNameArgs( Map~string,string~ args ) string[]
  }
  CsvGroup ..> InvalidFileName

  class CsvInfo {
    <<immutable>>
    +string fullName
    +string fullPath
    +CsvGroup groupName
    +Map~string,string~ nameArgs
    +string[] headerNames
    +string encoding
    +bool hasTrailingDelimiter
  }
  CsvInfo ..> CsvGroup

  class CsvRepository {
    +string csvFolder [readOnly]
    +bool recursive [readOnly]
    +CsvRepository( string csvFolder, bool recursive )
    +listAllCsv() string[]
    +getCsvInfo( string csvFullName ) CsvInfo
  }
  CsvRepository ..> CsvInfo
  CsvRepository ..> CsvGroup

  class Csv2ViewTransformerFactory {
    +getViewTransformer( CsvInfo csvInfo ) Csv2ViewTransformer
  }
  Csv2ViewTransformerFactory ..> Csv2ViewTransformer
  Csv2ViewTransformerFactory ..> CsvInfo
  Csv2ViewTransformerFactory ..> CsvInfoNotSupported

  class Csv2ViewTransformer {
    +CsvInfo csvInfo [readOnly]
    +Csv2ViewTransformer( CsvInfo csvInfo )
    -sanitizeColumnName( string colName ) string
    -getSanitizedColumns() string[]
    -getSanitizedFileName() string
    -defineViewColumnsFromFileNameArgs() string[]
    +getGroupName() string
    +getGroupTableName() string
    +getGroupTableColumns() tuple[]
    +getCreateGroupTableSql() string
    +getInsertFileSql() string
  }
  Csv2ViewTransformer ..> CsvInfo
  Csv2ViewTransformer ..> CsvGroup

  class SqlClient {
    +string databasePath [readOnly]
    +DuckDBPyConnection connection [readOnly]
    +bool isConnected [readOnly]
    +SqlClient( string databasePath, DuckDBPyConnection connection )
    +connect()
    +checkConnection() bool
    +ensureConnection()
    +doSql( string statement, any args ) dict[]
    +iterQueryBatches( string statement, any args, int batchSize ) Iterator
    +close()
  }

  class SqlStatement {
    <<immutable>>
    +string description
    +string sql
  }

  class SqlScriptRepository {
    +string sqlScriptFolder [readOnly]
    +SqlScriptRepository( string sqlScriptFolder )
    +listAllSqlScript() string[]
    +getSqlScriptStatements( string sqlScriptFullName ) SqlStatement[]
  }
  SqlScriptRepository ..> SqlStatement

  class DuckDbInitializer {
    +string csvFolder [readOnly]
    +string sqlScriptFolder [readOnly]
    +string databasePath [readOnly]
    +bool recreateTables [readOnly]
    -CsvRepository csvRepository
    -SqlScriptRepository sqlScriptRepository
    -SqlClient sqlClient
    -Csv2ViewTransformerFactory transformerFactory
    +DuckDbInitializer( csvFolder, sqlScriptFolder, databasePath, connection, recreateTables )
    +updateTablesFromFiles()
    +exportViewToCsv( string viewName, string outputCsvPath, int batchSize ) string
    -syncGroupTable( CsvGroup csvGroup, CsvInfo[] csvFiles )
    -createMostRecentDataGroupView( CsvGroup csvGroup, CsvInfo[] csvFiles )
    -cleanupRemovedGroups( Set~string~ activeGroupNames )
    -executeAllSqlScripts()
  }
  DuckDbInitializer ..> CsvRepository
  DuckDbInitializer ..> SqlClient
  DuckDbInitializer ..> Csv2ViewTransformerFactory
  DuckDbInitializer ..> SqlScriptRepository

  class TcpLoopbackProxy {
    -string listenHost
    -int listenPort
    -int targetPort
    +TcpLoopbackProxy( int listenPort, int targetPort, string listenHost )
    +start()
    +stop()
  }

  class MainDaemon {
    <<module main.py>>
    +compute_workspace_fingerprint( csv_folder, sql_script_folder ) tuple
    +parse_args( argv ) Namespace
    +main( argv )
  }
  MainDaemon ..> DuckDbInitializer
  MainDaemon ..> TcpLoopbackProxy
```

---

## Class, Field, and Method Descriptions

### 1. Domain Exceptions (`errors.py`)
- **`InvalidFileName`**: Thrown when a `.csv` filename does not match any known Mexal export naming convention or contains invalid date/time tokens.
- **`CsvInfoNotSupported`**: Thrown by `Csv2ViewTransformerFactory` when a `CsvInfo` object has an unsupported group or empty headers.

### 2. `CsvGroup` (`CsvGroup.py`)
Enumeration representing the supported Mexal CSV export categories:
- `ARTICLE_ALIAS` (`alias_articles_<YYYY-MM-DD>_<HH-MM>.csv` -> `alias_articles`)
- `ARTICLE_1_ANAGRAPHIC` (`articles_1_anag_<YYYY-MM-DD>_<HH-MM>.csv` -> `articles_1_anag`)
- `ARTICLE_5_PRICES` (`articles_5_prices_<YYYY-MM-DD>_<HH-MM>.csv` -> `articles_5_prices`)
- `INVENTORY` (`inventory_<YYYYMMDD>_<YYYY-MM-DD>_<HH-MM>.csv` -> `inventory`)
- `WAREHOUSE_JOURNAL` (`warehouse_journal_<YYYYMMDD>_<YYYYMMDD>_<YYYY-MM-DD>_<HH-MM>.csv` -> `warehouse_journal`)
- `SUPPLIERS` (`(?:fornitori|suppliers)_<YYYY-MM-DD>_<HH-MM>.csv` -> `suppliers`)
- `ARTICLES_NATURES` (`articles_natures_<YYYY-MM-DD>_<HH-MM>.csv` -> `articles_natures`)
- `ARTICLES_CATEGORIES` (`articles_categories_<YYYY-MM-DD>_<HH-MM>.csv` -> `articles_categories`)

Validates filenames, parses `reference_date` / `date_from` / `date_to` / `export_ts` metadata, computes latest-snapshot sort keys, and generates DuckDB SQL projection expressions for synthetic metadata columns.

### 3. `CsvInfo` (`CsvInfo.py`)
Immutable value object storing `fullName`, `fullPath`, `groupName`, `nameArgs`, `headerNames`, detected `encoding` (`utf-8` or `cp1252`), and `hasTrailingDelimiter`.

### 4. `CsvRepository` (`CsvRepository.py`)
Recursively scans `csvFolder` (skipping `tmp/` and hidden directories), detects file encoding (`utf-8` with fallback to `cp1252`), parses the `;`-delimited header line (handling trailing delimiters), and returns `CsvInfo` objects.

### 5. `Csv2ViewTransformer` & `Csv2ViewTransformerFactory`
Validates `CsvInfo` metadata, sanitizes SQL identifiers (avoiding collisions with `file_name`, `row_number`, `reference_date`, `date_from`, `date_to`, `export_ts`), and generates:
- `CREATE TABLE IF NOT EXISTS "<group>_all" (...)`: Physical table schema with metadata columns (`file_name VARCHAR`, `row_number BIGINT`, group-specific filename metadata such as `reference_date`, `date_from`, `date_to`, `export_ts` as `VARCHAR`) and sanitized `VARCHAR` CSV columns.
- `INSERT INTO "<group>_all" BY NAME SELECT ... FROM read_csv(...)`: Loads each CSV file directly into its unified group table with pre-computed `row_number` and filename-derived metadata.

### 6. `SqlClient` (`SqlClient.py`)
Manages a DuckDB connection (`:memory:`, a `.duckdb` file, or an externally injected `duckdb.DuckDBPyConnection`), provides `doSql()` for dictionary results and `iterQueryBatches()` for streaming large exports, and only closes connections it owns.

### 7. `SqlScriptRepository` & `SqlStatement`
Scans `SQL_SCRIPT_DIR` (default `csv-db/sql/`) for `.sql` files in alphabetical order and splits statements on `===` section delimiter lines.

### 8. `DuckDbInitializer` (`DuckDbInitializer.py`)
Orchestrates:
1. Recursive CSV discovery (skipping `tmp/`, hidden directories, and non-CSV/RTF files) grouped by `CsvGroup`.
2. Incremental synchronization into unified physical `<group>_all` tables (tracked via `_csv_loaded_files` using `(file_size, mtime_ns)`), dynamic schema evolution (`ADD COLUMN IF NOT EXISTS`), zone-map sorting by `CsvGroup.getSortColumns()`, and latest-snapshot `<group>` view creation.
3. Cleanup of any groups whose CSV files were removed.
4. Alphabetical execution of custom SQL scripts (`sql/*.sql`) once at least one CSV group is registered.
5. Italian-locale UTF-8 `;`-delimited CSV export via `exportViewToCsv()`.

### 9. Standalone Daemon & UI Server (`main.py`)
- Opens a long-lived DuckDB connection (`DATABASE_PATH`, `/app/files/duckdb/csv_db.duckdb` in Docker Compose or `:memory:` by default on the CLI), creating the parent directory if needed.
- Performs an initial `DuckDbInitializer.updateTablesFromFiles()` pass on startup.
- Starts DuckDB's built-in UI server (`SET ui_local_port = 4213; CALL start_ui_server();`) and launches `TcpLoopbackProxy` (`0.0.0.0:4214 -> localhost:4213`) so `front-end`'s Nginx (`http://duckdb.localhost:8080/`) can reach DuckDB's loopback-only HTTP server over the internal Docker network without publishing a separate host port.
- Loads the `gropaul/dash` community extension (`LOAD dash; CALL start_dash('0.0.0.0', 4200, ...);`) on the same DuckDB connection so Dash queries the same live CSV/SQL views and is reachable through `front-end`'s Nginx at `http://dash.localhost:8080/`.
- Polls `DOWNLOAD_DIR` and `SQL_SCRIPT_DIR` every `REFRESH_INTERVAL_SEC` seconds (default `30`), re-running `updateTablesFromFiles()` whenever files are added, modified, or removed.
- Handles `SIGTERM`/`SIGINT` cleanly by stopping the TCP proxy, calling `CALL stop_dash();` and `CALL stop_ui_server();`, and closing the DuckDB connection.

---

## Container & Runtime Configuration

| Environment Variable | CLI Flag | Default | Description |
| :--- | :--- | :--- | :--- |
| `DOWNLOAD_DIR` | `--csv-folder` | `/app/files/downloads` | Shared `mex_puppet_files` volume downloads path scanned recursively for `.csv` files. |
| `SQL_SCRIPT_DIR` | `--sql-script-folder` | `/app/sql` (`csv-db/sql`) | Directory containing custom `.sql` scripts executed after CSV view registration. |
| `DATABASE_PATH` | `--database-path` | `/app/files/duckdb/csv_db.duckdb` *(Docker)* / `:memory:` *(CLI)* | DuckDB database path (`.duckdb` file path or `:memory:`). |
| `REFRESH_INTERVAL_SEC` | `--refresh-interval` | `30` | Polling interval (seconds) for detecting CSV/SQL changes (`0` disables polling). |
| `RECREATE_TABLES` | `--recreate-tables` / `--no-recreate-tables` | `false` | Force full reload of all `<group>_all` tables on refresh (`false` incrementally syncs new/modified/deleted CSVs). |
| `DUCKDB_UI_ENABLED` | `--ui` / `--no-ui` | `true` | Enable or disable the embedded DuckDB UI HTTP server. |
| `DUCKDB_UI_INTERNAL_PORT` | `--ui-port` | `4213` | Internal loopback port used by DuckDB's `ui` extension (`ui_local_port`). |
| `DUCKDB_UI_PROXY_PORT` | `--ui-proxy-port` | `4214` | Container-wide TCP proxy port forwarding to `localhost:<ui-port>` (`0` disables). |
| `DASH_ENABLED` | `--dash` / `--no-dash` | `true` | Enable or disable the `gropaul/dash` HTTP server. |
| `DASH_HOST` | `--dash-host` | `0.0.0.0` | Bind host for the Dash HTTP server. |
| `DASH_PORT` | `--dash-port` | `4200` | Listen port for the Dash HTTP server. |
| `DASH_ENABLE_CORS` | `--dash-enable-cors` / `--no-dash-enable-cors` | `false` | Enable CORS headers on the Dash HTTP server. |
| `DASH_API_KEY` | `--dash-api-key` | *(empty)* | Optional API key for the Dash HTTP server. |
