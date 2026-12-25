"""SqlClient wrapper around DuckDB for managing connections and executing SQL."""

from __future__ import annotations

from collections.abc import Iterator
import os
from typing import Any

import duckdb


class SqlClient:
  """
  Wrapper around a DuckDB connection (`duckdb.DuckDBPyConnection`) that manages
  connection lifecycle, health checks, and SQL execution.

  Supports either opening a database by path (`:memory:` or a `.duckdb` file)
  or wrapping an externally managed `duckdb.DuckDBPyConnection` (in which case
  `close()` does not close the caller's connection).
  """

  def __init__(
    self,
    databasePath: str = ":memory:",
    connection: duckdb.DuckDBPyConnection | None = None,
  ):
    self._databasePath = str(databasePath or ":memory:").strip()
    self._conn: duckdb.DuckDBPyConnection | None = connection
    self._ownsConnection = connection is None
    self._isConnected = connection is not None

  @property
  def databasePath(self) -> str:
    return self._databasePath

  @property
  def serverUrl(self) -> str:
    """Backwards-compatible alias for `databasePath`."""
    return self._databasePath

  @property
  def connection(self) -> duckdb.DuckDBPyConnection | None:
    return self._conn

  @property
  def isConnected(self) -> bool:
    return self._isConnected

  def connect(self) -> None:
    """
    Opens a DuckDB connection to `databasePath` if not already connected.
    """
    if self._conn is not None:
      self._isConnected = True
      return

    if self._databasePath and self._databasePath != ":memory:":
      parent_dir = os.path.dirname(os.path.abspath(self._databasePath))
      if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)

    print(f"Connecting to DuckDB database '{self._databasePath}' ...")
    self._conn = duckdb.connect(self._databasePath)
    self._ownsConnection = True
    self._isConnected = True
    print(f"Connected to DuckDB database '{self._databasePath}'.")

  def checkConnection(self) -> bool:
    """
    Tests whether the underlying DuckDB connection is active and usable.
    """
    return bool(self._isConnected and self._conn is not None)

  def ensureConnection(self) -> None:
    """
    Verifies connection health via `checkConnection()` and automatically calls
    `connect()` if not connected.
    """
    if not self.checkConnection():
      self.connect()

  def doSql(
    self,
    statement: str,
    args: list[Any] | tuple[Any, ...] | dict[str, Any] | None = None,
  ) -> list[dict[str, Any]]:
    """
    Ensures an active connection, executes `statement` (with optional parameters
    `args`), and returns any result set formatted as a list of row dictionaries.
    """
    self.ensureConnection()
    cursor = self._conn.cursor()
    try:
      if args is not None:
        cursor.execute(statement, args)
      else:
        cursor.execute(statement)

      if not cursor.description:
        return []

      col_names = [col[0] for col in cursor.description]
      rows = cursor.fetchall()
      if not rows:
        return []

      return [dict(zip(col_names, row)) for row in rows]
    finally:
      cursor.close()

  def iterQueryBatches(
    self,
    statement: str,
    args: list[Any] | tuple[Any, ...] | dict[str, Any] | None = None,
    batchSize: int = 5000,
  ) -> Iterator[tuple[list[str], list[tuple[Any, ...]]]]:
    """
    Executes `statement` and yields `(column_names, rows)` chunks of up to
    `batchSize` tuples (always yielding at least once with `rows=[]` when the
    query returns zero rows so callers can still write CSV headers).
    """
    self.ensureConnection()
    cursor = self._conn.cursor()
    try:
      if args is not None:
        cursor.execute(statement, args)
      else:
        cursor.execute(statement)

      col_names = [col[0] for col in (cursor.description or [])]
      yielded = False
      while True:
        rows = cursor.fetchmany(batchSize)
        if not rows:
          if not yielded:
            yield col_names, []
          break
        yielded = True
        yield col_names, rows
    finally:
      cursor.close()

  def close(self) -> None:
    """
    Closes the underlying DuckDB connection if it was created by this client.
    Externally injected connections are left open for the caller.
    """
    if self._conn is not None and self._ownsConnection:
      try:
        self._conn.close()
      finally:
        self._conn = None
        self._isConnected = False
