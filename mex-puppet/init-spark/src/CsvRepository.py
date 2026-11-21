"""CsvRepository for scanning the download directory and building CsvInfo objects."""

from __future__ import annotations

import os

from CsvGroup import CsvGroup
from CsvInfo import CsvInfo


class CsvRepository:
  """
  Data-access component responsible for scanning the shared download directory
  and constructing CsvInfo metadata objects from physical files on disk.
  """

  def __init__(self, csvFolder: str):
    self._csvFolder = os.path.abspath(csvFolder) if csvFolder else ""

  @property
  def csvFolder(self) -> str:
    return self._csvFolder

  def listAllCsv(self) -> list[str]:
    """
    Lists all regular files in `csvFolder` whose filenames end with `.csv`
    (case-insensitive, sorted alphabetically).
    """
    if not self._csvFolder or not os.path.exists(self._csvFolder):
      return []

    csv_files: list[str] = []
    for name in sorted(os.listdir(self._csvFolder)):
      full_path = os.path.join(self._csvFolder, name)
      if os.path.isfile(full_path) and name.lower().endswith(".csv"):
        csv_files.append(name)
    return csv_files

  def getCsvInfo(self, csvFullName: str) -> CsvInfo:
    """
    Opens the specified CSV file inside `csvFolder`, reads the first header line,
    splits it on `;` (stripping trailing empty columns), resolves the CsvGroup
    and nameArgs from `csvFullName`, and returns an immutable CsvInfo instance.
    """
    file_name = os.path.basename(csvFullName)
    if os.path.isabs(csvFullName) and os.path.exists(csvFullName):
      full_path = csvFullName
    else:
      full_path = os.path.join(self._csvFolder, file_name)

    if not os.path.isfile(full_path):
      raise FileNotFoundError(f"CSV file not found at '{full_path}'.")

    group = CsvGroup.selectGroupByFileName(file_name)
    name_args = group.parseFileName(file_name)

    with open(full_path, "r", encoding="utf-8", errors="replace") as f:
      header_line = f.readline()

    raw_header = header_line.rstrip("\r\n")
    if not raw_header.strip():
      header_names: list[str] = []
    else:
      raw_parts = raw_header.split(";")
      if len(raw_parts) > 1 and raw_parts[-1].strip() == "":
        raw_parts = raw_parts[:-1]
      header_names = [part.strip() for part in raw_parts]

    return CsvInfo(
      fullName=file_name,
      fullPath=full_path,
      groupName=group,
      nameArgs=name_args,
      headerNames=header_names,
    )
