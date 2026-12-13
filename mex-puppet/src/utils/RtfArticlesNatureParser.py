import csv
import os
import re

import pandas as pd
from striprtf.striprtf import rtf_to_text


class RtfArticlesNatureParser:
  """Parser for Passepartout Mexal RTF article natures exports (STAMPA NATURE) using striprtf."""

  CSV_HEADERS = [
    "Codice",
    "Descrizione",
    "Creazione",
    "Aggiornamento",
  ]

  _HEADER_PATTERN = re.compile(
    r"^\s*Codice\s+Descrizione\s+Creazione\s+Aggiornam\.?\s*$"
  )
  _PAGE_HEADER_PATTERN = re.compile(r"\bSTAMPA\s+NATURE\b|\bPag\.\s*\d+\b")

  @classmethod
  def parse_rtf(cls, rtf_path: str) -> list[list[str]]:
    """
    Extracts article nature rows from a Mexal STAMPA NATURE RTF file using striprtf.
    Column offsets are derived dynamically from the fixed-width table header line
    (`Codice  Descrizione  Creazione  Aggiornam.`) so multi-page exports, variable
    padding, and blank update dates are handled reliably.
    Returns a list of rows where every cell is explicitly handled as a string.
    """
    with open(rtf_path, "r", encoding="cp1252") as f:
      rtf_content = f.read()

    plain_text = rtf_to_text(rtf_content)
    rows: list[list[str]] = []
    col_starts: list[int] | None = None
    in_table = False

    for line in plain_text.splitlines():
      stripped = line.strip()
      if not stripped:
        continue

      if cls._HEADER_PATTERN.match(line):
        col_starts = [
          line.index("Codice"),
          line.index("Descrizione"),
          line.index("Creazione"),
          line.index("Aggiornam"),
        ]
        in_table = True
        continue

      if stripped.startswith("Ultima pagina.") or cls._PAGE_HEADER_PATTERN.search(line):
        in_table = False
        continue

      if not in_table or col_starts is None:
        continue

      # Skip non-data lines containing tabs (e.g. underline/rule separator lines)
      if "\t" in line:
        continue

      c0, c1, c2, c3 = col_starts
      codice = str(line[c0:c1]).strip()
      descrizione = str(line[c1:c2]).strip()
      creazione = str(line[c2:c3]).strip()
      aggiornamento = str(line[c3:]).strip()

      if not codice or not descrizione:
        continue

      rows.append([codice, descrizione, creazione, aggiornamento])

    return rows

  @classmethod
  def to_dataframe(cls, rtf_path: str) -> pd.DataFrame:
    """
    Parses a Mexal STAMPA NATURE RTF file into a pandas DataFrame where every
    column is explicitly typed as string ('string' dtype).
    """
    rows = cls.parse_rtf(rtf_path)
    df = pd.DataFrame(rows, columns=cls.CSV_HEADERS, dtype="string")
    return df.astype("string")

  @classmethod
  def convert_to_csv(
    cls,
    rtf_path: str,
    csv_path: str | None = None,
    quote_strings: bool = False,
  ) -> str:
    """
    Converts a Mexal STAMPA NATURE RTF file to a UTF-8 semicolon-separated CSV
    file with all columns handled as strings.
    Returns the path to the generated CSV file.
    """
    if csv_path is None:
      base, _ = os.path.splitext(rtf_path)
      csv_path = f"{base}.csv"

    df = cls.to_dataframe(rtf_path)
    quoting = csv.QUOTE_ALL if quote_strings else csv.QUOTE_MINIMAL
    df.to_csv(
      csv_path,
      sep=";",
      index=False,
      encoding="utf-8",
      quoting=quoting,
    )
    return csv_path
