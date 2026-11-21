"""MetabaseSyncClient for triggering Metabase schema sync after Spark SQL initialization."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class MetabaseSyncClient:
  """
  Lightweight HTTP client (Python stdlib only) that authenticates against a
  Metabase instance and triggers schema synchronization for the registered
  Spark SQL data source.
  """

  def __init__(
    self,
    baseUrl: str,
    adminEmail: str,
    adminPassword: str,
    sparkDbName: str = "Spark SQL (Mexal)",
    timeoutSec: int = 10,
  ):
    self._baseUrl = str(baseUrl or "").rstrip("/")
    self._adminEmail = str(adminEmail or "")
    self._adminPassword = str(adminPassword or "")
    self._sparkDbName = str(sparkDbName or "Spark SQL (Mexal)")
    self._timeoutSec = int(timeoutSec)

  @property
  def baseUrl(self) -> str:
    return self._baseUrl

  def _request_json(
    self,
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    session_token: str | None = None,
  ) -> tuple[int, Any]:
    url = f"{self._baseUrl}{path}"
    headers = {"Accept": "application/json"}
    data: bytes | None = None
    if payload is not None:
      headers["Content-Type"] = "application/json"
      data = json.dumps(payload).encode("utf-8")
    if session_token:
      headers["X-Metabase-Session"] = session_token

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
      with urllib.request.urlopen(req, timeout=self._timeoutSec) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return resp.status, json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as exc:
      raw = exc.read().decode("utf-8", errors="replace")
      try:
        body = json.loads(raw) if raw.strip() else None
      except json.JSONDecodeError:
        body = raw
      return exc.code, body

  def syncSparkSchema(self) -> bool:
    """
    Logs into Metabase, locates the Spark SQL database (`engine == 'sparksql'`
    or matching `sparkDbName`), and triggers `POST /api/database/{id}/sync_schema`.
    Returns True if the sync request succeeded, False otherwise.
    """
    if not self._baseUrl:
      return False
    if not self._adminEmail or not self._adminPassword:
      print(
        "Metabase schema sync skipped: METABASE_ADMIN_EMAIL or METABASE_ADMIN_PASSWORD is not set."
      )
      return False

    status, session_body = self._request_json(
      "POST",
      "/api/session",
      payload={"username": self._adminEmail, "password": self._adminPassword},
    )
    if status != 200 or not isinstance(session_body, dict) or not session_body.get("id"):
      print(
        f"Metabase schema sync skipped: login at {self._baseUrl} returned HTTP {status}."
      )
      return False

    session_token = str(session_body["id"])

    status, db_body = self._request_json(
      "GET", "/api/database", session_token=session_token
    )
    if status != 200:
      print(f"Metabase schema sync skipped: GET /api/database returned HTTP {status}.")
      return False

    databases = (
      db_body.get("data", [])
      if isinstance(db_body, dict)
      else (db_body if isinstance(db_body, list) else [])
    )

    target_db = None
    for db in databases:
      if isinstance(db, dict) and (
        db.get("engine") == "sparksql" or db.get("name") == self._sparkDbName
      ):
        target_db = db
        break

    if target_db is None or target_db.get("id") is None:
      print("Metabase schema sync skipped: no Spark SQL database registered yet.")
      return False

    db_id = int(target_db["id"])
    status, _ = self._request_json(
      "POST", f"/api/database/{db_id}/sync_schema", session_token=session_token
    )
    if status in (200, 202, 204):
      print(
        f"Triggered Metabase schema sync for '{target_db.get('name')}' (id={db_id})."
      )
      return True

    print(
      f"Metabase schema sync returned HTTP {status} for database id={db_id}."
    )
    return False
