"""CsvRepository for recursively scanning the download directory and building CsvInfo objects."""

from __future__ import annotations

import codecs
import os

from CsvGroup import CsvGroup
from CsvInfo import CsvInfo
from errors import CsvInfoNotSupported


class CsvRepository:
  """
  Data-access component responsible for recursively scanning the download directory
  (including dated subdirectories, while skipping `tmp/` and hidden directories)
  and constructing CsvInfo metadata objects from physical files on disk.
  """

  SKIPPED_DIRS = frozenset({"tmp"})

  def __init__(self, csvFolder: str, recursive: bool = True):
    self._csvFolder = os.path.abspath(csvFolder) if csvFolder else ""
    self._recursive = bool(recursive)

  @property
  def csvFolder(self) -> str:
    return self._csvFolder

  @property
  def recursive(self) -> bool:
    return self._recursive

  @staticmethod
  def _detect_encoding(full_path: str) -> str:
    """
    Detects whether the CSV file is valid UTF-8; falls back to Windows-1252 (`cp1252`),
    which is used by Passepartout Mexal CSV exports.
    """
    decoder = codecs.getincrementaldecoder("utf-8")(errors="strict")
    try:
      with open(full_path, "rb") as f:
        while True:
          chunk = f.read(65536)
          if not chunk:
            break
          decoder.decode(chunk, final=False)
        decoder.decode(b"", final=True)
      return "utf-8"
    except UnicodeDecodeError:
      return "cp1252"

  def listAllCsv(self) -> list[str]:
    """
    Lists all regular `.csv` files in `csvFolder` (and subdirectories when
    `recursive=True`, skipping `tmp/` and hidden directories), returning
    alphabetically sorted paths relative to `csvFolder`.
    """
    if not self._csvFolder or not os.path.exists(self._csvFolder):
      return []

    csv_files: list[str] = []
    if not self._recursive:
      for name in sorted(os.listdir(self._csvFolder)):
        full_path = os.path.join(self._csvFolder, name)
        if os.path.isfile(full_path) and name.lower().endswith(".csv"):
          csv_files.append(name)
      return csv_files

    for root, dirs, files in os.walk(self._csvFolder):
      dirs[:] = sorted(
        d
        for d in dirs
        if d.lower() not in self.SKIPPED_DIRS and not d.startswith(".")
      )
      for name in sorted(files):
        if not name.lower().endswith(".csv"):
          continue
        full_path = os.path.join(root, name)
        if os.path.isfile(full_path):
          rel_path = os.path.relpath(full_path, self._csvFolder)
          csv_files.append(rel_path)

    return sorted(csv_files)

  def getCsvInfo(self, csvFullName: str) -> CsvInfo:
    """
    Opens the specified CSV file inside `csvFolder` (accepting a relative path,
    absolute path, or plain filename), detects its text encoding (`utf-8` vs
    `cp1252`), reads the first header line, splits it on `;` (recording and
    stripping any trailing empty column), resolves the CsvGroup and nameArgs,
    and returns an immutable CsvInfo instance.
    """
    if os.path.isabs(csvFullName) and os.path.isfile(csvFullName):
      full_path = csvFullName
    else:
      candidate = os.path.join(self._csvFolder, csvFullName)
      if os.path.isfile(candidate):
        full_path = candidate
      else:
        full_path = os.path.join(self._csvFolder, os.path.basename(csvFullName))

    if not os.path.isfile(full_path):
      raise FileNotFoundError(f"CSV file not found at '{full_path}'.")

    file_name = os.path.basename(full_path)
    group = CsvGroup.selectGroupByFileName(file_name)
    name_args = group.parseFileName(file_name)
    encoding = self._detect_encoding(full_path)
    open_encoding = "utf-8-sig" if encoding == "utf-8" else encoding

    with open(full_path, "r", encoding=open_encoding, errors="replace") as f:
      header_line = f.readline()

    raw_header = header_line.rstrip("\r\n")
    if raw_header.lstrip().startswith("{\\rtf"):
      raise CsvInfoNotSupported(
        f"File '{file_name}' appears to be an RTF document rather than a CSV file."
      )
    has_trailing_delimiter = False
    if not raw_header.strip():
      header_names: list[str] = []
    else:
      raw_parts = raw_header.split(";")
      if len(raw_parts) > 1 and raw_parts[-1].strip() == "":
        has_trailing_delimiter = True
        raw_parts = raw_parts[:-1]
      header_names = [part.strip() for part in raw_parts]

    return CsvInfo(
      fullName=file_name,
      fullPath=full_path,
      groupName=group,
      nameArgs=name_args,
      headerNames=header_names,
      encoding=encoding,
      hasTrailingDelimiter=has_trailing_delimiter,
    )
