"""Csv2ViewTransformer for generating Spark SQL external table and view DDL."""

from __future__ import annotations

import os
import re

from CsvInfo import CsvInfo


class Csv2ViewTransformer:
  """
  Concrete class responsible for identifier sanitization and generating the
  Spark SQL DDL statements (CREATE EXTERNAL TABLE and per-file VIEW) for a
  single CsvInfo object, delegating group-specific column projections to CsvGroup.
  """

  def __init__(self, csvInfo: CsvInfo):
    self._csvInfo = csvInfo

  @property
  def csvInfo(self) -> CsvInfo:
    return self._csvInfo

  def _sanitizeColumnName(self, colName: str) -> str:
    """
    Sanitizes a raw CSV header name into a valid Spark SQL identifier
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
    against reserved view metadata columns (`file_name`, `row_number`, and any
    filename-derived columns such as `reference_date`, `export_ts`).
    """
    seen = {"file_name", "row_number", "reference_date", "export_ts"}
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

  def getSanitizedSingleFileTableName(self) -> str:
    """
    Returns the Spark SQL external table name for the file: `ext_<file_id>`.
    """
    return f"ext_{self._getSanitizedFileName()}"

  def getSanitizedSingleFileViewName(self) -> str:
    """
    Returns the Spark SQL per-file view name: `v_<file_id>`.
    """
    return f"v_{self._getSanitizedFileName()}"

  def getSingleFileExternalTableSql(self) -> str:
    """
    Generates the CREATE EXTERNAL TABLE DDL statement with all sanitized CSV
    columns defined as STRING, USING csv, OPTIONS (sep ';', header 'true'),
    and LOCATION '<csvInfo.fullPath>'.
    """
    ext_table_name = self.getSanitizedSingleFileTableName()
    data_cols = self._getSanitizedColumns()
    cols_ddl = ",\n  ".join(f"`{col}` STRING" for col in data_cols)
    escaped_path = self._csvInfo.fullPath.replace("'", "''")

    return f"""CREATE EXTERNAL TABLE `{ext_table_name}` (
  {cols_ddl}
)
USING csv
OPTIONS (
  sep ';',
  header 'true'
)
LOCATION '{escaped_path}'"""

  def getSingleFileViewSql(self) -> str:
    """
    Generates the SELECT query for `v_<file_id>` that prepends `file_name`,
    `row_number`, any additional filename-derived metadata columns, and `*`
    from `ext_<file_id>`.
    """
    ext_table_name = self.getSanitizedSingleFileTableName()
    escaped_fname = self._csvInfo.fullName.replace("'", "''")
    extra_cols = self._defineViewColumnsFromFileNameArgs()

    select_items = [
      f"'{escaped_fname}' AS `file_name`",
      "ROW_NUMBER() OVER (ORDER BY monotonically_increasing_id()) AS `row_number`",
      *extra_cols,
      "*",
    ]
    select_clause = ",\n  ".join(select_items)

    return f"""SELECT
  {select_clause}
FROM `{ext_table_name}`"""

  def getGroupName(self) -> str:
    """
    Returns the logical group name (`csvInfo.groupName.getGroupName()`) to which
    this file's view belongs.
    """
    return self._csvInfo.groupName.getGroupName()
