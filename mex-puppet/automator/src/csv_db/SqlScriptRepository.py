"""SqlScriptRepository for discovering and parsing SQL script files separated by `===` lines."""

from __future__ import annotations

import os

from .SqlStatement import SqlStatement


class SqlScriptRepository:
  """
  Data-access component responsible for scanning a directory for `.sql` script
  files and parsing each file into ordered `SqlStatement` objects separated by
  lines starting with `===`.
  """

  STATEMENT_SEPARATOR_PREFIX = "==="

  def __init__(self, sqlScriptFolder: str):
    self._sqlScriptFolder = os.path.abspath(sqlScriptFolder) if sqlScriptFolder else ""

  @property
  def sqlScriptFolder(self) -> str:
    return self._sqlScriptFolder

  def listAllSqlScript(self) -> list[str]:
    """
    Lists all regular files in `sqlScriptFolder` whose filenames end with `.sql`
    (case-insensitive, sorted alphabetically).
    """
    if not self._sqlScriptFolder or not os.path.exists(self._sqlScriptFolder):
      return []

    sql_files: list[str] = []
    for name in sorted(os.listdir(self._sqlScriptFolder)):
      full_path = os.path.join(self._sqlScriptFolder, name)
      if os.path.isfile(full_path) and name.lower().endswith(".sql"):
        sql_files.append(name)
    return sql_files

  def getSqlScriptStatements(self, sqlScriptFullName: str) -> list[SqlStatement]:
    """
    Opens the specified SQL script file inside `sqlScriptFolder` (or at an
    explicit absolute path), splits its content on lines starting with `===`,
    extracts each separator line's trailing text as the statement description,
    strips trailing semicolons, and returns the ordered list of non-empty
    `SqlStatement` instances.
    """
    file_name = os.path.basename(sqlScriptFullName)
    if os.path.isabs(sqlScriptFullName) and os.path.exists(sqlScriptFullName):
      full_path = sqlScriptFullName
    else:
      full_path = os.path.join(self._sqlScriptFolder, file_name)

    if not os.path.isfile(full_path):
      raise FileNotFoundError(f"SQL script file not found at '{full_path}'.")

    statements: list[SqlStatement] = []
    current_description = ""
    current_lines: list[str] = []

    def _flush_statement() -> None:
      raw_sql = "".join(current_lines).strip()
      while raw_sql.endswith(";"):
        raw_sql = raw_sql[:-1].rstrip()
      if raw_sql:
        statements.append(SqlStatement(description=current_description, sql=raw_sql))

    with open(full_path, "r", encoding="utf-8-sig", errors="replace") as f:
      for line in f:
        if line.startswith(self.STATEMENT_SEPARATOR_PREFIX):
          _flush_statement()
          current_description = line.lstrip("=").strip()
          current_lines = []
        else:
          current_lines.append(line)

    _flush_statement()
    return statements
