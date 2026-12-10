"""Immutable SqlStatement value object representing a parsed SQL statement from a script file."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SqlStatement:
  """
  Immutable value object holding an optional description (from a leading `===`
  separator line) and the executable SQL statement text.
  """

  description: str
  sql: str

  def __init__(self, description: str, sql: str):
    object.__setattr__(self, "description", str(description or "").strip())
    object.__setattr__(self, "sql", str(sql or "").strip())
