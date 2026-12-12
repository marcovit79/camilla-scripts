#!/usr/bin/env python3
"""
Automatic Metabase bootstrapper for mex-puppet.

Waits for Metabase and the Spark SQL Thrift Server to come online, completes
first-boot Metabase setup (if not already initialized), registers the Spark SQL
(`sparksql`) data source if missing, and triggers an immediate schema sync.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from typing import Any


METABASE_URL = os.environ.get("METABASE_INTERNAL_URL", "http://127.0.0.1:3000").rstrip("/")
METABASE_WAIT_TIMEOUT_SEC = int(os.environ.get("METABASE_WAIT_TIMEOUT_SEC", "300"))
SPARK_WAIT_TIMEOUT_SEC = int(os.environ.get("SPARK_WAIT_TIMEOUT_SEC", "180"))

ADMIN_EMAIL = os.environ.get("MB_ADMIN_EMAIL", "").strip()
ADMIN_PASSWORD = os.environ.get("MB_ADMIN_PASSWORD", "").strip()
ADMIN_FIRST_NAME = os.environ.get("MB_ADMIN_FIRST_NAME", "Mexal")
ADMIN_LAST_NAME = os.environ.get("MB_ADMIN_LAST_NAME", "Admin")
SITE_NAME = os.environ.get("MB_SITE_NAME", "mex-puppet Analytics")

SPARK_DB_NAME = os.environ.get("SPARK_DB_NAME", "Spark SQL (Mexal)")
SPARK_HOST = os.environ.get("SPARK_HOST", "spark-sql")
SPARK_PORT = int(os.environ.get("SPARK_PORT", "10000"))
SPARK_DB = os.environ.get("SPARK_DB", "default")
SPARK_USER = os.environ.get("SPARK_USER", "spark")
SPARK_PASSWORD = os.environ.get("SPARK_PASSWORD", "")
SPARK_JDBC_FLAGS = os.environ.get("SPARK_JDBC_FLAGS", "")


def log(msg: str) -> None:
  print(f"[metabase-init] {msg}", flush=True)


def validate_required_env() -> bool:
  missing: list[str] = []
  if not ADMIN_EMAIL:
    missing.append("MB_ADMIN_EMAIL")
  if not ADMIN_PASSWORD:
    missing.append("MB_ADMIN_PASSWORD")
  if missing:
    log(
      f"ERROR: Required environment variable(s) not set: {', '.join(missing)}. "
      "Please define MB_ADMIN_EMAIL and MB_ADMIN_PASSWORD in your .env file "
      "(next to docker-compose.yml) before starting Metabase."
    )
    return False
  return True


def http_json(
  method: str,
  path: str,
  payload: dict[str, Any] | None = None,
  session_token: str | None = None,
  timeout: int = 30,
) -> tuple[int, Any]:
  url = f"{METABASE_URL}{path}"
  headers = {"Accept": "application/json"}
  data: bytes | None = None
  if payload is not None:
    headers["Content-Type"] = "application/json"
    data = json.dumps(payload).encode("utf-8")
  if session_token:
    headers["X-Metabase-Session"] = session_token

  req = urllib.request.Request(url, data=data, headers=headers, method=method)
  try:
    with urllib.request.urlopen(req, timeout=timeout) as resp:
      raw = resp.read().decode("utf-8", errors="replace")
      return resp.status, json.loads(raw) if raw.strip() else None
  except urllib.error.HTTPError as exc:
    raw = exc.read().decode("utf-8", errors="replace")
    try:
      body = json.loads(raw) if raw.strip() else None
    except json.JSONDecodeError:
      body = raw
    return exc.code, body


def wait_for_metabase_health(timeout_sec: int) -> None:
  log(f"Waiting for Metabase at {METABASE_URL}/api/health ...")
  deadline = time.time() + timeout_sec
  while time.time() < deadline:
    try:
      status, body = http_json("GET", "/api/health", timeout=5)
      if status == 200 and isinstance(body, dict) and body.get("status") == "ok":
        log("Metabase is healthy and ready.")
        return
    except Exception:
      pass
    time.sleep(3)
  raise TimeoutError(f"Timed out after {timeout_sec}s waiting for Metabase health.")


def wait_for_tcp(host: str, port: int, timeout_sec: int) -> bool:
  log(f"Waiting for Spark Thrift Server TCP endpoint at {host}:{port} ...")
  deadline = time.time() + timeout_sec
  while time.time() < deadline:
    try:
      with socket.create_connection((host, port), timeout=3):
        log(f"Spark Thrift Server is accepting connections at {host}:{port}.")
        return True
    except OSError:
      time.sleep(3)
  log(f"Warning: Timed out after {timeout_sec}s waiting for {host}:{port}.")
  return False


def authenticate_or_setup() -> str:
  status, props = http_json("GET", "/api/session/properties", timeout=15)
  if status != 200 or not isinstance(props, dict):
    raise RuntimeError(f"Failed to read /api/session/properties (HTTP {status}): {props}")

  setup_token = props.get("setup-token")
  if setup_token:
    log(f"Fresh Metabase instance detected. Creating admin user '{ADMIN_EMAIL}' ...")
    setup_payload = {
      "token": setup_token,
      "user": {
        "first_name": ADMIN_FIRST_NAME,
        "last_name": ADMIN_LAST_NAME,
        "email": ADMIN_EMAIL,
        "password": ADMIN_PASSWORD,
      },
      "prefs": {
        "site_name": SITE_NAME,
        "site_locale": "en",
        "allow_tracking": False,
      },
    }
    status, body = http_json("POST", "/api/setup", payload=setup_payload, timeout=30)
    if status not in (200, 201) or not isinstance(body, dict) or not body.get("id"):
      raise RuntimeError(f"Metabase /api/setup failed (HTTP {status}): {body}")
    log("Initial Metabase admin setup completed.")
    return str(body["id"])

  log(f"Metabase is already initialized. Logging in as '{ADMIN_EMAIL}' ...")
  status, body = http_json(
    "POST",
    "/api/session",
    payload={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    timeout=15,
  )
  if status != 200 or not isinstance(body, dict) or not body.get("id"):
    raise RuntimeError(
      f"Metabase login failed for '{ADMIN_EMAIL}' (HTTP {status}). "
      f"If you changed the admin password in the UI, update MB_ADMIN_PASSWORD."
    )
  return str(body["id"])


def list_databases(session_token: str) -> list[dict[str, Any]]:
  status, body = http_json("GET", "/api/database", session_token=session_token, timeout=15)
  if status != 200:
    raise RuntimeError(f"Failed to list Metabase databases (HTTP {status}): {body}")
  if isinstance(body, dict) and isinstance(body.get("data"), list):
    return body["data"]
  if isinstance(body, list):
    return body
  return []


def find_spark_database(databases: list[dict[str, Any]]) -> dict[str, Any] | None:
  for db in databases:
    if not isinstance(db, dict):
      continue
    if db.get("engine") == "sparksql":
      return db
    if db.get("name") == SPARK_DB_NAME:
      return db
  return None


def register_spark_database(session_token: str, max_attempts: int = 10) -> int:
  details: dict[str, Any] = {
    "host": SPARK_HOST,
    "port": SPARK_PORT,
    "dbname": SPARK_DB,
    "user": SPARK_USER,
    "password": SPARK_PASSWORD,
    "jdbc-flags": SPARK_JDBC_FLAGS,
  }
  payload = {
    "name": SPARK_DB_NAME,
    "engine": "sparksql",
    "details": details,
    "is_full_sync": True,
    "auto_run_queries": True,
  }

  last_error: Any = None
  for attempt in range(1, max_attempts + 1):
    log(
      f"Registering Spark SQL database '{SPARK_DB_NAME}' "
      f"({SPARK_HOST}:{SPARK_PORT}/{SPARK_DB}) [attempt {attempt}/{max_attempts}] ..."
    )
    status, body = http_json(
      "POST",
      "/api/database",
      payload=payload,
      session_token=session_token,
      timeout=45,
    )
    if status in (200, 201) and isinstance(body, dict) and body.get("id") is not None:
      db_id = int(body["id"])
      log(f"Registered Spark SQL database with id={db_id}.")
      return db_id

    last_error = (status, body)
    log(f"Database registration attempt {attempt} failed (HTTP {status}): {body}")
    if attempt < max_attempts:
      time.sleep(5)

  raise RuntimeError(
    f"Could not register Spark SQL database after {max_attempts} attempts: {last_error}"
  )


def trigger_schema_sync(session_token: str, db_id: int) -> None:
  status, body = http_json(
    "POST",
    f"/api/database/{db_id}/sync_schema",
    session_token=session_token,
    timeout=30,
  )
  if status in (200, 202, 204):
    log(f"Triggered schema sync for database id={db_id}.")
  else:
    log(f"Warning: Schema sync request returned HTTP {status}: {body}")


def main(argv: list[str] | None = None) -> int:
  args = sys.argv[1:] if argv is None else argv
  if not validate_required_env():
    return 1
  if "--check-env" in args:
    return 0

  try:
    wait_for_metabase_health(METABASE_WAIT_TIMEOUT_SEC)
    session_token = authenticate_or_setup()
    databases = list_databases(session_token)
    existing = find_spark_database(databases)

    if existing is not None:
      db_id = int(existing["id"])
      log(
        f"Spark SQL database '{existing.get('name')}' (id={db_id}) already registered."
      )
      if wait_for_tcp(SPARK_HOST, SPARK_PORT, timeout_sec=60):
        trigger_schema_sync(session_token, db_id)
      return 0

    wait_for_tcp(SPARK_HOST, SPARK_PORT, SPARK_WAIT_TIMEOUT_SEC)
    db_id = register_spark_database(session_token)
    trigger_schema_sync(session_token, db_id)
    log("Metabase automatic Spark SQL setup complete.")
    return 0
  except Exception as exc:
    log(f"Auto-initialization did not complete cleanly: {exc}")
    return 1


if __name__ == "__main__":
  sys.exit(main())
