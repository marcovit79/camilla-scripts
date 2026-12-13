"""DuckDbInitializer orchestrator for discovering Mexal CSV exports and registering DuckDB views."""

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
  lazy DuckDB `read_csv` view registration (`z_ext_*`, `v_*`, `<group>_all`,
  `<group>`), and custom SQL script execution in DuckDB.
  """

  ITALY_TIMEZONE = ZoneInfo("Europe/Rome")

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
    self._recreateTables = True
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
    DuckDB schema, or None if it does not exist.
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

  def _createSingleFileTableAndView(self, csvInfo: CsvInfo) -> None:
    """
    Obtains a Csv2ViewTransformer from `transformerFactory`, creates the lazy
    external CSV view `z_ext_<file_id>` via `getSingleFileExternalTableSql()`
    (skipping recreation if `recreateTables` is False and the view already
    exists), and creates/replaces the per-file view `v_<file_id>` via
    `getSingleFileViewSql()`.
    """
    transformer = self._transformerFactory.getViewTransformer(csvInfo)
    ext_view_name = transformer.getSanitizedSingleFileTableName()
    file_view_name = transformer.getSanitizedSingleFileViewName()

    if not self._recreateTables and self._tableExists(ext_view_name):
      print(
        f'External view "{ext_view_name}" already exists; skipping view recreation ...'
      )
    else:
      print(f'Creating lazy external view "{ext_view_name}" for \'{csvInfo.fullName}\' ...')
      self._dropRelationIfExists(ext_view_name)
      self._sqlClient.doSql(transformer.getSingleFileExternalTableSql())

    if not self._recreateTables and self._tableExists(file_view_name):
      print(f'View "{file_view_name}" already exists; skipping view recreation ...')
    else:
      print(f'Creating view "{file_view_name}" for \'{csvInfo.fullName}\' ...')
      self._execute_view_sql(file_view_name, transformer.getSingleFileViewSql())

  createSingleFileTableAndView = _createSingleFileTableAndView

  def _createUnionAllGroupView(self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]) -> None:
    """
    Creates or replaces a unified group view combining all per-file views
    (`SELECT * FROM "v_<file_id>"`) in `csvFiles` with `UNION ALL BY NAME`,
    allowing historical queries across all exported snapshots of `csvGroup`.
    """
    if not csvFiles:
      return

    view_names: list[str] = []
    for csv_info in csvFiles:
      transformer = self._transformerFactory.getViewTransformer(csv_info)
      view_names.append(transformer.getSanitizedSingleFileViewName())

    union_branches = [f'SELECT * FROM "{vname}"' for vname in view_names]
    union_sql = "\nUNION ALL BY NAME\n".join(union_branches)
    group_view_name = f"{csvGroup.getGroupName()}_all"

    print(
      f'Creating unified view "{group_view_name}" combining {len(view_names)} file view(s) ...'
    )
    self._execute_view_sql(group_view_name, union_sql)

  createUnionAllGroupView = _createUnionAllGroupView

  def _createMostRecentDataGroupView(
    self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]
  ) -> None:
    """
    Selects the CsvInfo in `csvFiles` with the latest `reference_date` and
    `export_ts` extraction timestamp, and creates or replaces a group view named
    `<csvGroup.getGroupName()>` as an alias (`SELECT * FROM "v_<latest_file_id>"`)
    for the most recent snapshot.
    """
    if not csvFiles:
      return

    latest_csv = max(
      csvFiles,
      key=lambda info: (
        info.nameArgs.get("reference_date", ""),
        info.nameArgs.get("export_ts", ""),
        info.fullName,
      ),
    )
    transformer = self._transformerFactory.getViewTransformer(latest_csv)
    latest_view_name = transformer.getSanitizedSingleFileViewName()
    group_view_name = csvGroup.getGroupName()

    print(
      f'Creating latest-snapshot view "{group_view_name}" -> "{latest_view_name}" '
      f"('{latest_csv.fullName}') ..."
    )
    self._execute_view_sql(group_view_name, f'SELECT * FROM "{latest_view_name}"')

  createMostRecentDataGroupView = _createMostRecentDataGroupView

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
    1. Initializes csvRepository, sqlScriptRepository, sqlClient, and transformerFactory.
    2. Recursively lists all CSV files in csvFolder (skipping `tmp/`) and builds CsvInfo objects.
    3. Creates per-file lazy external CSV views (`z_ext_*`) and enriched views (`v_*`).
    4. Groups processed CsvInfo objects by CsvGroup and creates both `_all` union views
       and latest-snapshot group views.
    5. Loads and executes all `.sql` script files in sqlScriptFolder in alphabetical order
       (when at least one CSV group view was registered).
    """
    self._initCsvRepository(self._csvFolder)
    self._initSqlScriptRepository(self._sqlScriptFolder)
    self._initTransformerFactory()
    self._initSqlClient(self._databasePath)

    try:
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
              self._createSingleFileTableAndView(csv_info)
              grouped_files.setdefault(csv_info.groupName, []).append(csv_info)
            except (InvalidFileName, CsvInfoNotSupported) as exc:
              print(f"Skipping file '{file_name}': {exc.message}")
            except Exception as exc:
              print(f"Error processing file '{file_name}': {exc}")

          for csv_group, csv_files in grouped_files.items():
            self._createUnionAllGroupView(csv_group, csv_files)
            self._createMostRecentDataGroupView(csv_group, csv_files)

          print("All lazy external views and group views initialized successfully.")

      if grouped_files:
        self._executeAllSqlScripts()
      else:
        print("No supported CSV views were registered; skipping SQL scripts.")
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
