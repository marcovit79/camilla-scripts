#!/usr/bin/env python3
"""Parser for Passepartout Mexal RTF warehouse journal exports (-GIORMAG)."""

from __future__ import annotations

import argparse
import csv
import os
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
  import pandas as pd


class RtfWarehouseJournalParser:
  """
  Parser for Passepartout Mexal RTF warehouse journal exports (-GIORMAG /
  "GIORNALE DI MAGAZZINO").

  Flattens the two-level master-detail structure (document header -> article
  movement rows) into a single tabular CSV where every value is kept as a
  string so leading zeros (e.g. article codes) and Italian-locale numbers
  ('.' thousands separator, ',' decimal separator) are preserved verbatim.
  """

  CSV_HEADERS = [
    "Data",
    "Documento",
    "Sigla documento",
    "Cod. causale",
    "Causale",
    "Cod. cliente/fornitore",
    "Codice articolo",
    "Descrizione articolo",
    "Quantita",
    "UM",
    "Valore",
    "Valuta",
    "Segno movimento",
    "Tipo movimento",
    "Magazzino",
  ]

  CSV_HEADERS_WITH_CLIENTE_FORNITORE = [
    "Data",
    "Documento",
    "Sigla documento",
    "Cod. causale",
    "Causale",
    "Cod. cliente/fornitore",
    "Cliente/Fornitore",
    "Codice articolo",
    "Descrizione articolo",
    "Quantita",
    "UM",
    "Valore",
    "Valuta",
    "Segno movimento",
    "Tipo movimento",
    "Magazzino",
  ]

  def __init__(self, include_cliente_fornitore: bool = False) -> None:
    """
    Args:
      include_cliente_fornitore: If True, include the 'Cliente/Fornitore'
        column in parsed rows and destination CSV files. Defaults to False.
    """
    self.include_cliente_fornitore = include_cliente_fornitore

  @property
  def csv_headers(self) -> list[str]:
    if self.include_cliente_fornitore:
      return list(self.CSV_HEADERS_WITH_CLIENTE_FORNITORE)
    return list(self.CSV_HEADERS)

  _SKIP_DESTINATIONS = frozenset({
    "fonttbl",
    "colortbl",
    "stylesheet",
    "info",
    "pict",
    "object",
    "header",
    "footer",
    "headerl",
    "headerr",
    "headerf",
    "footerl",
    "footerr",
    "footerf",
    "listtable",
    "listoverridetable",
    "revtbl",
    "rsidtbl",
    "generator",
    "*",
  })

  _RTF_TOKEN_RE = re.compile(
    r"\\([a-zA-Z]+)(-?\d+)? ?"  # control word: \word[param][optional space]
    r"|\\'([0-9a-fA-F]{2})"     # hex escape: \'hh
    r"|\\([^a-zA-Z0-9\r\n])"    # control symbol: \\, \{, \}, \*, \~, etc.
    r"|([{}])"                  # group delimiters
    r"|(\r\n|\r|\n)"            # raw line breaks (ignored in RTF)
    r"|([^\\{}\r\n]+)"          # plain text run
  )

  _CAUSALE_RE = re.compile(r"^(\d+)\s+(.+)$")
  _CLIFORN_RE = re.compile(r"^(\d+(?:\.\d+)+)\s+(.+)$")
  _NUM_UNIT_RE = re.compile(r"^(-?\d{1,3}(?:\.\d{3})*(?:,\d+)?)\s*(.*)$")
  _MOVIMENTO_RE = re.compile(r"^([+-])\s+(.+?)\s+Mag\s+(.+)$", re.IGNORECASE)

  @classmethod
  def rtf_to_text(cls, rtf_content: str, encoding: str = "cp1252") -> str:
    """
    Lightweight, standard-library RTF-to-plain-text extractor preserving
    paragraphs (`\\par`) as newlines and tabs (`\\tab`) as tab characters.
    """
    out: list[str] = []
    # Stack entries store (uc_skip_count, is_ignorable_group)
    stack: list[tuple[int, bool]] = [(1, False)]
    uc = 1
    ignorable = False
    skip_chars = 0
    just_opened_group = False

    for match in cls._RTF_TOKEN_RE.finditer(rtf_content):
      word, param, hex_val, sym, brace, newline, text = match.groups()

      if brace:
        if brace == "{":
          stack.append((uc, ignorable))
          just_opened_group = True
        else:
          if len(stack) > 1:
            uc, ignorable = stack.pop()
          just_opened_group = False
        continue

      if newline:
        continue

      if word:
        if just_opened_group and word in cls._SKIP_DESTINATIONS:
          ignorable = True
        just_opened_group = False

        if ignorable:
          continue

        if word in ("par", "line"):
          out.append("\n")
        elif word == "tab":
          out.append("\t")
        elif word == "uc" and param is not None:
          uc = max(0, int(param))
        elif word == "u" and param is not None:
          codepoint = int(param)
          if codepoint < 0:
            codepoint += 65536
          out.append(chr(codepoint))
          skip_chars = uc
        continue

      if sym:
        if just_opened_group and sym == "*":
          ignorable = True
        just_opened_group = False

        if ignorable:
          continue

        if sym in ("\\", "{", "}"):
          if skip_chars > 0:
            skip_chars -= 1
          else:
            out.append(sym)
        elif sym == "~":
          out.append("\u00a0")
        elif sym == "_":
          out.append("-")
        continue

      if hex_val:
        just_opened_group = False
        if ignorable:
          continue
        if skip_chars > 0:
          skip_chars -= 1
        else:
          out.append(bytes.fromhex(hex_val).decode(encoding, errors="replace"))
        continue

      if text:
        just_opened_group = False
        if ignorable:
          continue
        if skip_chars > 0:
          if skip_chars >= len(text):
            skip_chars -= len(text)
            continue
          text = text[skip_chars:]
          skip_chars = 0
        out.append(text)

    return "".join(out)

  def _parse_document_header(self, cols: list[str]) -> list[str]:
    data = cols[0]
    documento = cols[1]
    causale_raw = cols[2]
    cliforn_raw = cols[3]

    sigla_doc = documento.split()[0] if documento else ""

    causale_match = self._CAUSALE_RE.match(causale_raw)
    if causale_match:
      cod_causale, causale = causale_match.group(1), causale_match.group(2).strip()
    else:
      cod_causale, causale = "", causale_raw

    cliforn_match = self._CLIFORN_RE.match(cliforn_raw)
    if cliforn_match:
      cod_cliforn, cliforn = cliforn_match.group(1), cliforn_match.group(2).strip()
    else:
      cod_cliforn, cliforn = "", cliforn_raw

    header_fields = [
      data,
      documento,
      sigla_doc,
      cod_causale,
      causale,
      cod_cliforn,
    ]
    if self.include_cliente_fornitore:
      header_fields.append(cliforn)
    return header_fields

  @classmethod
  def _parse_item_row(cls, cols: list[str]) -> list[str]:
    articolo_raw = cols[0]
    quantita_raw = cols[1]
    valore_raw = cols[2]
    movimento_raw = cols[3]

    if " - " in articolo_raw:
      codice_articolo, descrizione_articolo = articolo_raw.split(" - ", 1)
      codice_articolo = codice_articolo.strip()
      descrizione_articolo = descrizione_articolo.strip()
    else:
      codice_articolo, descrizione_articolo = "", articolo_raw

    qty_match = cls._NUM_UNIT_RE.match(quantita_raw)
    if qty_match:
      quantita, um = qty_match.group(1), qty_match.group(2).strip()
    else:
      quantita, um = quantita_raw, ""

    if not valore_raw:
      valore, valuta = "", ""
    else:
      val_match = cls._NUM_UNIT_RE.match(valore_raw)
      if val_match:
        valore, valuta = val_match.group(1), val_match.group(2).strip()
      else:
        valore, valuta = valore_raw, ""

    mov_match = cls._MOVIMENTO_RE.match(movimento_raw)
    if mov_match:
      segno_mov, tipo_mov, magazzino = (
        mov_match.group(1),
        mov_match.group(2).strip(),
        mov_match.group(3).strip(),
      )
    else:
      segno_mov, tipo_mov, magazzino = "", movimento_raw, ""

    return [
      codice_articolo,
      descrizione_articolo,
      quantita,
      um,
      valore,
      valuta,
      segno_mov,
      tipo_mov,
      magazzino,
    ]

  def parse_rtf(self, rtf_path: str, encoding: str = "cp1252") -> list[list[str]]:
    """
    Extracts flattened warehouse journal rows from a Mexal -GIORMAG RTF file.
    Each returned row combines the current document header fields with one
    article movement row.
    """
    with open(rtf_path, "r", encoding=encoding) as f:
      rtf_content = f.read()

    plain_text = self.rtf_to_text(rtf_content, encoding=encoding)
    rows: list[list[str]] = []
    current_doc: list[str] | None = None

    for line in plain_text.splitlines():
      if not line.strip():
        continue

      parts = [cell.strip() for cell in line.split("\t")]

      # Document header row: leading \tab + 4 columns (Data, Documento, Causale, Cliente/Fornitore)
      if len(parts) == 5 and parts[0] == "":
        if parts[1] == "Data" and parts[2] == "Documento":
          continue
        current_doc = self._parse_document_header(parts[1:5])
        continue

      # Article movement row: leading \tab + 4 populated columns + trailing \tab
      if len(parts) == 6 and parts[0] == "":
        if parts[1] == "Codice Articolo e Descrizione":
          continue
        if current_doc is None:
          raise ValueError(f"Encountered item row before any document header: {line!r}")
        rows.append(current_doc + self._parse_item_row(parts[1:5]))

    return rows

  def to_dataframe(self, rtf_path: str, encoding: str = "cp1252") -> pd.DataFrame:
    """
    Parses a Mexal -GIORMAG RTF file into a pandas DataFrame with every column
    typed as string ('string' dtype).
    """
    import pandas as pd

    rows = self.parse_rtf(rtf_path, encoding=encoding)
    df = pd.DataFrame(rows, columns=self.csv_headers, dtype="string")
    return df.astype("string")

  def convert_to_csv(
    self,
    rtf_path: str,
    csv_path: str | None = None,
    quote_strings: bool = False,
    sep: str = ";",
    encoding: str = "cp1252",
  ) -> str:
    """
    Converts a Mexal -GIORMAG RTF file to a delimited UTF-8 CSV file.
    Returns the path to the generated CSV file.
    """
    if csv_path is None:
      base, _ = os.path.splitext(rtf_path)
      csv_path = f"{base}.csv"

    rows = self.parse_rtf(rtf_path, encoding=encoding)
    quoting = csv.QUOTE_ALL if quote_strings else csv.QUOTE_MINIMAL

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
      writer = csv.writer(f, delimiter=sep, quoting=quoting, lineterminator="\n")
      writer.writerow(self.csv_headers)
      writer.writerows(rows)

    return csv_path


def main() -> None:
  parser = argparse.ArgumentParser(
    description="Convert a Mexal -GIORMAG (Giornale di Magazzino) RTF export to CSV."
  )
  parser.add_argument("input_rtf", help="Path to the input .rtf file")
  parser.add_argument(
    "-o",
    "--output",
    default=None,
    help="Path to the output .csv file (defaults to <input_basename>.csv)",
  )
  parser.add_argument(
    "--sep",
    default=";",
    help="CSV field delimiter (default: ';')",
  )
  parser.add_argument(
    "--quote-all",
    action="store_true",
    help="Quote all CSV fields instead of minimal quoting",
  )
  parser.add_argument(
    "--encoding",
    default="cp1252",
    help="Input RTF character encoding (default: cp1252)",
  )
  parser.add_argument(
    "--include-cliente-fornitore",
    action="store_true",
    help="Include the 'Cliente/Fornitore' column in the output CSV (excluded by default)",
  )
  args = parser.parse_args()

  journal_parser = RtfWarehouseJournalParser(
    include_cliente_fornitore=args.include_cliente_fornitore
  )
  out_path = journal_parser.convert_to_csv(
    args.input_rtf,
    csv_path=args.output,
    quote_strings=args.quote_all,
    sep=args.sep,
    encoding=args.encoding,
  )
  with open(out_path, "r", encoding="utf-8", newline="") as f:
    row_count = sum(1 for _ in csv.reader(f, delimiter=args.sep)) - 1
  print(f"Converted {args.input_rtf} -> {out_path} ({row_count} rows)")


if __name__ == "__main__":
  main()
