"""Csv2ViewTransformer for generating DuckDB lazy CSV views and enriched per-file views."""

from __future__ import annotations

import os
import re

from CsvInfo import CsvInfo


class Csv2ViewTransformer:
  """
  Concrete class responsible for identifier sanitization and generating the
  DuckDB SQL statements (lazy `z_ext_<file_id>` VIEW over `read_csv(...)` and
  enriched `v_<file_id>` VIEW) for a single CsvInfo object, delegating
  group-specific column projections to CsvGroup.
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
    Returns the DuckDB lazy external view name for the file: `z_ext_<file_id>`.
    """
    return f"z_ext_{self._getSanitizedFileName()}"

  def getSanitizedSingleFileViewName(self) -> str:
    """
    Returns the DuckDB per-file enriched view name: `v_<file_id>`.
    """
    return f"v_{self._getSanitizedFileName()}"

  def getSingleFileExternalTableSql(self) -> str:
    """
    Generates a DuckDB lazy `CREATE OR REPLACE VIEW "z_ext_<file_id>"` backed by
    `read_csv(...)` with all sanitized CSV columns typed as `VARCHAR`, semicolon
    delimiter, detected encoding (`utf-8` or `cp1252`), and safe handling for
    trailing empty semicolon columns.
    """
    ext_view_name = self.getSanitizedSingleFileTableName()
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
    select_cols = ",\n  ".join(f'"{col}"' for col in data_cols)
    escaped_path = self._csvInfo.fullPath.replace("'", "''")
    escaped_encoding = self._csvInfo.encoding.replace("'", "''")

    return f"""CREATE OR REPLACE VIEW "{ext_view_name}" AS
SELECT
  {select_cols}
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

  def getSingleFileViewSql(self) -> str:
    """
    Generates the SELECT query for `v_<file_id>` that prepends `file_name`,
    `row_number`, any additional filename-derived metadata columns, and `*`
    from `z_ext_<file_id>`.
    """
    ext_view_name = self.getSanitizedSingleFileTableName()
    escaped_fname = self._csvInfo.fullName.replace("'", "''")
    extra_cols = self._defineViewColumnsFromFileNameArgs()

    select_items = [
      f"'{escaped_fname}' AS \"file_name\"",
      'ROW_NUMBER() OVER () AS "row_number"',
      *extra_cols,
      "*",
    ]
    select_clause = ",\n  ".join(select_items)

    return f"""SELECT
  {select_clause}
FROM "{ext_view_name}" """.rstrip()

  def getGroupName(self) -> str:
    """
    Returns the logical group name (`csvInfo.groupName.getGroupName()`) to which
    this file's view belongs.
    """
    return self._csvInfo.groupName.getGroupName()
