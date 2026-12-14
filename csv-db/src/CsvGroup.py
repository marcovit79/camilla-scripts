"""CsvGroup enumeration for classifying Mexal CSV exports and parsing filename metadata."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
import os
import re

from errors import InvalidFileName


class CsvGroup(Enum):
  """
  Enumeration representing the logical categories of CSV archives exported by mex-puppet.
  """

  ARTICLE_ALIAS = (
    "alias_articles",
    re.compile(
      r"^alias_articles_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("ARTICOLO", "export_ts"),
  )
  ARTICLE_1_ANAGRAPHIC = (
    "articles_1_anag",
    re.compile(
      r"^articles_1_anag_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("ARCOD", "export_ts"),
  )
  ARTICLE_5_PRICES = (
    "articles_5_prices",
    re.compile(
      r"^articles_5_prices_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("ARCOD", "export_ts"),
  )
  INVENTORY = (
    "inventory",
    re.compile(
      r"^inventory_(?P<reference_date>\d{8})_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("Codice_articolo", "reference_date", "export_ts"),
  )
  SUPPLIERS = (
    "suppliers",
    re.compile(
      r"^(?:fornitori|suppliers)_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("PCCOD", "export_ts"),
  )
  ARTICLES_NATURES = (
    "articles_natures",
    re.compile(
      r"^(?:articles_natures)_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("Codice", "export_ts"),
  )
  ARTICLES_CATEGORIES = (
    "articles_categories",
    re.compile(
      r"^(?:articles_categories)_(?P<export_date>\d{4}-\d{2}-\d{2})_(?P<export_time>\d{2}-\d{2})\.csv$",
      re.IGNORECASE,
    ),
    ("Codice", "export_ts"),
  )

  def __init__(
    self,
    group_name: str,
    filename_regex: re.Pattern,
    sort_columns: tuple[str, ...] = (),
  ):
    self._group_name = group_name
    self._filename_regex = filename_regex
    self._sort_columns = sort_columns

  @staticmethod
  def selectGroupByFileName(fullName: str) -> "CsvGroup":
    """
    Inspects `fullName` and resolves the matching CsvGroup enum constant
    based on its prefix/pattern. Throws InvalidFileName if the filename does
    not match any supported group.
    """
    if not fullName or not isinstance(fullName, str):
      raise InvalidFileName(f"Filename must be a non-empty string, got: {fullName!r}")

    basename = os.path.basename(fullName.strip())
    for group in CsvGroup:
      if group._filename_regex.match(basename):
        # Validate date/time values inside the filename as well
        group.parseFileName(basename)
        return group

    raise InvalidFileName(
      f"File '{basename}' does not match any supported Mexal CSV export pattern."
    )

  def getGroupName(self) -> str:
    """
    Returns the sanitized lowercase SQL identifier for the group, used as the
    base name for unified group tables (`<group>_all`) and latest views (`<group>`).
    """
    return self._group_name

  def getSortColumns(self) -> tuple[str, ...]:
    """
    Returns the preferred sort key columns for ordering `<group>_all` so DuckDB
    builds tight min/max zone maps and optimal columnar compression.
    """
    return self._sort_columns

  def parseFileName(self, fullName: str) -> dict[str, str]:
    """
    Extracts structured metadata tokens embedded in `fullName` via regular expressions
    and validates their calendar dates/times. Throws InvalidFileName if parsing fails.
    """
    if not fullName or not isinstance(fullName, str):
      raise InvalidFileName(f"Filename must be a non-empty string, got: {fullName!r}")

    basename = os.path.basename(fullName.strip())
    match = self._filename_regex.match(basename)
    if not match:
      raise InvalidFileName(
        f"File '{basename}' does not match pattern for group {self.name} "
        f"({self._filename_regex.pattern})."
      )

    groups = match.groupdict()
    result: dict[str, str] = {}

    if "reference_date" in groups:
      raw_ref = groups["reference_date"]
      try:
        ref_dt = datetime.strptime(raw_ref, "%Y%m%d")
      except ValueError as exc:
        raise InvalidFileName(
          f"Invalid reference_date '{raw_ref}' in file '{basename}': {exc}"
        ) from exc
      result["reference_date"] = ref_dt.strftime("%Y-%m-%d")

    export_date = groups.get("export_date", "")
    export_time = groups.get("export_time", "")
    try:
      exp_dt = datetime.strptime(f"{export_date}_{export_time}", "%Y-%m-%d_%H-%M")
    except ValueError as exc:
      raise InvalidFileName(
        f"Invalid export timestamp '{export_date}_{export_time}' in file '{basename}': {exc}"
      ) from exc

    result["export_date"] = exp_dt.strftime("%Y-%m-%d")
    result["export_time"] = exp_dt.strftime("%H:%M")
    result["export_ts"] = exp_dt.strftime("%Y-%m-%d %H:%M")
    return result

  def defineViewColumnsFromFileNameArgs(self, args: dict[str, str]) -> list[str]:
    """
    Converts the parsed filename arguments (`args`) into DuckDB SQL projection
    expressions to be included as synthetic metadata columns in the per-file view.
    """
    if not args:
      return []

    projections: list[str] = []
    if self is CsvGroup.INVENTORY and "reference_date" in args:
      escaped_ref = str(args["reference_date"]).replace("'", "''")
      projections.append(f"'{escaped_ref}' AS \"reference_date\"")

    if "export_ts" in args:
      escaped_ts = str(args["export_ts"]).replace("'", "''")
      projections.append(f"'{escaped_ts}' AS \"export_ts\"")

    return projections
