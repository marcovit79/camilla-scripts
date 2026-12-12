from __future__ import annotations

import argparse
import csv
import os
import re

import pandas as pd
from striprtf.striprtf import rtf_to_text


class RtfArticlesCategoriesParser:
  """Parser for Passepartout Mexal RTF article categories exports (STAMPA ANAGRAFICA GRUPPI MERCEOLOGICI) using striprtf."""

  CSV_HEADERS = [
    "Codice",
    "Descrizione",
    "Codice padre",
    "Descrizione padre",
    "Creazione",
    "Aggiornamento",
  ]

  _HEADER_PATTERN = re.compile(
    r"^\s*Codice\s+merceologico\s+Codice\s+merceologico\s+padre\s+Creazione\s+Aggiornam\.?\s*$"
  )
  _PAGE_HEADER_PATTERN = re.compile(
    r"\bSTAMPA\s+ANAGRAFICA\s+GRUPPI\s+MERCEOLOGICI\b|\bPag\.\s*\d+\b"
  )

  @staticmethod
  def _split_code_and_description(block: str) -> tuple[str, str]:
    text = block.strip()
    if not text:
      return "", ""
    parts = text.split(None, 1)
    code = parts[0]
    description = parts[1].strip() if len(parts) > 1 else ""
    return code, description

  @classmethod
  def parse_rtf(cls, rtf_path: str) -> list[list[str]]:
    """
    Extracts article category rows from a Mexal STAMPA ANAGRAFICA GRUPPI MERCEOLOGICI
    RTF file using striprtf.
    Column offsets are derived dynamically from the fixed-width table header line
    (`Codice merceologico  Codice merceologico padre  Creazione  Aggiornam.`) so
    multi-page exports, variable padding, root categories without a parent, and
    blank update dates are handled reliably.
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
          line.index("Codice merceologico"),
          line.index("Codice merceologico padre"),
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
      codice, descrizione = cls._split_code_and_description(str(line[c0:c1]))
      codice_padre, descrizione_padre = cls._split_code_and_description(str(line[c1:c2]))
      creazione = str(line[c2:c3]).strip()
      aggiornamento = str(line[c3:]).strip()

      if not codice or not descrizione:
        continue

      rows.append([
        codice,
        descrizione,
        codice_padre,
        descrizione_padre,
        creazione,
        aggiornamento,
      ])

    return rows

  @classmethod
  def to_dataframe(cls, rtf_path: str) -> pd.DataFrame:
    """
    Parses a Mexal STAMPA ANAGRAFICA GRUPPI MERCEOLOGICI RTF file into a pandas
    DataFrame where every column is explicitly typed as string ('string' dtype).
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
    Converts a Mexal STAMPA ANAGRAFICA GRUPPI MERCEOLOGICI RTF file to a UTF-8
    semicolon-separated CSV file with all columns handled as strings.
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


def main():
  parser = argparse.ArgumentParser(
    description="Convert a Mexal STAMPA ANAGRAFICA GRUPPI MERCEOLOGICI RTF file to CSV."
  )
  parser.add_argument("rtf_path", help="Path to the input .rtf file.")
  parser.add_argument(
    "-o",
    "--output",
    dest="csv_path",
    default=None,
    help="Path to the output .csv file (defaults to replacing .rtf with .csv).",
  )
  parser.add_argument(
    "--quote-strings",
    action="store_true",
    help="Quote all CSV fields.",
  )
  args = parser.parse_args()
  out_path = RtfArticlesCategoriesParser.convert_to_csv(
    args.rtf_path,
    csv_path=args.csv_path,
    quote_strings=args.quote_strings,
  )
  print(f"Converted '{args.rtf_path}' -> '{out_path}'")


if __name__ == "__main__":
  main()
