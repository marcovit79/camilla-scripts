"""Domain exceptions for init-spark."""


class InvalidFileName(Exception):
  """
  Thrown when a CSV file in the download directory does not match any known
  Mexal export naming convention or contains malformed date/timestamp tokens.
  """

  def __init__(self, message: str):
    super().__init__(message)
    self._message = str(message)

  @property
  def message(self) -> str:
    return self._message


class CsvInfoNotSupported(Exception):
  """
  Thrown by Csv2ViewTransformerFactory when a given CsvInfo (or its CsvGroup)
  is not supported or cannot be transformed.
  """

  def __init__(self, message: str):
    super().__init__(message)
    self._message = str(message)

  @property
  def message(self) -> str:
    return self._message
