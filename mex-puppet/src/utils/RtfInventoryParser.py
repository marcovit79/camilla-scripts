import argparse
import csv
import glob
import os

import pandas as pd
from striprtf.striprtf import rtf_to_text


class RtfInventoryParser:
  """Parser for Passepartout Mexal RTF inventory exports (-INVARTM) using striprtf."""

  CSV_HEADERS = [
    "Codice articolo",
    "Descrizione articolo",
    "Cod. secondario",
    "UM",
    "Inventario",
    "Carico",
    "Scarico",
    "Esistenza",
    "Prezzo",
    "Flag prezzo",
    "Valore",
  ]

  @classmethod
  def parse_rtf(cls, rtf_path: str) -> list[list[str]]:
    """
    Extracts inventory table rows from a Mexal RTF file using striprtf.
    Returns a list of rows, where every cell is explicitly handled as a string
    and numbers are preserved in Italian locale format ('.' thousands, ',' decimal).
    """
    with open(rtf_path, "r", encoding="cp1252") as f:
      rtf_content = f.read()

    plain_text = rtf_to_text(rtf_content)
    rows: list[list[str]] = []

    for line in plain_text.splitlines():
      if not line.strip():
        continue

      parts = [str(cell).strip() for cell in line.split("\t")]

      # In Mexal RTF exports, article rows start with a leading \tab followed by 10 columns,
      # whereas header lines (like 'Valorizzato a:') have trailing empty tabs or a different count.
      if len(parts) != 11 or parts[0] != "" or parts[1] == "Valorizzato a:":
        continue

      cleaned = [str(c) for c in parts[1:]]

      # Separate trailing 'u' flag (Prezzo ultimo) from Prezzo column (index 8)
      prezzo_raw = str(cleaned[8])
      flag_prezzo = ""
      if prezzo_raw and prezzo_raw[-1].isalpha():
        flag_prezzo = str(prezzo_raw[-1])
        prezzo_val = str(prezzo_raw[:-1])
      else:
        prezzo_val = prezzo_raw

      row: list[str] = [
        str(cleaned[0]),  # Codice articolo
        str(cleaned[1]),  # Descrizione articolo
        str(cleaned[2]),  # Cod. secondario
        str(cleaned[3]),  # UM
        str(cleaned[4]),  # Inventario
        str(cleaned[5]),  # Carico
        str(cleaned[6]),  # Scarico
        str(cleaned[7]),  # Esistenza
        str(prezzo_val),  # Prezzo
        str(flag_prezzo), # Flag prezzo
        str(cleaned[9]),  # Valore
      ]
      rows.append(row)

    return rows

  @classmethod
  def to_dataframe(cls, rtf_path: str) -> pd.DataFrame:
    """
    Parses a Mexal RTF inventory file into a pandas DataFrame where every column
    is explicitly typed as string ('string' dtype) so leading zeros and Italian
    locale numbers are preserved without float conversion.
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
    Converts a Mexal RTF inventory file to a semicolon-separated CSV file
    with all columns handled as strings and numbers formatted in Italian locale.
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

