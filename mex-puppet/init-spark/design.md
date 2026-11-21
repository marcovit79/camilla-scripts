# `init-spark` — Object-Oriented Design

This document describes the object-oriented design of a python script connecting to the Apache 
Spark SQL Thrift Server over HiveServer2, discovering semicolon-delimited Mexal `.csv` exports 
in the shared download folder, creating per-file `EXTERNAL TABLE`s (`ext_*`), per-file enriched 
`VIEW`s (`v_*`), and group-level `VIEW`s. Introduce strong typing, filename metadata extraction, 
and separation of concerns.

## Class Diagram

```mermaid
classDiagram
  class CsvInfoNotSupported {
    +string message [readOnly]
  }
  CsvInfoNotSupported --|> Error
  class InvalidFileName {
    +string message [readOnly]
  }
  InvalidFileName --|> Error

  class CsvGroup {
    <<enumeration>>
    +ARTICLE_ALIAS
    +ARTICLE_1_ANAGRAPHIC
    +ARTICLE_5_PRICES
    +INVENTORY
    +SUPPLIERS

    +[static] selectGroupByFileName( string fullName ) CsvGroup
    +getGroupName() string
    +parseFileName( string fullName ) Map&lt;string,string&gt; throws InvalidFileName
    +defineViewColumnsFromFileNameArgs( Map&lt;string,string&gt; args ) string[]
  }
  CsvGroup ..> InvalidFileName

  class CsvInfo {
    <<immutable>>
    +string fullName
    +string fullPath
    +CsvGroup groupName
    +Map&lt;string,string&gt; nameArgs
    +string[] headerNames
  }
  CsvInfo ..> CsvGroup

  class CsvRepository {
    +string csvFolder [readOnly]
    +CsvRepository( string csvFolder )
    +listAllCsv() string[]
    +getCsvInfo( string csvFullName ) CsvInfo
  }
  CsvRepository ..> CsvInfo
  CsvRepository ..> CsvGroup
 
  class Csv2ViewTransformerFactory {
    +getViewTransformer( CsvInfo csvInfo) Csv2ViewTransformer throws CsvInfoNotSupported
  }
  Csv2ViewTransformerFactory ..> Csv2ViewTransformer
  Csv2ViewTransformerFactory ..> CsvInfo
  Csv2ViewTransformerFactory ..> CsvInfoNotSupported
 
  class Csv2ViewTransformer {
    +CsvInfo csvInfo [readOnly]
    +Csv2ViewTransformer( CsvInfo csvInfo )
    -sanitizeColumnName( string colName ) string
    -getSanitizedFileName() string
    -defineViewColumnsFromFileNameArgs() string[]

    +getSanitizedSingleFileTableName() string
    +getSanitizedSingleFileViewName() string
    +getSingleFileExternalTableSql() string
    +getSingleFileViewSql() string
    +getGroupName() string
  }
  Csv2ViewTransformer ..> CsvInfo
  Csv2ViewTransformer ..> CsvGroup
 
  class SqlClient {
    +string serverUrl [readOnly]
    +bool isConnected [readOnly]
    +SqlClient( string serverUrl )
    +connect()
    +ensureConnection()
    +checkConnection() bool
    +doSql( string statement, any[] args ) dictionary[]
  }

  class SparkInitializer {
    +string csvFolder [readOnly]
    +string sqlScriptFolder [readOnly]
    +string connectionUrl [readOnly]
    +bool recreateTables [readOnly]
    -CsvRepository csvRepository
    -SqlClient sqlClient
    -Csv2ViewTransformerFactory transformerFactory
    -SqlScriptRepository sqlScriptRepository

    -parseArguments( args )
    -initCsvRepository( string csvFolder )
    -initSqlScriptRepository( string sqlScriptFolder )
    -initSqlClient( string connectionUrl )
    -initTransformerFactory()

    +main()
    -tableExists( string tableName ) bool
    -createSingleFileTableAndView( CsvInfo csvInfo )
    -createUnionAllGroupView( CsvGroup csvGroup, CsvInfo[] csvFiles )
    -createMostRecentDataGroupView( CsvGroup csvGroup, CsvInfo[] csvFiles )
    -executeAllSqlScripts()
  }
  SparkInitializer ..> CsvRepository
  SparkInitializer ..> SqlClient
  SparkInitializer ..> Csv2ViewTransformerFactory
  SparkInitializer ..> SqlScriptRepository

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

```

---

## Class, Field, and Method Descriptions

### 1. Domain Exceptions (`InvalidFileName`, `CsvInfoNotSupported`)

#### `InvalidFileName` (extends `Error`)
Thrown when a `.csv` file in the download directory does not match any known Mexal export 
naming convention or contains malformed date/timestamp tokens.
- **Fields**:
  - `+message: string [readOnly]`: Detailed description of the filename validation failure
     (including the offending filename and expected pattern).

#### `CsvInfoNotSupported` (extends `Error`)
Thrown by `Csv2ViewTransformerFactory` when a given `CsvInfo` (or its `CsvGroup`) is not supported 
or cannot be transformed.
- **Fields**:
  - `+message: string [readOnly]`: Explanation of why the given `CsvInfo` cannot be transformed
    into Spark SQL DDL statements.

---

### 2. `CsvGroup` (`<<enumeration>>`)

Enumeration representing the logical categories of CSV archives exported by `mex-automator`. 

- **Enumeration Constants**:
  - `+ARTICLE_ALIAS`: Article alias and barcode exports (e.g., `alias_articles_2026-11-08_12-34.csv` $\rightarrow$ group `alias_articles`).
  - `+ARTICLE_1_ANAGRAPHIC`: Article master data exports (e.g., `articles_1_anag_2026-11-08_10-10.csv` $\rightarrow$ group `articles_1_anag`).
  - `+ARTICLE_5_PRICES`: Article price list exports (e.g., `articles_5_prices_2026-11-08_10-10.csv` $\rightarrow$ group `articles_5_prices`).
  - `+INVENTORY`: Warehouse inventory exports converted from RTF (e.g., `inventory_20260801_2026-11-06_22-31.csv` $\rightarrow$ group `inventory`).
  - `+SUPPLIERS`: Supplier chart-of-accounts exports (e.g., `fornitori_2026-11-10_00-46.csv` $\rightarrow$ group `suppliers` / `fornitori`).
- **Methods**:
  - `+[static] selectGroupByFileName(fullName: string): CsvGroup`: Inspects `fullName` and resolves 
    the matching `CsvGroup` enum constant based on its prefix/pattern. Throws `InvalidFileName` if 
    the filename does not match any supported group.
  - `+getGroupName(): string`: Returns the sanitized lowercase SQL identifier for the group (e.g., 
    `"alias_articles"`, `"articles_1_anag"`, `"articles_5_prices"`, `"inventory"`, `"suppliers"`), 
    used as the base name for unified group views.
  - `+parseFileName(fullName: string): Map<string, string> throws InvalidFileName`: Extracts 
    structured metadata tokens embedded in `fullName` via regular expressions—such as the 
    export timestamp (`YYYY-MM-DD_HH-MM`) for all groups and the inventory reference date 
    (`YYYYMMDD`) for `INVENTORY`—and returns them as a key-value map. Throws `InvalidFileName` 
    if regex parsing fails.
  - `+defineViewColumnsFromFileNameArgs(args: Map<string, string>): string[]`: Converts the parsed
    filename arguments (`args`) into SQL projection expressions (for example, 
    `'2026-08-01' AS reference_date` or `'2026-11-06 22:31' AS export_ts`) to be included as 
    synthetic metadata columns in the per-file view.

---

### 3. `CsvInfo` (`<<immutable>>`)

Immutable value object holding all discovered filesystem and header metadata for a single exported `.csv` file.

- **Fields**:
  - `+fullName: string`: The filename with extension (e.g., `"inventory_20260801_2026-11-06_22-31.csv"`).
  - `+fullPath: string`: The absolute filesystem path to the CSV file (e.g.,
    `"/app/downloaded/inventory_20260801_2026-11-06_22-31.csv"`), used in the `LOCATION` clause 
    of `CREATE EXTERNAL TABLE`.
  - `+groupName: CsvGroup`: The `CsvGroup` enum value classifying this file.
  - `+nameArgs: Map<string, string>`: Metadata key-value pairs extracted from `fullName` by 
    `CsvGroup.parseFileName()` (e.g., reference date, export timestamp).
  - `+headerNames: string[]`: Ordered list of raw column names parsed from the first semicolon-delimited 
    (`;`) line of the CSV file (ignoring any empty trailing column caused by a trailing semicolon).

---

### 4. `CsvRepository`

Data-access component responsible for scanning the shared download directory (`DOWNLOAD_DIR`) and 
constructing `CsvInfo` metadata objects from physical files on disk.

- **Fields**:
  - `+csvFolder: string [readOnly]`: Path to the root directory scanned for `.csv` files.
- **Constructors**:
  - `+CsvRepository(csvFolder: string)`: Initializes the repository bound to the specified `csvFolder` directory.
- **Methods**:
  - `+listAllCsv(): string[]`: Lists all regular files in `csvFolder` whose 
    filenames end with `.csv` (case-insensitive, sorted alphabetically).
  - `+getCsvInfo(csvFullName: string): CsvInfo`: Opens the specified CSV file inside `csvFolder`
    (`encoding="utf-8", errors="replace"`), reads the first header line, splits it on `;` 
    (stripping trailing empty columns), resolves the `CsvGroup` and `nameArgs` from `csvFullName`, 
    and returns a populated immutable `CsvInfo` instance.

---

### 5. `Csv2ViewTransformerFactory`

Factory class that validates `CsvInfo` objects and instantiates `Csv2ViewTransformer` instances 
for `SparkInitializer`.

- **Methods**:
  - `+getViewTransformer(csvInfo: CsvInfo): Csv2ViewTransformer throws CsvInfoNotSupported`: 
    Validates that `csvInfo` and its `csvInfo.groupName` are supported and returns a new 
    `Csv2ViewTransformer(csvInfo)` instance. Throws `CsvInfoNotSupported` if `csvInfo` belongs to 
    an unsupported group or has invalid metadata.

---

### 6. `Csv2ViewTransformer`

Concrete class responsible for identifier sanitization and generating the Spark SQL DDL 
statements (`CREATE EXTERNAL TABLE` and per-file `CREATE OR REPLACE VIEW`) for a single `CsvInfo`
object, delegating group-specific column projections to `CsvGroup`.

- **Fields**:
  - `+csvInfo: CsvInfo [readOnly]`: Reference to the immutable `CsvInfo` instance being transformed.
- **Constructors**:
  - `+Csv2ViewTransformer(csvInfo: CsvInfo)`: Initializes the transformer bound to the given `csvInfo` metadata object.
- **Private Helper Methods**:
  - `-sanitizeColumnName(colName: string): string`: Sanitizes a raw CSV header name into a valid 
    Spark SQL identifier (replaces non-alphanumeric characters with `_`, strips leading/trailing 
    `_`, defaults empty strings to `"col"`, prefixes leading digits with `_`, and resolves 
    duplicate column names or collisions with reserved columns `file_name` and `row_number` 
    by appending `_2`, `_3`, etc.).
  - `-getSanitizedFileName(): string`: Strips the `.csv` extension from `csvInfo.fullName` 
    and returns the lowercase sanitized identifier (`<file_id>`).
  - `-defineViewColumnsFromFileNameArgs(): string[]`: Returns the list of SQL select expressions 
    derived from `csvInfo.nameArgs` by delegating to 
    `csvInfo.groupName.defineViewColumnsFromFileNameArgs(csvInfo.nameArgs)`.
- **Public Methods**:
  - `+getSanitizedSingleFileTableName(): string`: Returns the Spark SQL external table name 
    for the file: `ext_<file_id>` (e.g., `ext_inventory_20260801_2026_11_06_22_31`).
  - `+getSanitizedSingleFileViewName(): string`: Returns the Spark SQL per-file view name: 
    `v_<file_id>` (e.g., `v_inventory_20260801_2026_11_06_22_31`).
  - `+getSingleFileExternalTableSql(): string`: Generates the `CREATE EXTERNAL TABLE` DDL 
    statement with all sanitized CSV columns defined as `STRING`, `USING csv`, 
    `OPTIONS (sep ';', header 'true')`, and `LOCATION '<csvInfo.fullPath>'`.
  - `+getSingleFileViewSql(): string`: Generates the `SELECT` query (or `CREATE OR REPLACE VIEW` DDL) 
    for `v_<file_id>` that prepends:
    1. `'<escaped_fullName>' AS file_name`
    2. `ROW_NUMBER() OVER (ORDER BY monotonically_increasing_id()) AS row_number`
    3. Any additional filename-derived metadata columns from `defineViewColumnsFromFileNameArgs()`
    4. All columns from `ext_<file_id>`.
  - `+getGroupName(): string`: Returns the logical group name (`csvInfo.groupName.getGroupName()`) 
    to which this file's view belongs.

---

### 7. `SqlClient`

Wrapper around the HiveServer2 connection (`pyhive.hive`) that manages connection retries, health 
checks, and SQL execution against the Spark Thrift Server.

- **Fields**:
  - `+serverUrl: string [readOnly]`: The target HiveServer2 endpoint (e.g., `localhost:10000`).
  - `+isConnected: bool [readOnly]`: Indicates whether the client currently holds an open connection
    to the Spark Thrift Server.
- **Constructors**:
  - `+SqlClient(serverUrl: string)`: Initializes the SQL client configured to connect to `serverUrl` 
    (with `isConnected` initially set to `false`).
- **Methods**:
  - `+connect()`: Connects to `serverUrl` (`auth="NONE"`), polling every 2 seconds up to 
    `WAIT_TIMEOUT_SEC` (default `120s`) until the Spark Thrift Server accepts connections 
    (matching `connect_to_thrift_server()` in `init_spark.py`).
  - `+ensureConnection()`: Verifies connection health via `checkConnection()` and automatically 
    calls `connect()` if not connected.
  - `+checkConnection(): bool`: Tests whether the underlying HiveServer2 connection/cursor is 
    active and usable.
  - `+doSql(statement: string, args: any[]): dictionary[]`: Ensures an active connection, executes 
    `statement` (with optional parameters `args`), and returns any result set formatted as a list of 
    row dictionaries.

---

### 8. `SparkInitializer`

Main application orchestrator and CLI entry point that coordinates CSV discovery, DDL generation, 
view registration, and custom SQL script execution in Spark.

- **Fields**:
  - `+csvFolder: string [readOnly]`: Path to the directory containing exported CSV files (from 
    CLI args `--csv-folder` or `DOWNLOAD_DIR`, default `/app/downloaded`).
  - `+sqlScriptFolder: string [readOnly]`: Path to the directory containing `.sql` script files 
    (from CLI args `--sql-script-folder` or `SQL_SCRIPT_DIR`, default `<init-spark>/sql` / `/opt/spark/scripts/sql`).
  - `+connectionUrl: string [readOnly]`: Spark Thrift Server connection URL (from CLI args 
    `--connection-url` or `SPARK_HOST`/`SPARK_PORT`, default `localhost:10000`).
  - `+recreateTables: bool [readOnly]`: Controls whether existing external tables and per-file views 
    are dropped and recreated (`--recreate-tables`, default `true`) or preserved if they already exist 
    (`--no-recreate-tables` / `--skip-existing-tables` or `RECREATE_TABLES=false`).
  - `-csvRepository: CsvRepository`: Internal repository instance used to list and inspect 
    CSV files.
  - `-sqlScriptRepository: SqlScriptRepository`: Internal repository instance used to list and parse 
    `.sql` script files.
  - `-sqlClient: SqlClient`: Internal SQL client used to run DDL/SQL statements 
    against Spark.
  - `-transformerFactory: Csv2ViewTransformerFactory`: Internal factory used to build 
    `Csv2ViewTransformer` instances per `CsvInfo`.
- **Methods**:
  - `-parseArguments(args)`: Reads command-line arguments (`--csv-folder`, `--sql-script-folder`, 
    `--connection-url`, `--recreate-tables`, `--no-recreate-tables` / `--skip-existing-tables`) and 
    environment variables (`DOWNLOAD_DIR`, `SQL_SCRIPT_DIR`, `SPARK_HOST`, `SPARK_PORT`, 
    `RECREATE_TABLES`, `WAIT_TIMEOUT_SEC`) to configure `csvFolder`, `sqlScriptFolder`, 
    `connectionUrl`, and `recreateTables`.
  - `-initCsvRepository(csvFolder: string)`: Instantiates `new CsvRepository(csvFolder)` and 
    assigns it to `this.csvRepository`.
  - `-initSqlScriptRepository(sqlScriptFolder: string)`: Instantiates `new SqlScriptRepository(sqlScriptFolder)` 
    and assigns it to `this.sqlScriptRepository`.
  - `-initSqlClient(connectionUrl: string)`: Instantiates `new SqlClient(connectionUrl)`, assigns 
    it to `this.sqlClient`, and establishes the connection to the Spark Thrift Server.
  - `-initTransformerFactory()`: Initializes `this.transformerFactory`.
  - `-tableExists(tableName: string): bool`: Queries Spark SQL (`SHOW TABLES LIKE '<tableName>'`) 
    to check whether a table or view already exists.
  - `+main()`: Executes the end-to-end initialization workflow:
    1. Parses arguments and initializes `csvRepository`, `sqlScriptRepository`, `sqlClient`, and `transformerFactory`.
    2. Calls `csvRepository.listAllCsv()` and builds a `CsvInfo` instance for each valid 
       non-empty `.csv` file via `csvRepository.getCsvInfo()`.
    3. Invokes `createSingleFileTableAndView(csvInfo)` for every discovered file.
    4. Groups the processed `CsvInfo` objects by their `CsvGroup` and invokes both 
       `createUnionAllGroupView()` and `createMostRecentDataGroupView()` for each group.
    5. Calls `executeAllSqlScripts()` to run all `.sql` scripts in alphabetical order (even if no CSV files were found).
  - `-createSingleFileTableAndView(csvInfo: CsvInfo)`: Obtains a `Csv2ViewTransformer` from 
    `transformerFactory`. If `recreateTables` is `false` and `tableExists()` returns `true`, skips 
    dropping/recreating the existing table (and view); otherwise drops any prior external table 
    (`DROP TABLE IF EXISTS <Csv2ViewTransformer::getSanitizedSingleFileTableName()>`), 
    creates the external table via `getSingleFileExternalTableSql()`, and creates/replaces the 
    per-file view `v_<file_id>` via `getSingleFileViewSql()`.
  - `-createUnionAllGroupView(csvGroup: CsvGroup, csvFiles: CsvInfo[])`: Creates or replaces 
    a unified group view named `<csvGroup.getGroupName()>_all` (e.g., `alias_articles_all`, 
    `articles_1_anag_all`, `articles_5_prices_all`, `inventory_all`, `suppliers_all`) combining 
    all per-file views (`SELECT * FROM v_<file_id>`) in `csvFiles` with `UNION ALL`, allowing 
    historical queries across all exported snapshots of `csvGroup`.
  - `-createMostRecentDataGroupView(csvGroup: CsvGroup, csvFiles: CsvInfo[])`: Selects the 
    `CsvInfo` in `csvFiles` with the latest `reference_date` and `export_ts` extraction timestamp, 
    and creates or replaces a group view named `<csvGroup.getGroupName()>` (e.g., `alias_articles`, 
    `articles_1_anag`, `articles_5_prices`, `inventory`, `suppliers`) as an alias (`SELECT * FROM v_<latest_file_id>`) 
    for the most recent snapshot.
  - `-executeAllSqlScripts()`: Discovers all `.sql` files via `sqlScriptRepository.listAllSqlScript()` 
    in alphabetical order, loads each file's `SqlStatement[]` via `getSqlScriptStatements()`, and 
    executes each statement sequentially through `sqlClient.doSql()`. Fails fast and aborts immediately 
    upon the first SQL execution error.

---

### 9. `SqlStatement` (`<<immutable>>`)

Immutable value object representing a single executable SQL statement parsed from a `.sql` script file.

- **Fields**:
  - `+description: string`: Optional human-readable label extracted from the `===` separator line 
    preceding the statement (trimmed; empty string if none).
  - `+sql: string`: The executable SQL statement text (trimmed, with trailing `;` removed for 
    Spark Thrift Server / HiveServer2 compatibility).

---

### 10. `SqlScriptRepository`

Data-access component responsible for scanning the SQL script directory (`SQL_SCRIPT_DIR`) and 
parsing `.sql` files into ordered lists of `SqlStatement` objects.

- **Fields**:
  - `+sqlScriptFolder: string [readOnly]`: Path to the root directory scanned for `.sql` script files.
- **Constructors**:
  - `+SqlScriptRepository(sqlScriptFolder: string)`: Initializes the repository bound to the specified 
    `sqlScriptFolder` directory.
- **Methods**:
  - `+listAllSqlScript(): string[]`: Lists all regular files in `sqlScriptFolder` whose filenames 
    end with `.sql` (case-insensitive, sorted alphabetically).
  - `+getSqlScriptStatements(sqlScriptFullName: string): SqlStatement[]`: Opens the specified `.sql` 
    file (`encoding="utf-8-sig", errors="replace"`), splits statements on lines starting with `===` 
    (capturing the remainder of each separator line as `description`), skips empty blocks, strips 
    trailing semicolons, and returns the ordered list of `SqlStatement` instances.
