"""SqlClient wrapper around PyHive for communicating with the Spark Thrift Server."""

from __future__ import annotations

import os
import time
from typing import Any
from urllib.parse import urlparse

from pyhive import hive


class SqlClient:
  """
  Wrapper around the HiveServer2 connection (`pyhive.hive`) that manages
  connection retries, health checks, and SQL execution against the Spark Thrift Server.
  """

  def __init__(self, serverUrl: str, waitTimeoutSec: int | None = None):
    self._serverUrl = str(serverUrl or "localhost:10000").strip()
    self._waitTimeoutSec = (
      int(waitTimeoutSec)
      if waitTimeoutSec is not None
      else int(os.environ.get("WAIT_TIMEOUT_SEC", "120"))
    )
    self._host, self._port, self._database = self._parse_server_url(self._serverUrl)
    self._conn = None
    self._isConnected = False

  @property
  def serverUrl(self) -> str:
    return self._serverUrl

  @property
  def isConnected(self) -> bool:
    return self._isConnected

  @staticmethod
  def _parse_server_url(server_url: str) -> tuple[str, int, str]:
    """
    Parses connection strings such as:
      - 'localhost:10000'
      - 'jdbc:hive2://localhost:10000/default'
      - 'hive2://localhost:10000/default'
      - 'localhost'
    Returns (host, port, database).
    """
    cleaned = server_url.strip()
    if cleaned.startswith("jdbc:"):
      cleaned = cleaned[len("jdbc:") :]

    if "://" not in cleaned:
      cleaned = f"hive2://{cleaned}"

    parsed = urlparse(cleaned)
    host = parsed.hostname or "localhost"
    port = parsed.port or 10000
    database = (parsed.path or "").lstrip("/") or "default"
    return host, int(port), database

  def connect(self) -> None:
    """
    Connects to `serverUrl` (auth='NONE'), polling every 2 seconds up to
    WAIT_TIMEOUT_SEC until the Spark Thrift Server accepts connections.
    """
    print(f"Waiting for Spark Thrift Server at {self._host}:{self._port} ...")
    start = time.time()
    last_err: Exception | None = None

    while time.time() - start < self._waitTimeoutSec:
      try:
        self._conn = hive.Connection(
          host=self._host,
          port=self._port,
          database=self._database,
          auth="NONE",
        )
        self._isConnected = True
        print(f"Connected to Spark Thrift Server at {self._host}:{self._port}.")
        return
      except Exception as exc:
        last_err = exc
        self._isConnected = False
        time.sleep(2)

    raise TimeoutError(
      f"Timed out after {self._waitTimeoutSec}s waiting for "
      f"{self._host}:{self._port} (last error: {last_err})"
    )

  def checkConnection(self) -> bool:
    """
    Tests whether the underlying HiveServer2 connection is active and usable.
    """
    return bool(self._isConnected and self._conn is not None)

  def ensureConnection(self) -> None:
    """
    Verifies connection health via `checkConnection()` and automatically calls
    `connect()` if not connected.
    """
    if not self.checkConnection():
      self.connect()

  def doSql(self, statement: str, args: list[Any] | tuple[Any, ...] | dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    Ensures an active connection, executes `statement` (with optional parameters `args`),
    and returns any result set formatted as a list of row dictionaries.
    """
    self.ensureConnection()
    cursor = self._conn.cursor()
    try:
      if args:
        cursor.execute(statement, args)
      else:
        cursor.execute(statement)

      op_handle = getattr(cursor, "_operationHandle", None)
      if op_handle is not None and not getattr(op_handle, "hasResultSet", True):
        return []

      if not cursor.description:
        return []

      col_names = [col[0] for col in cursor.description]
      try:
        rows = cursor.fetchall()
      except TypeError:
        # Spark Thrift Server returns results.columns=None for DDL statements
        return []

      if not rows:
        return []

      return [dict(zip(col_names, row)) for row in rows]
    finally:
      cursor.close()

  def close(self) -> None:
    """Closes the underlying HiveServer2 connection if open."""
    if self._conn is not None:
      try:
        self._conn.close()
      finally:
        self._conn = None
        self._isConnected = False
