"""Immutable CsvInfo value object representing metadata of a discovered CSV file."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .CsvGroup import CsvGroup


@dataclass(frozen=True)
class CsvInfo:
  """
  Immutable value object holding all discovered filesystem and header metadata
  for a single exported .csv file.
  """

  fullName: str
  fullPath: str
  groupName: CsvGroup
  nameArgs: Mapping[str, str]
  headerNames: tuple[str, ...]
  encoding: str = "utf-8"
  hasTrailingDelimiter: bool = False

  def __init__(
    self,
    fullName: str,
    fullPath: str,
    groupName: CsvGroup,
    nameArgs: Mapping[str, str],
    headerNames: list[str] | tuple[str, ...],
    encoding: str = "utf-8",
    hasTrailingDelimiter: bool = False,
  ):
    object.__setattr__(self, "fullName", str(fullName))
    object.__setattr__(self, "fullPath", str(fullPath))
    object.__setattr__(self, "groupName", groupName)
    object.__setattr__(self, "nameArgs", MappingProxyType(dict(nameArgs or {})))
    object.__setattr__(self, "headerNames", tuple(str(h) for h in (headerNames or ())))
    object.__setattr__(self, "encoding", str(encoding or "utf-8"))
    object.__setattr__(self, "hasTrailingDelimiter", bool(hasTrailingDelimiter))
