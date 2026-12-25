"""Csv2ViewTransformer for generating DuckDB group table DDL and CSV ingestion SQL."""

from __future__ import annotations

import os
import re

from CsvInfo import CsvInfo


class Csv2ViewTransformer:
  """
  Concrete class responsible for identifier sanitization and generating the
  DuckDB SQL statements that materialize a CsvInfo file directly into its
  unified `<group>_all` table (with pre-computed `file_name`, `row_number`,
  and filename-derived metadata columns).
  """

  def __init__(self, csvInfo: CsvInfo):
    self._csvInfo = csvInfo

  @property
  def csvInfo(self) -> CsvInfo:
    return self._csvInfo

  def _sanitizeColumnName(self, colName: str) -> str:
    """
    Sanitizes a raw CSV header name into a valid SQL identifier
    (alphanumeric + underscore, non-empty, not starting with a digit).
    """
    cleaned = re.sub(r"[^0-9a-zA-Z_]+", "_", str(colName).strip()).strip("_")
    if not cleaned:
      return "col"
    if cleaned[0].isdigit():
      cleaned = f"_{cleaned}"
    return cleaned

  # Alias matching exact diagram method name
  sanitizeColumnName = _sanitizeColumnName

  def _getSanitizedColumns(self) -> list[str]:
    """
    Sanitizes all CSV header column names and deduplicates them case-insensitively
    against reserved metadata columns (`file_name`, `row_number`, and any
    filename-derived columns such as `reference_date`, `date_from`, `date_to`,
    `export_ts`).
    """
    seen = {
      "file_name",
      "row_number",
      "reference_date",
      "date_from",
      "date_to",
      "export_ts",
    }
    seen.update(col.lower() for col in self._csvInfo.groupName.getMetadataColumns())
    data_cols: list[str] = []

    for raw_col in self._csvInfo.headerNames:
      base = self._sanitizeColumnName(raw_col)
      candidate = base
      idx = 1
      while candidate.lower() in seen:
        idx += 1
        candidate = f"{base}_{idx}"
      seen.add(candidate.lower())
      data_cols.append(candidate)

    return data_cols

  def _getSanitizedFileName(self) -> str:
    """
    Strips the `.csv` extension from `csvInfo.fullName` and returns the
    lowercase sanitized identifier (<file_id>).
    """
    stem = os.path.splitext(self._csvInfo.fullName)[0]
    return self._sanitizeColumnName(stem).lower()

  # Alias matching exact diagram method name
  getSanitizedFileName = _getSanitizedFileName

  def _defineViewColumnsFromFileNameArgs(self) -> list[str]:
    """
    Returns the list of SQL select expressions derived from `csvInfo.nameArgs`
    by delegating to `csvInfo.groupName.defineViewColumnsFromFileNameArgs(csvInfo.nameArgs)`.
    """
    return self._csvInfo.groupName.defineViewColumnsFromFileNameArgs(
      dict(self._csvInfo.nameArgs)
    )

  # Alias matching exact diagram method name
  defineViewColumnsFromFileNameArgs = _defineViewColumnsFromFileNameArgs

  def getGroupName(self) -> str:
    """
    Returns the logical group name (`csvInfo.groupName.getGroupName()`) to which
    this file belongs.
    """
    return self._csvInfo.groupName.getGroupName()

  def getGroupTableName(self) -> str:
    """
    Returns the unified DuckDB physical table name for this file's group: `<group>_all`.
    """
    return f"{self.getGroupName()}_all"

  def getGroupTableColumns(self) -> list[tuple[str, str]]:
    """
    Returns the ordered list of `(column_name, sql_type)` pairs expected in
    `<group>_all` for this CSV file (metadata columns followed by sanitized
    CSV header columns typed as `VARCHAR`).
    """
    cols: list[tuple[str, str]] = [
      ("file_name", "VARCHAR"),
      ("row_number", "BIGINT"),
    ]
    for meta_col in self._csvInfo.groupName.getMetadataColumns():
      if meta_col in self._csvInfo.nameArgs:
        cols.append((meta_col, "VARCHAR"))

    for col in self._getSanitizedColumns():
      cols.append((col, "VARCHAR"))
    return cols

  def getCreateGroupTableSql(self) -> str:
    """
    Generates a DuckDB `CREATE TABLE IF NOT EXISTS "<group>_all"` statement
    defining metadata columns and sanitized CSV columns.
    """
    table_name = self.getGroupTableName()
    col_defs = ",\n  ".join(
      f'"{col}" {col_type}' for col, col_type in self.getGroupTableColumns()
    )
    return f"""CREATE TABLE IF NOT EXISTS "{table_name}" (
  {col_defs}
)"""

  def getInsertFileSql(self) -> str:
    """
    Generates a DuckDB `INSERT INTO "<group>_all" BY NAME SELECT ... FROM read_csv(...)`
    statement that loads this CSV file directly into its unified group table with
    pre-computed `file_name`, `row_number`, and filename-derived metadata columns.
    """
    table_name = self.getGroupTableName()
    data_cols = self._getSanitizedColumns()
    csv_cols = list(data_cols)
    if self._csvInfo.hasTrailingDelimiter:
      trailing_col = "__trailing_empty__"
      existing_lower = {c.lower() for c in csv_cols}
      while trailing_col.lower() in existing_lower:
        trailing_col = f"_{trailing_col}"
      csv_cols.append(trailing_col)

    cols_map_entries = ",\n    ".join(
      f"'{col.replace(chr(39), chr(39) * 2)}': 'VARCHAR'" for col in csv_cols
    )
    escaped_fname = self._csvInfo.fullName.replace("'", "''")
    escaped_path = self._csvInfo.fullPath.replace("'", "''")
    escaped_encoding = self._csvInfo.encoding.replace("'", "''")
    extra_cols = self._defineViewColumnsFromFileNameArgs()

    select_items = [
      f"'{escaped_fname}' AS \"file_name\"",
      'ROW_NUMBER() OVER () AS "row_number"',
      *extra_cols,
      *(f'"{col}"' for col in data_cols),
    ]
    select_clause = ",\n  ".join(select_items)

    return f"""INSERT INTO "{table_name}" BY NAME
SELECT
  {select_clause}
FROM read_csv(
  '{escaped_path}',
  delim=';',
  header=true,
  auto_detect=false,
  encoding='{escaped_encoding}',
  null_padding=true,
  strict_mode=false,
  quote='"',
  escape='"',
  columns={{
    {cols_map_entries}
  }}
)"""
