"""DuckDbInitializer orchestrator for discovering Mexal CSV exports, loading unified in-memory DuckDB group tables, and registering views."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import math
import os
from typing import Any
from zoneinfo import ZoneInfo

import duckdb

from Csv2ViewTransformerFactory import Csv2ViewTransformerFactory
from CsvGroup import CsvGroup
from CsvInfo import CsvInfo
from CsvRepository import CsvRepository
from SqlClient import SqlClient
from SqlScriptRepository import SqlScriptRepository
from errors import CsvInfoNotSupported, InvalidFileName


class DuckDbInitializer:
  """
  Main orchestrator and CLI entry point that coordinates recursive CSV discovery,
  incremental loading into unified sorted DuckDB group tables (`<group>_all`),
  latest-snapshot view registration (`<group>`), and custom SQL script execution.
  """

  ITALY_TIMEZONE = ZoneInfo("Europe/Rome")
  METADATA_TABLE = "_csv_loaded_files"

  def __init__(
    self,
    csvFolder: str | None = None,
    sqlScriptFolder: str | None = None,
    databasePath: str | None = None,
    connection: duckdb.DuckDBPyConnection | None = None,
    recreateTables: bool | None = None,
  ):
    self._connection = connection
    self._csvFolder = ""
    self._sqlScriptFolder = os.environ.get(
      "SQL_SCRIPT_DIR",
      os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "sql",
      ),
    )
    self._databasePath = ":memory:"
    self._recreateTables = False
    self._csvRepository: CsvRepository | None = None
    self._sqlScriptRepository: SqlScriptRepository | None = None
    self._sqlClient: SqlClient | None = None
    self._transformerFactory: Csv2ViewTransformerFactory | None = None

    if csvFolder is not None:
      self._csvFolder = csvFolder
    if sqlScriptFolder is not None:
      self._sqlScriptFolder = sqlScriptFolder
    if databasePath is not None:
      self._databasePath = databasePath
    if recreateTables is not None:
      self._recreateTables = bool(recreateTables)

  @property
  def csvFolder(self) -> str:
    return self._csvFolder

  @property
  def sqlScriptFolder(self) -> str:
    return self._sqlScriptFolder

  @property
  def databasePath(self) -> str:
    return self._databasePath

  @property
  def connectionUrl(self) -> str:
    """Backwards-compatible alias for `databasePath`."""
    return self._databasePath

  @property
  def recreateTables(self) -> bool:
    return self._recreateTables

  def _initCsvRepository(self, csvFolder: str) -> None:
    """Instantiates CsvRepository(csvFolder) and assigns it to `self._csvRepository`."""
    self._csvRepository = CsvRepository(csvFolder, recursive=True)

  initCsvRepository = _initCsvRepository

  def _initSqlScriptRepository(self, sqlScriptFolder: str) -> None:
    """Instantiates SqlScriptRepository(sqlScriptFolder) and assigns it to `self._sqlScriptRepository`."""
    self._sqlScriptRepository = SqlScriptRepository(sqlScriptFolder)

  initSqlScriptRepository = _initSqlScriptRepository

  def _initSqlClient(self, databasePath: str) -> None:
    """
    Instantiates SqlClient(databasePath, connection=self._connection), assigns
    it to `self._sqlClient`, and ensures the DuckDB connection is open.
    """
    self._sqlClient = SqlClient(databasePath=databasePath, connection=self._connection)
    self._sqlClient.connect()

  initSqlClient = _initSqlClient

  def _initTransformerFactory(self) -> None:
    """Initializes `self._transformerFactory`."""
    self._transformerFactory = Csv2ViewTransformerFactory()

  initTransformerFactory = _initTransformerFactory

  def _getRelationType(self, relationName: str) -> str | None:
    """
    Returns 'BASE TABLE' or 'VIEW' if `relationName` exists in the current
    DuckDB catalog and schema, or None if it does not exist.
    """
    rows = self._sqlClient.doSql(
      """
      SELECT table_type
      FROM information_schema.tables
      WHERE table_catalog = current_database()
        AND table_schema = current_schema()
        AND lower(table_name) = lower(?)
      LIMIT 1
      """,
      [relationName],
    )
    if not rows:
      return None
    return str(rows[0].get("table_type") or "")

  def _getTableColumns(self, tableName: str) -> dict[str, str]:
    """
    Returns `{lower_col_name: actual_col_name}` for `tableName` in the current
    DuckDB catalog and schema.
    """
    rows = self._sqlClient.doSql(
      """
      SELECT column_name
      FROM information_schema.columns
      WHERE table_catalog = current_database()
        AND table_schema = current_schema()
        AND lower(table_name) = lower(?)
      ORDER BY ordinal_position
      """,
      [tableName],
    )
    return {
      str(row["column_name"]).lower(): str(row["column_name"])
      for row in rows
      if row.get("column_name") is not None
    }

  def _tableExists(self, tableName: str) -> bool:
    """
    Checks whether a table or view with `tableName` already exists in DuckDB.
    """
    return self._getRelationType(tableName) is not None

  tableExists = _tableExists

  def _dropRelationIfExists(self, relationName: str) -> None:
    """
    Drops an existing table or view safely according to its catalog type.
    """
    rel_type = self._getRelationType(relationName)
    if rel_type == "VIEW":
      self._sqlClient.doSql(f'DROP VIEW IF EXISTS "{relationName}"')
    elif rel_type is not None:
      self._sqlClient.doSql(f'DROP TABLE IF EXISTS "{relationName}"')

  def _execute_view_sql(self, view_name: str, select_sql: str) -> None:
    """
    Creates or replaces a DuckDB view (dropping any conflicting table of the
    same name if present).
    """
    if self._getRelationType(view_name) == "BASE TABLE":
      self._sqlClient.doSql(f'DROP TABLE IF EXISTS "{view_name}"')
    self._sqlClient.doSql(f'CREATE OR REPLACE VIEW "{view_name}" AS\n{select_sql}')

  @staticmethod
  def _getFileFingerprint(fullPath: str) -> tuple[int, int] | None:
    """Returns `(st_size, st_mtime_ns)` for `fullPath`, or None if unavailable."""
    try:
      st = os.stat(fullPath)
      return (st.st_size, st.st_mtime_ns)
    except OSError:
      return None

  def _ensureMetadataTable(self) -> None:
    """
    Ensures the `_csv_loaded_files` tracking table exists in DuckDB for
    incremental CSV ingestion and stale file cleanup.
    """
    self._sqlClient.doSql(
      f"""
      CREATE TABLE IF NOT EXISTS "{self.METADATA_TABLE}" (
        "file_name" VARCHAR PRIMARY KEY,
        "group_name" VARCHAR,
        "full_path" VARCHAR,
        "file_size" BIGINT,
        "mtime_ns" BIGINT,
        "reference_date" VARCHAR,
        "date_from" VARCHAR,
        "date_to" VARCHAR,
        "export_ts" VARCHAR,
        "loaded_at" TIMESTAMP
      )
      """
    )
    existing_cols = self._getTableColumns(self.METADATA_TABLE)
    for col_name in ("date_from", "date_to"):
      if col_name not in existing_cols:
        self._sqlClient.doSql(
          f'ALTER TABLE "{self.METADATA_TABLE}" ADD COLUMN IF NOT EXISTS "{col_name}" VARCHAR'
        )

  def _syncGroupTable(
    self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]
  ) -> tuple[int, int, int]:
    """
    Synchronizes all CSV files belonging to `csvGroup` into the unified physical
    table `<group>_all`, performing:
    1. Table creation and dynamic schema evolution (`ADD COLUMN IF NOT EXISTS`).
    2. Incremental diff against `_csv_loaded_files` (deleting removed files,
       reloading modified files, inserting new files, skipping unchanged files).
    3. Zone-map sorting by `csvGroup.getSortColumns()` whenever rows changed.

    Returns `(loaded_count, reused_count, deleted_count)`.
    """
    if not csvFiles:
      return (0, 0, 0)

    group_name = csvGroup.getGroupName()
    table_name = f"{group_name}_all"

    discovered_by_name: dict[str, CsvInfo] = {}
    for info in csvFiles:
      discovered_by_name[info.fullName] = info

    rel_type = self._getRelationType(table_name)
    if rel_type == "VIEW":
      self._sqlClient.doSql(f'DROP VIEW IF EXISTS "{table_name}"')
      self._sqlClient.doSql(
        f'DELETE FROM "{self.METADATA_TABLE}" WHERE "group_name" = ?',
        [group_name],
      )
      rel_type = None
    elif self._recreateTables and rel_type is not None:
      self._sqlClient.doSql(f'DROP TABLE IF EXISTS "{table_name}"')
      self._sqlClient.doSql(
        f'DELETE FROM "{self.METADATA_TABLE}" WHERE "group_name" = ?',
        [group_name],
      )
      rel_type = None

    if rel_type != "BASE TABLE":
      self._sqlClient.doSql(
        f'DELETE FROM "{self.METADATA_TABLE}" WHERE "group_name" = ?',
        [group_name],
      )
      first_transformer = self._transformerFactory.getViewTransformer(
        next(iter(discovered_by_name.values()))
      )
      self._sqlClient.doSql(first_transformer.getCreateGroupTableSql())

    existing_cols = self._getTableColumns(table_name)
    transformers: dict[str, Any] = {}
    for fname, info in discovered_by_name.items():
      transformer = self._transformerFactory.getViewTransformer(info)
      transformers[fname] = transformer
      for col_name, col_type in transformer.getGroupTableColumns():
        if col_name.lower() not in existing_cols:
          self._sqlClient.doSql(
            f'ALTER TABLE "{table_name}" ADD COLUMN IF NOT EXISTS "{col_name}" {col_type}'
          )
          existing_cols[col_name.lower()] = col_name

    loaded_rows = self._sqlClient.doSql(
      f"""
      SELECT "file_name", "full_path", "file_size", "mtime_ns"
      FROM "{self.METADATA_TABLE}"
      WHERE "group_name" = ?
      """,
      [group_name],
    )
    loaded_meta = {str(r["file_name"]): r for r in loaded_rows}

    deleted_names = sorted(set(loaded_meta.keys()) - set(discovered_by_name.keys()))
    deleted_count = 0
    for fname in deleted_names:
      print(f'Removing deleted file \'{fname}\' from table "{table_name}" ...')
      self._sqlClient.doSql(
        f'DELETE FROM "{table_name}" WHERE "file_name" = ?',
        [fname],
      )
      self._sqlClient.doSql(
        f'DELETE FROM "{self.METADATA_TABLE}" WHERE "file_name" = ?',
        [fname],
      )
      deleted_count += 1

    loaded_count = 0
    reused_count = 0
    for fname in sorted(discovered_by_name.keys()):
      info = discovered_by_name[fname]
      fp = self._getFileFingerprint(info.fullPath)
      prev = loaded_meta.get(fname)
      is_unchanged = (
        not self._recreateTables
        and prev is not None
        and fp is not None
        and prev.get("file_size") == fp[0]
        and prev.get("mtime_ns") == fp[1]
        and prev.get("full_path") == info.fullPath
      )
      if is_unchanged:
        reused_count += 1
        continue

      if prev is not None:
        self._sqlClient.doSql(
          f'DELETE FROM "{table_name}" WHERE "file_name" = ?',
          [fname],
        )

      self._sqlClient.doSql(transformers[fname].getInsertFileSql())
      file_size = fp[0] if fp is not None else -1
      mtime_ns = fp[1] if fp is not None else -1
      self._sqlClient.doSql(
        f"""
        INSERT OR REPLACE INTO "{self.METADATA_TABLE}" (
          "file_name", "group_name", "full_path", "file_size", "mtime_ns",
          "reference_date", "date_from", "date_to", "export_ts", "loaded_at"
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """,
        [
          fname,
          group_name,
          info.fullPath,
          file_size,
          mtime_ns,
          info.nameArgs.get("reference_date"),
          info.nameArgs.get("date_from"),
          info.nameArgs.get("date_to"),
          info.nameArgs.get("export_ts"),
        ],
      )
      loaded_count += 1

    if loaded_count > 0 or deleted_count > 0:
      sort_cols = [
        existing_cols[c.lower()]
        for c in csvGroup.getSortColumns()
        if c.lower() in existing_cols
      ]
      if sort_cols:
        order_clause = ", ".join(f'"{c}"' for c in sort_cols)
        print(f'Sorting table "{table_name}" by ({order_clause}) ...')
        self._sqlClient.doSql(
          f'CREATE OR REPLACE TABLE "{table_name}" AS\n'
          f'SELECT * FROM "{table_name}"\n'
          f"ORDER BY {order_clause}"
        )

    print(
      f'Synced table "{table_name}": '
      f"loaded={loaded_count}, reused={reused_count}, deleted={deleted_count}."
    )
    return (loaded_count, reused_count, deleted_count)

  syncGroupTable = _syncGroupTable

  def _createMostRecentDataGroupView(
    self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]
  ) -> None:
    """
    Selects the most recent CsvInfo in `csvFiles` according to
    `csvGroup.getLatestSnapshotKey(...)` and creates or replaces a group view
    named `<csvGroup.getGroupName()>` filtering `<group>_all` to that
    snapshot's `file_name`.
    """
    if not csvFiles:
      return

    latest_csv = max(
      csvFiles,
      key=lambda info: csvGroup.getLatestSnapshotKey(info.nameArgs, info.fullName),
    )
    group_view_name = csvGroup.getGroupName()
    group_table_name = f"{group_view_name}_all"
    escaped_latest = latest_csv.fullName.replace("'", "''")

    print(
      f'Creating latest-snapshot view "{group_view_name}" -> '
      f'"{group_table_name}" (\'{latest_csv.fullName}\') ...'
    )
    self._execute_view_sql(
      group_view_name,
      f'SELECT * FROM "{group_table_name}"\nWHERE "file_name" = \'{escaped_latest}\'',
    )

  createMostRecentDataGroupView = _createMostRecentDataGroupView

  def _cleanupRemovedGroups(self, activeGroupNames: set[str]) -> None:
    """
    Drops `<group>` view and `<group>_all` table for any previously loaded group
    that no longer has any CSV files on disk.
    """
    rows = self._sqlClient.doSql(
      f'SELECT DISTINCT "group_name" FROM "{self.METADATA_TABLE}"'
    )
    tracked_groups = {
      str(r["group_name"]) for r in rows if r.get("group_name") is not None
    }
    for group_name in sorted(tracked_groups - activeGroupNames):
      print(f'Dropping removed group "{group_name}" and "{group_name}_all" ...')
      self._dropRelationIfExists(group_name)
      self._dropRelationIfExists(f"{group_name}_all")
      self._sqlClient.doSql(
        f'DELETE FROM "{self.METADATA_TABLE}" WHERE "group_name" = ?',
        [group_name],
      )

  def _executeAllSqlScripts(self) -> None:
    """
    Loads all `.sql` script files from `sqlScriptFolder` in alphabetical order
    and executes each parsed `SqlStatement` against DuckDB, failing fast on the
    first execution error.
    """
    if not self._sqlScriptFolder or not os.path.exists(self._sqlScriptFolder):
      print(
        f"SQL script directory {self._sqlScriptFolder} does not exist; skipping SQL scripts."
      )
      return

    script_filenames = self._sqlScriptRepository.listAllSqlScript()
    if not script_filenames:
      print(f"No SQL script files found in {self._sqlScriptFolder}.")
      return

    for script_name in script_filenames:
      print(f"Loading SQL script '{script_name}' ...")
      statements = self._sqlScriptRepository.getSqlScriptStatements(script_name)
      if not statements:
        print(f"SQL script '{script_name}' contains no executable statements; skipping.")
        continue

      for idx, stmt in enumerate(statements, start=1):
        label = f" ({stmt.description})" if stmt.description else ""
        print(
          f"Executing statement {idx}/{len(statements)} from '{script_name}'{label} ..."
        )
        try:
          self._sqlClient.doSql(stmt.sql)
        except Exception as exc:
          print(
            f"Error executing statement {idx}/{len(statements)} from "
            f"'{script_name}'{label}: {exc}"
          )
          raise

    print("All SQL scripts executed successfully.")

  executeAllSqlScripts = _executeAllSqlScripts

  def updateTablesFromFiles(self) -> None:
    """
    Executes the end-to-end initialization workflow:
    1. Initializes csvRepository, sqlScriptRepository, sqlClient, transformerFactory,
       and the `_csv_loaded_files` tracking table.
    2. Recursively discovers and validates all supported CSV files in csvFolder
       (skipping `tmp/`, hidden dirs, and non-CSV files) grouped by CsvGroup.
    3. Synchronizes each group's CSV files incrementally into its unified physical
       table `<group>_all` (with pre-computed `row_number` and zone-map sorting)
       and creates/replaces its latest-snapshot view `<group>`.
    4. Cleans up any groups whose CSV files were all removed.
    5. Loads and executes all `.sql` script files in sqlScriptFolder in alphabetical order
       (when at least one CSV group table was registered).
    """
    self._initCsvRepository(self._csvFolder)
    self._initSqlScriptRepository(self._sqlScriptFolder)
    self._initTransformerFactory()
    self._initSqlClient(self._databasePath)

    try:
      self._ensureMetadataTable()
      grouped_files: dict[CsvGroup, list[CsvInfo]] = {}

      if not os.path.exists(self._csvFolder):
        print(f"Download directory {self._csvFolder} does not exist.")
      else:
        csv_filenames = self._csvRepository.listAllCsv()
        if not csv_filenames:
          print(f"No CSV files found in {self._csvFolder}.")
        else:
          for file_name in csv_filenames:
            try:
              csv_info = self._csvRepository.getCsvInfo(file_name)
              # Validate CsvInfo via transformer factory before grouping
              self._transformerFactory.getViewTransformer(csv_info)
              grouped_files.setdefault(csv_info.groupName, []).append(csv_info)
            except (InvalidFileName, CsvInfoNotSupported) as exc:
              print(f"Skipping file '{file_name}': {exc.message}")
            except Exception as exc:
              print(f"Error processing file '{file_name}': {exc}")

          total_loaded = 0
          total_reused = 0
          total_deleted = 0
          for csv_group, csv_files in grouped_files.items():
            loaded, reused, deleted = self._syncGroupTable(csv_group, csv_files)
            total_loaded += loaded
            total_reused += reused
            total_deleted += deleted
            self._createMostRecentDataGroupView(csv_group, csv_files)

          print(
            f"All unified group tables and latest views initialized successfully "
            f"(loaded={total_loaded}, reused={total_reused}, deleted={total_deleted})."
          )

      active_group_names = {g.getGroupName() for g in grouped_files.keys()}
      self._cleanupRemovedGroups(active_group_names)

      if grouped_files:
        self._executeAllSqlScripts()
      else:
        print("No supported CSV groups were registered; skipping SQL scripts.")

      if self._databasePath and self._databasePath != ":memory:":
        try:
          self._sqlClient.doSql("CHECKPOINT")
        except Exception as exc:
          print(f"Skipping CHECKPOINT (active concurrent transaction): {exc}")
    finally:
      if self._sqlClient is not None:
        self._sqlClient.close()

  @classmethod
  def _formatCsvValue(cls, value: Any, *, assumeUtc: bool = False) -> str:
    """
    Formats a Python/DuckDB cell value for Italian-locale UTF-8 CSV export:
    - None -> ''
    - bool -> 'true' / 'false'
    - datetime -> 'YYYY-MM-DDTHH:MM:SS CET/CEST' (Europe/Rome timezone)
    - date -> 'YYYY-MM-DD'
    - Decimal / float -> comma decimal separator (no scientific notation for normal ranges)
    - other -> str(value)
    """
    if value is None:
      return ""
    if isinstance(value, bool):
      return "true" if value else "false"
    if isinstance(value, datetime):
      if value.tzinfo is None:
        dt_rome = (
          value.replace(tzinfo=timezone.utc).astimezone(cls.ITALY_TIMEZONE)
          if assumeUtc
          else value.replace(tzinfo=cls.ITALY_TIMEZONE)
        )
      else:
        dt_rome = value.astimezone(cls.ITALY_TIMEZONE)
      return dt_rome.strftime("%Y-%m-%dT%H:%M:%S %Z")
    if isinstance(value, date):
      return value.strftime("%Y-%m-%d")
    if isinstance(value, Decimal):
      if value.is_nan() or value.is_infinite():
        return str(value)
      return format(value, "f").replace(".", ",")
    if isinstance(value, float):
      if math.isnan(value) or math.isinf(value):
        return str(value)
      dec = Decimal(str(value))
      exp = dec.as_tuple().exponent
      if isinstance(exp, int) and abs(exp) <= 20:
        return format(dec, "f").replace(".", ",")
      return repr(value).replace(".", ",")
    return str(value)

  def exportViewToCsv(
    self,
    viewName: str,
    outputCsvPath: str,
    batchSize: int = 5000,
  ) -> str:
    """
    Exports `viewName` from DuckDB to a UTF-8 semicolon-delimited CSV file with
    a header row, Italian comma decimal separator, ISO dates (`YYYY-MM-DD`),
    and Italian timestamps (`YYYY-MM-DDTHH:MM:SS CET/CEST`).
    Returns the absolute path of the written CSV file.
    """
    clean_view = str(viewName or "").strip()
    if not clean_view:
      raise ValueError("viewName must be a non-empty string.")
    if not outputCsvPath or not str(outputCsvPath).strip():
      raise ValueError("outputCsvPath must be a non-empty string.")

    abs_output = os.path.abspath(outputCsvPath)
    parent_dir = os.path.dirname(abs_output)
    if parent_dir:
      os.makedirs(parent_dir, exist_ok=True)

    created_client = self._sqlClient is None or not self._sqlClient.checkConnection()
    if created_client:
      self._initSqlClient(self._databasePath)

    try:
      if not self._tableExists(clean_view):
        raise ValueError(f"View or table '{clean_view}' does not exist in DuckDB.")

      escaped_view = clean_view.replace('"', '""')
      schema_rows = self._sqlClient.doSql(f'DESCRIBE "{escaped_view}"')
      select_exprs: list[str] = []
      utc_tz_indices: set[int] = set()
      for idx, col_meta in enumerate(schema_rows):
        col_name = str(col_meta.get("column_name", ""))
        col_type = str(col_meta.get("column_type", "")).upper()
        escaped_col = col_name.replace('"', '""')
        if col_type in ("TIMESTAMP WITH TIME ZONE", "TIMESTAMPTZ"):
          # Convert TIMESTAMPTZ to naive UTC TIMESTAMP in SQL so DuckDB does not
          # require the third-party `pytz` package when materializing Python rows.
          select_exprs.append(f'("{escaped_col}" AT TIME ZONE \'UTC\') AS "{escaped_col}"')
          utc_tz_indices.add(idx)
        else:
          select_exprs.append(f'"{escaped_col}"')

      select_sql = (
        f'SELECT {", ".join(select_exprs)} FROM "{escaped_view}"'
        if select_exprs
        else f'SELECT * FROM "{escaped_view}"'
      )

      with open(abs_output, "w", encoding="utf-8", newline="") as csv_file:
        writer = csv.writer(
          csv_file,
          delimiter=";",
          quoting=csv.QUOTE_MINIMAL,
          lineterminator="\n",
        )
        header_written = False
        for col_names, rows in self._sqlClient.iterQueryBatches(
          select_sql,
          batchSize=batchSize,
        ):
          if not header_written:
            writer.writerow(col_names)
            header_written = True
          for row in rows:
            writer.writerow(
              [
                self._formatCsvValue(val, assumeUtc=(idx in utc_tz_indices))
                for idx, val in enumerate(row)
              ]
            )

      print(f'Exported view "{clean_view}" to \'{abs_output}\'.')
      return abs_output
    finally:
      if created_client and self._sqlClient is not None:
        self._sqlClient.close()
