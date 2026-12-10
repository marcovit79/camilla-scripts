"""DuckDB CSV database initializer package for mexal-automator."""

from .Csv2ViewTransformer import Csv2ViewTransformer
from .Csv2ViewTransformerFactory import Csv2ViewTransformerFactory
from .CsvGroup import CsvGroup
from .CsvInfo import CsvInfo
from .CsvRepository import CsvRepository
from .DuckDbInitializer import DuckDbInitializer
from .SqlClient import SqlClient
from .SqlScriptRepository import SqlScriptRepository
from .SqlStatement import SqlStatement
from .errors import CsvInfoNotSupported, InvalidFileName

__all__ = [
  "Csv2ViewTransformer",
  "Csv2ViewTransformerFactory",
  "CsvGroup",
  "CsvInfo",
  "CsvInfoNotSupported",
  "CsvRepository",
  "DuckDbInitializer",
  "InvalidFileName",
  "SqlClient",
  "SqlScriptRepository",
  "SqlStatement",
]
