"""SparkInitializer orchestrator for discovering Mexal CSV exports and registering Spark SQL tables & views."""

from __future__ import annotations

import argparse
import os
import sys

from Csv2ViewTransformerFactory import Csv2ViewTransformerFactory
from CsvGroup import CsvGroup
from CsvInfo import CsvInfo
from CsvRepository import CsvRepository
from MetabaseSyncClient import MetabaseSyncClient
from SqlClient import SqlClient
from SqlScriptRepository import SqlScriptRepository
from errors import CsvInfoNotSupported, InvalidFileName


class SparkInitializer:
  """
  Main application orchestrator and CLI entry point that coordinates CSV discovery,
  DDL generation, view registration, and custom SQL script execution in Spark SQL.
  """

  def __init__(self, args: list[str] | None = None):
    self._csvFolder = ""
    self._sqlScriptFolder = ""
    self._connectionUrl = ""
    self._recreateTables = True
    self._metabaseUrl = ""
    self._metabaseAdminEmail = ""
    self._metabaseAdminPassword = ""
    self._metabaseSparkDbName = ""
    self._csvRepository: CsvRepository | None = None
    self._sqlScriptRepository: SqlScriptRepository | None = None
    self._sqlClient: SqlClient | None = None
    self._transformerFactory: Csv2ViewTransformerFactory | None = None

    self._parseArguments(sys.argv[1:] if args is None else args)

  @property
  def csvFolder(self) -> str:
    return self._csvFolder

  @property
  def sqlScriptFolder(self) -> str:
    return self._sqlScriptFolder

  @property
  def connectionUrl(self) -> str:
    return self._connectionUrl

  @property
  def recreateTables(self) -> bool:
    return self._recreateTables

  def _parseArguments(self, args: list[str] | None = None) -> None:
    """
    Reads command-line arguments and environment variables (DOWNLOAD_DIR,
    SQL_SCRIPT_DIR, SPARK_HOST, SPARK_PORT, RECREATE_TABLES) to configure
    `csvFolder`, `sqlScriptFolder`, `connectionUrl`, and `recreateTables`.
    """
    default_folder = os.environ.get("DOWNLOAD_DIR", "/app/downloaded")
    default_sql_folder = os.environ.get(
      "SQL_SCRIPT_DIR",
      os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sql"),
    )
    default_host = os.environ.get("SPARK_HOST", "localhost")
    default_port = os.environ.get("SPARK_PORT", "10000")
    default_url = os.environ.get("SPARK_CONNECTION_URL", f"{default_host}:{default_port}")
    default_metabase_url = os.environ.get("METABASE_URL", "")
    default_metabase_email = os.environ.get("METABASE_ADMIN_EMAIL", "").strip()
    default_metabase_password = os.environ.get("METABASE_ADMIN_PASSWORD", "").strip()
    default_metabase_db_name = os.environ.get(
      "METABASE_SPARK_DB_NAME", "Spark SQL (Mexal)"
    )
    env_recreate = os.environ.get("RECREATE_TABLES", "true").strip().lower() not in (
      "0",
      "false",
      "no",
    )

    parser = argparse.ArgumentParser(
      description="Initialize Spark SQL external tables, views, and SQL scripts."
    )
    parser.add_argument(
      "--csv-folder",
      default=default_folder,
      help=f"Directory containing exported CSV files (default: {default_folder})",
    )
    parser.add_argument(
      "--sql-script-folder",
      default=default_sql_folder,
      help=f"Directory containing .sql script files to execute (default: {default_sql_folder})",
    )
    parser.add_argument(
      "--connection-url",
      default=default_url,
      help=f"Spark Thrift Server HiveServer2 URL or host:port (default: {default_url})",
    )
    parser.add_argument(
      "--metabase-url",
      default=default_metabase_url,
      help="Optional Metabase base URL (e.g. http://metabase:3000) to trigger schema sync after initialization.",
    )
    recreate_group = parser.add_mutually_exclusive_group()
    recreate_group.add_argument(
      "--recreate-tables",
      dest="recreate_tables",
      action="store_true",
      default=env_recreate,
      help="Drop and recreate external tables even if they already exist (default).",
    )
    recreate_group.add_argument(
      "--no-recreate-tables",
      "--skip-existing-tables",
      dest="recreate_tables",
      action="store_false",
      help="Do not drop or recreate external tables that already exist in Spark SQL.",
    )

    parsed = parser.parse_args(args if args is not None else [])
    self._csvFolder = parsed.csv_folder
    self._sqlScriptFolder = parsed.sql_script_folder
    self._connectionUrl = parsed.connection_url
    self._recreateTables = bool(parsed.recreate_tables)
    self._metabaseUrl = str(parsed.metabase_url or "").strip()
    self._metabaseAdminEmail = default_metabase_email
    self._metabaseAdminPassword = default_metabase_password
    self._metabaseSparkDbName = default_metabase_db_name

  # Alias matching exact diagram method name
  parseArguments = _parseArguments

  def _initCsvRepository(self, csvFolder: str) -> None:
    """Instantiates CsvRepository(csvFolder) and assigns it to `self._csvRepository`."""
    self._csvRepository = CsvRepository(csvFolder)

  # Alias matching exact diagram method name
  initCsvRepository = _initCsvRepository

  def _initSqlScriptRepository(self, sqlScriptFolder: str) -> None:
    """Instantiates SqlScriptRepository(sqlScriptFolder) and assigns it to `self._sqlScriptRepository`."""
    self._sqlScriptRepository = SqlScriptRepository(sqlScriptFolder)

  # Alias matching exact diagram method name
  initSqlScriptRepository = _initSqlScriptRepository

  def _initSqlClient(self, connectionUrl: str) -> None:
    """
    Instantiates SqlClient(connectionUrl), assigns it to `self._sqlClient`,
    and establishes the connection to the Spark Thrift Server.
    """
    self._sqlClient = SqlClient(connectionUrl)
    self._sqlClient.connect()

  # Alias matching exact diagram method name
  initSqlClient = _initSqlClient

  def _initTransformerFactory(self) -> None:
    """Initializes `self._transformerFactory`."""
    self._transformerFactory = Csv2ViewTransformerFactory()

  # Alias matching exact diagram method name
  initTransformerFactory = _initTransformerFactory

  def _execute_view_sql(self, view_name: str, select_sql: str) -> None:
    """
    Creates or replaces a view. Falls back to TEMPORARY VIEW if the Hive
    metastore rejects the expanded view text due to column count / length limits.
    """
    try:
      self._sqlClient.doSql(f"CREATE OR REPLACE VIEW `{view_name}` AS\n{select_sql}")
    except Exception as exc:
      print(
        f"Metastore view creation failed for `{view_name}` ({exc}); "
        f"falling back to TEMPORARY VIEW ..."
      )
      self._sqlClient.doSql(
        f"CREATE OR REPLACE TEMPORARY VIEW `{view_name}` AS\n{select_sql}"
      )

  def _tableExists(self, tableName: str) -> bool:
    """
    Checks whether a table or view with `tableName` already exists in Spark SQL.
    """
    escaped = tableName.replace("'", "''")
    rows = self._sqlClient.doSql(f"SHOW TABLES LIKE '{escaped}'")
    return len(rows) > 0

  # Alias matching exact diagram method name
  tableExists = _tableExists

  def _createSingleFileTableAndView(self, csvInfo: CsvInfo) -> None:
    """
    Obtains a Csv2ViewTransformer from `transformerFactory`, creates the external
    table via `getSingleFileExternalTableSql()` (skipping table drop/recreation if
    `recreateTables` is False and the table already exists), and creates/replaces
    the per-file view `v_<file_id>` via `getSingleFileViewSql()`.
    """
    transformer = self._transformerFactory.getViewTransformer(csvInfo)
    ext_table_name = transformer.getSanitizedSingleFileTableName()
    file_view_name = transformer.getSanitizedSingleFileViewName()

    if not self._recreateTables and self._tableExists(ext_table_name):
      print(
        f"External table `{ext_table_name}` already exists; skipping table recreation ..."
      )
    else:
      print(f"Creating external table `{ext_table_name}` for '{csvInfo.fullName}' ...")
      self._sqlClient.doSql(f"DROP TABLE IF EXISTS `{ext_table_name}`")
      self._sqlClient.doSql(transformer.getSingleFileExternalTableSql())

    if not self._recreateTables and self._tableExists(file_view_name):
      print(f"View `{file_view_name}` already exists; skipping view recreation ...")
    else:
      print(f"Creating view `{file_view_name}` for '{csvInfo.fullName}' ...")
      self._execute_view_sql(file_view_name, transformer.getSingleFileViewSql())

  # Alias matching exact diagram method name
  createSingleFileTableAndView = _createSingleFileTableAndView

  def _createUnionAllGroupView(self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]) -> None:
    """
    Creates or replaces a unified group view combining all per-file views
    (`SELECT * FROM v_<file_id>`) in `csvFiles` with UNION ALL, allowing
    historical queries across all exported snapshots of `csvGroup`.
    """
    if not csvFiles:
      return

    view_names: list[str] = []
    for csv_info in csvFiles:
      transformer = self._transformerFactory.getViewTransformer(csv_info)
      view_names.append(transformer.getSanitizedSingleFileViewName())

    union_branches = [f"SELECT * FROM `{vname}`" for vname in view_names]
    union_sql = "\nUNION ALL\n".join(union_branches)
    group_view_name = f"{csvGroup.getGroupName()}_all"

    print(
      f"Creating unified view `{group_view_name}` combining {len(view_names)} file view(s) ..."
    )
    self._execute_view_sql(group_view_name, union_sql)

  # Alias matching exact diagram method name
  createUnionAllGroupView = _createUnionAllGroupView

  def _createMostRecentDataGroupView(
    self, csvGroup: CsvGroup, csvFiles: list[CsvInfo]
  ) -> None:
    """
    Selects the CsvInfo in `csvFiles` with the latest `reference_date` and
    `export_ts` extraction timestamp, and creates or replaces a group view named
    `<csvGroup.getGroupName()>` as an alias (`SELECT * FROM v_<latest_file_id>`)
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
      f"Creating latest-snapshot view `{group_view_name}` -> `{latest_view_name}` "
      f"('{latest_csv.fullName}') ..."
    )
    self._execute_view_sql(group_view_name, f"SELECT * FROM `{latest_view_name}`")

  # Alias matching exact diagram method name
  createMostRecentDataGroupView = _createMostRecentDataGroupView

  def _executeAllSqlScripts(self) -> None:
    """
    Loads all `.sql` script files from `sqlScriptFolder` in alphabetical order
    and executes each parsed `SqlStatement` against Spark SQL, failing fast on
    the first execution error.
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

  # Alias matching exact diagram method name
  executeAllSqlScripts = _executeAllSqlScripts

  def _syncMetabaseSchema(self) -> None:
    """
    Triggers a best-effort Metabase schema sync if `METABASE_URL` is configured.
    Never fails initialization if Metabase is unreachable or still starting up.
    """
    if not self._metabaseUrl:
      return
    try:
      client = MetabaseSyncClient(
        baseUrl=self._metabaseUrl,
        adminEmail=self._metabaseAdminEmail,
        adminPassword=self._metabaseAdminPassword,
        sparkDbName=self._metabaseSparkDbName,
      )
      client.syncSparkSchema()
    except Exception as exc:
      print(f"Warning: Metabase schema sync failed (non-fatal): {exc}")

  def main(self) -> None:
    """
    Executes the end-to-end initialization workflow:
    1. Initializes csvRepository, sqlScriptRepository, sqlClient, and transformerFactory.
    2. Lists all CSV files in csvFolder and constructs CsvInfo objects.
    3. Creates per-file EXTERNAL TABLEs and VIEWs.
    4. Groups processed CsvInfo objects by CsvGroup and creates both `_all` union views
       and latest-snapshot group views.
    5. Loads and executes all `.sql` script files in sqlScriptFolder in alphabetical order.
    6. Triggers an optional best-effort Metabase schema sync if METABASE_URL is configured.
    """
    self._initCsvRepository(self._csvFolder)
    self._initSqlScriptRepository(self._sqlScriptFolder)
    self._initTransformerFactory()
    self._initSqlClient(self._connectionUrl)

    try:
      if not os.path.exists(self._csvFolder):
        print(f"Download directory {self._csvFolder} does not exist.")
      else:
        csv_filenames = self._csvRepository.listAllCsv()
        if not csv_filenames:
          print(f"No CSV files found in {self._csvFolder}.")
        else:
          grouped_files: dict[CsvGroup, list[CsvInfo]] = {}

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

          print("All external tables and views initialized successfully.")

      self._executeAllSqlScripts()
      self._syncMetabaseSchema()
    finally:
      if self._sqlClient is not None:
        self._sqlClient.close()
