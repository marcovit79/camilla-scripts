#!/usr/bin/env python3
"""Standalone DuckDB CSV view initializer and UI server daemon."""

from __future__ import annotations

import argparse
import os
import signal
import socket
import sys
import threading

import duckdb

from CsvRepository import CsvRepository
from DuckDbInitializer import DuckDbInitializer


def _parse_bool_env(name: str, default: bool) -> bool:
  raw = os.environ.get(name)
  if raw is None or not raw.strip():
    return default
  return raw.strip().lower() in ("1", "true", "yes", "on")


def _parse_int_env(name: str, default: int) -> int:
  raw = os.environ.get(name)
  if raw is None or not raw.strip():
    return default
  try:
    return int(raw.strip())
  except ValueError:
    return default


class TcpLoopbackProxy:
  """
  Lightweight TCP forwarder listening on 0.0.0.0:<listenPort> and forwarding
  connections to DuckDB's loopback-only UI server ([::1] / 127.0.0.1:<targetPort>).
  """

  def __init__(self, listenPort: int, targetPort: int, listenHost: str = "0.0.0.0"):
    self._listenHost = listenHost
    self._listenPort = int(listenPort)
    self._targetPort = int(targetPort)
    self._serverSock: socket.socket | None = None
    self._acceptThread: threading.Thread | None = None
    self._stopEvent = threading.Event()

  def start(self) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((self._listenHost, self._listenPort))
    sock.listen(64)
    sock.settimeout(1.0)
    self._serverSock = sock

    self._acceptThread = threading.Thread(
      target=self._accept_loop,
      name="duckdb-ui-proxy",
      daemon=True,
    )
    self._acceptThread.start()
    print(
      f"DuckDB UI TCP proxy listening on {self._listenHost}:{self._listenPort} "
      f"-> localhost:{self._targetPort}"
    )

  def _connect_upstream(self) -> socket.socket:
    last_exc: Exception | None = None
    for family, host in ((socket.AF_INET6, "::1"), (socket.AF_INET, "127.0.0.1")):
      upstream = socket.socket(family, socket.SOCK_STREAM)
      upstream.settimeout(5.0)
      try:
        upstream.connect((host, self._targetPort))
        upstream.settimeout(None)
        return upstream
      except OSError as exc:
        last_exc = exc
        upstream.close()
    raise OSError(
      f"Unable to connect to DuckDB UI on localhost:{self._targetPort}: {last_exc}"
    )

  @staticmethod
  def _pipe(src: socket.socket, dst: socket.socket) -> None:
    try:
      while True:
        chunk = src.recv(65536)
        if not chunk:
          break
        dst.sendall(chunk)
    except OSError:
      pass
    finally:
      try:
        dst.shutdown(socket.SHUT_WR)
      except OSError:
        pass

  def _handle_client(self, client: socket.socket) -> None:
    upstream: socket.socket | None = None
    try:
      upstream = self._connect_upstream()
      t1 = threading.Thread(target=self._pipe, args=(client, upstream), daemon=True)
      t2 = threading.Thread(target=self._pipe, args=(upstream, client), daemon=True)
      t1.start()
      t2.start()
      t1.join()
      t2.join()
    except OSError as exc:
      print(f"DuckDB UI proxy connection error: {exc}", file=sys.stderr)
    finally:
      try:
        client.close()
      except OSError:
        pass
      if upstream is not None:
        try:
          upstream.close()
        except OSError:
          pass

  def _accept_loop(self) -> None:
    assert self._serverSock is not None
    while not self._stopEvent.is_set():
      try:
        client, _ = self._serverSock.accept()
      except socket.timeout:
        continue
      except OSError:
        break
      threading.Thread(
        target=self._handle_client,
        args=(client,),
        daemon=True,
      ).start()

  def stop(self) -> None:
    self._stopEvent.set()
    if self._serverSock is not None:
      try:
        self._serverSock.close()
      except OSError:
        pass
      self._serverSock = None
    if self._acceptThread is not None:
      self._acceptThread.join(timeout=2.0)
      self._acceptThread = None


def compute_workspace_fingerprint(
  csv_folder: str,
  sql_script_folder: str,
) -> tuple[tuple[str, int, int], ...]:
  """
  Computes a deterministic snapshot of all `.csv` files under `csv_folder`
  (skipping `tmp/` and hidden directories) and `.sql` files under
  `sql_script_folder` so periodic refreshes only re-run when files change.
  """
  entries: list[tuple[str, int, int]] = []

  if csv_folder and os.path.isdir(csv_folder):
    abs_csv = os.path.abspath(csv_folder)
    for root, dirs, files in os.walk(abs_csv):
      dirs[:] = sorted(
        d
        for d in dirs
        if d.lower() not in CsvRepository.SKIPPED_DIRS and not d.startswith(".")
      )
      for name in sorted(files):
        if not name.lower().endswith(".csv"):
          continue
        full_path = os.path.join(root, name)
        try:
          st = os.stat(full_path)
        except OSError:
          continue
        rel = os.path.relpath(full_path, abs_csv)
        entries.append((f"csv:{rel}", st.st_size, st.st_mtime_ns))

  if sql_script_folder and os.path.isdir(sql_script_folder):
    abs_sql = os.path.abspath(sql_script_folder)
    for name in sorted(os.listdir(abs_sql)):
      if not name.lower().endswith(".sql"):
        continue
      full_path = os.path.join(abs_sql, name)
      if not os.path.isfile(full_path):
        continue
      try:
        st = os.stat(full_path)
      except OSError:
        continue
      entries.append((f"sql:{name}", st.st_size, st.st_mtime_ns))

  entries.sort()
  return tuple(entries)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
  default_sql_dir = os.environ.get(
    "SQL_SCRIPT_DIR",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sql"),
  )

  parser = argparse.ArgumentParser(
    description="DuckDB CSV view initializer and UI server daemon."
  )
  parser.add_argument(
    "--csv-folder",
    default=os.environ.get("DOWNLOAD_DIR", "/app/files/downloads"),
    help="Root directory containing Mexal CSV exports (default: DOWNLOAD_DIR or /app/files/downloads).",
  )
  parser.add_argument(
    "--sql-script-folder",
    default=default_sql_dir,
    help="Directory containing .sql view definition scripts (default: SQL_SCRIPT_DIR or ../sql).",
  )
  parser.add_argument(
    "--database-path",
    default=os.environ.get("DATABASE_PATH", ":memory:"),
    help="DuckDB database path (default: DATABASE_PATH or :memory:).",
  )
  parser.add_argument(
    "--refresh-interval",
    type=int,
    default=_parse_int_env("REFRESH_INTERVAL_SEC", 30),
    help="Seconds between filesystem checks for CSV/SQL changes (0 disables periodic polling).",
  )
  parser.add_argument(
    "--recreate-tables",
    action=argparse.BooleanOptionalAction,
    default=_parse_bool_env("RECREATE_TABLES", False),
    help="Force full reload of all <group>_all tables on each refresh (default: RECREATE_TABLES or false; new/modified/deleted CSVs are synced incrementally).",
  )
  parser.add_argument(
    "--ui",
    action=argparse.BooleanOptionalAction,
    default=_parse_bool_env("DUCKDB_UI_ENABLED", True),
    help="Start the built-in DuckDB UI HTTP server (default: DUCKDB_UI_ENABLED or true).",
  )
  parser.add_argument(
    "--ui-port",
    type=int,
    default=_parse_int_env("DUCKDB_UI_INTERNAL_PORT", 4213),
    help="Internal loopback port for DuckDB UI (default: DUCKDB_UI_INTERNAL_PORT or 4213).",
  )
  parser.add_argument(
    "--ui-proxy-port",
    type=int,
    default=_parse_int_env("DUCKDB_UI_PROXY_PORT", 4214),
    help="Container-wide TCP proxy port forwarding to DuckDB UI (0 disables proxy; default: 4214).",
  )
  parser.add_argument(
    "--dash",
    action=argparse.BooleanOptionalAction,
    default=_parse_bool_env("DASH_ENABLED", True),
    help="Start the gropaul/dash DuckDB community extension HTTP server (default: DASH_ENABLED or true).",
  )
  parser.add_argument(
    "--dash-host",
    default=os.environ.get("DASH_HOST", "0.0.0.0"),
    help="Bind host for the Dash HTTP server (default: DASH_HOST or 0.0.0.0).",
  )
  parser.add_argument(
    "--dash-port",
    type=int,
    default=_parse_int_env("DASH_PORT", 4200),
    help="Listen port for the Dash HTTP server (default: DASH_PORT or 4200).",
  )
  parser.add_argument(
    "--dash-enable-cors",
    action=argparse.BooleanOptionalAction,
    default=_parse_bool_env("DASH_ENABLE_CORS", False),
    help="Enable CORS headers on the Dash HTTP server (default: DASH_ENABLE_CORS or false).",
  )
  parser.add_argument(
    "--dash-api-key",
    default=os.environ.get("DASH_API_KEY", ""),
    help="Optional API key required by the Dash HTTP server (default: DASH_API_KEY or empty).",
  )
  parser.add_argument(
    "--once",
    action="store_true",
    help="Run a single initialization pass and exit without starting the daemon loop or UI.",
  )
  return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
  args = parse_args(argv)

  print(
    f"Starting csv-db service (csv_folder='{args.csv_folder}', "
    f"sql_script_folder='{args.sql_script_folder}', "
    f"database_path='{args.database_path}', "
    f"refresh_interval={args.refresh_interval}s) ..."
  )

  if args.database_path and args.database_path != ":memory:":
    db_parent_dir = os.path.dirname(os.path.abspath(args.database_path))
    if db_parent_dir:
      os.makedirs(db_parent_dir, exist_ok=True)

  db_connection = duckdb.connect(args.database_path)
  initializer = DuckDbInitializer(
    csvFolder=args.csv_folder,
    sqlScriptFolder=args.sql_script_folder,
    databasePath=args.database_path,
    connection=db_connection,
    recreateTables=args.recreate_tables,
  )

  proxy: TcpLoopbackProxy | None = None
  ui_started = False
  dash_started = False
  stop_event = threading.Event()

  def _handle_signal(signum: int, _frame: object) -> None:
    print(f"Received signal {signum}; shutting down csv-db ...")
    stop_event.set()

  signal.signal(signal.SIGTERM, _handle_signal)
  signal.signal(signal.SIGINT, _handle_signal)

  try:
    last_fingerprint = compute_workspace_fingerprint(
      args.csv_folder,
      args.sql_script_folder,
    )
    try:
      initializer.updateTablesFromFiles()
    except Exception as exc:
      print(f"Error during initial DuckDB view refresh: {exc}", file=sys.stderr)
      if args.once:
        raise

    if args.once:
      return

    if args.ui:
      db_connection.execute(f"SET ui_local_port = {int(args.ui_port)};")
      db_connection.execute("CALL start_ui_server();")
      ui_started = True
      print(f"DuckDB UI server started on localhost:{args.ui_port}.")

      if args.ui_proxy_port > 0:
        proxy = TcpLoopbackProxy(
          listenPort=args.ui_proxy_port,
          targetPort=args.ui_port,
        )
        proxy.start()

    if args.dash:
      db_connection.execute("LOAD dash;")
      escaped_host = args.dash_host.replace("'", "''")
      cors_literal = "true" if args.dash_enable_cors else "false"
      dash_call_args = [
        f"'{escaped_host}'",
        str(int(args.dash_port)),
        f"enable_cors={cors_literal}",
        "open_browser=false",
      ]
      if args.dash_api_key:
        escaped_key = args.dash_api_key.replace("'", "''")
        dash_call_args.append(f"api_key='{escaped_key}'")
      db_connection.execute(f"CALL start_dash({', '.join(dash_call_args)});")
      dash_started = True
      print(f"Dash server started on {args.dash_host}:{args.dash_port}.")

    while not stop_event.is_set():
      timeout = args.refresh_interval if args.refresh_interval > 0 else None
      if stop_event.wait(timeout=timeout):
        break

      current_fingerprint = compute_workspace_fingerprint(
        args.csv_folder,
        args.sql_script_folder,
      )
      if current_fingerprint != last_fingerprint:
        print("Detected changes in CSV/SQL workspace; refreshing DuckDB views ...")
        try:
          initializer.updateTablesFromFiles()
          last_fingerprint = current_fingerprint
        except Exception as exc:
          print(f"Error refreshing DuckDB views: {exc}", file=sys.stderr)
  finally:
    if proxy is not None:
      proxy.stop()
    if dash_started:
      try:
        db_connection.execute("CALL stop_dash();")
      except Exception:
        pass
    if ui_started:
      try:
        db_connection.execute("CALL stop_ui_server();")
      except Exception:
        pass
    db_connection.close()
    print("csv-db service stopped.")


if __name__ == "__main__":
  main()
