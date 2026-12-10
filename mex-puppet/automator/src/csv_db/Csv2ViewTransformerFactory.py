"""Factory for creating Csv2ViewTransformer instances from CsvInfo objects."""

from __future__ import annotations

from .Csv2ViewTransformer import Csv2ViewTransformer
from .CsvGroup import CsvGroup
from .CsvInfo import CsvInfo
from .errors import CsvInfoNotSupported


class Csv2ViewTransformerFactory:
  """
  Factory class that validates CsvInfo objects and instantiates
  Csv2ViewTransformer instances for DuckDbInitializer.
  """

  def getViewTransformer(self, csvInfo: CsvInfo) -> Csv2ViewTransformer:
    """
    Validates that `csvInfo` and its `csvInfo.groupName` are supported and
    returns a new Csv2ViewTransformer(csvInfo) instance. Throws CsvInfoNotSupported
    if `csvInfo` belongs to an unsupported group or has invalid/empty metadata.
    """
    if not isinstance(csvInfo, CsvInfo):
      raise CsvInfoNotSupported(
        f"Expected a CsvInfo instance, got: {type(csvInfo).__name__}"
      )

    if not isinstance(csvInfo.groupName, CsvGroup):
      raise CsvInfoNotSupported(
        f"Unsupported CSV group '{csvInfo.groupName!r}' for file '{csvInfo.fullName}'."
      )

    if not csvInfo.headerNames:
      raise CsvInfoNotSupported(
        f"CSV file '{csvInfo.fullName}' is empty or contains no valid header columns."
      )

    return Csv2ViewTransformer(csvInfo)
