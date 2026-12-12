# Docker Images & Exposed Services (`docker/`)

This directory contains the Docker build definitions, process manager configurations (`supervisord`), and service scripts for the three containers orchestrated by [`docker-compose.yml`](../docker-compose.yml):

1. **`mexal-automator` (`docker/mexal-automator/`)** *(base service — always enabled)*: Virtual X11 desktop, Firefox + Selenium + OCR environment, noVNC remote desktop server, and Nginx WebDAV/reverse-proxy gateway.
2. **`spark-sql` (`docker/spark-sql/`)** *(`analytic` profile)*: Apache Spark 3.5.3 SQL Thrift Server (HiveServer2 JDBC) and automatic CSV-to-SQL table/view & SQL script initializer (`init-spark`).
3. **`metabase` (`docker/metabase/`)** *(`analytic` profile)*: Metabase BI & analytics UI pre-configured to automatically connect to the `spark-sql` Thrift Server on startup.

Enable or disable the `analytic` profile via `COMPOSE_PROFILES=analytic` (or `COMPOSE_PROFILES=` to disable) in `.env`, or pass `--profile analytic` with `docker compose`.

---

## Summary of Exposed Services & Ports

| Image / Service | Host Port | Container Port | Internal Daemon(s) | Protocol / Endpoint | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`mexal-automator`** | `8080` | `6080` | `nginx` | `http://localhost:8080/` | Landing dashboard (`index.html`) |
| **`mexal-automator`** | `8080` | `6080` -> `127.0.0.1:6081` -> `localhost:5900` | `nginx` -> `websockify` (`novnc`) -> `x11vnc` -> `Xvfb :0` | `http://localhost:8080/vnc.html` (HTTP + WebSocket) | Interactive **noVNC** remote desktop (`1920x1080x24` Fluxbox session) |
| **`mexal-automator`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/` (`dav://localhost:8080/webdav/`) | **WebDAV & HTTP Autoindex** for exported files in `/app/downloaded/` |
| **`mexal-automator`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/tmp/` | **WebDAV & HTTP Autoindex** for OCR debug screenshots & CSVs in `/tmp/mex-puppet/` |
| **`spark-sql`** | `10000` | `10000` | `start-thriftserver.sh` | `jdbc:hive2://localhost:10000/default` (Thrift / HiveServer2) | **Spark SQL Thrift Server** for SQL queries over exported CSV archives |
| **`spark-sql`** | `4040` | `4040` | `start-thriftserver.sh` | `http://localhost:4040/` (HTTP) | **Apache Spark Web UI** for monitoring SQL jobs, stages, and execution plans |
| **`metabase`** | `3000` | `3000` | `run_metabase.sh` + `init_metabase.py` | `http://localhost:3000/` (HTTP) | **Metabase BI UI** auto-connected to `spark-sql:10000` (`default`) |

---

## 1. `mexal-automator` Image (`docker/mexal-automator/`)

### Files
- **`Dockerfile`**: Built on `python:3.14.8-slim`. Installs `xvfb`, `fluxbox`, `x11vnc`, `novnc`, `websockify`, `supervisor`, `firefox-esr`, latest `geckodriver`, `xterm`, `tesseract-ocr`, `tesseract-ocr-ita`, `nginx`, and `libnginx-mod-http-dav-ext`. Runs as non-root user `appuser` (UID `1000`).
- **`supervisord.conf`**: Starts and monitors the 5 background services inside the container.
- **`nginx.conf`**: Configures port `6080` as a single unified entrypoint for the dashboard, WebDAV shares, and noVNC WebSocket reverse proxy.
- **`index.html`**: Dark-themed landing page served at `/` with quick links to noVNC and WebDAV directories.

### Internal Process Stack (`supervisord.conf`)

When the container starts, `supervisord` launches five programs in priority order:

| Priority | Program Name | Command | Internal Binding | Description |
| :--- | :--- | :--- | :--- | :--- |
| `100` | **`xvfb`** | `Xvfb :0 -screen 0 1920x1080x24 -nolisten tcp -ac` | Display `:0` | Virtual X11 framebuffer providing a `1920x1080` 24-bit color screen in memory. |
| `200` | **`fluxbox`** | `fluxbox` (`DISPLAY=":0"`) | Display `:0` | Lightweight window manager configured with a desktop right-click menu for *Firefox Browser* and *Terminal (`xterm`)*. |
| `300` | **`x11vnc`** | `x11vnc -display :0 -nopw -forever -shared` | `localhost:5900` | VNC server attached to X11 display `:0` without password prompts, allowing multiple shared connections. |
| `400` | **`novnc`** | `websockify --web=/usr/share/novnc/ 127.0.0.1:6081 localhost:5900` | `127.0.0.1:6081` | Serves the HTML5 noVNC web client files and translates browser WebSocket traffic into VNC TCP traffic on port `5900`. |
| `500` | **`nginx`** | `/usr/sbin/nginx -c /app/nginx.conf` | `0.0.0.0:6080` | Public-facing HTTP/WebSocket reverse proxy and WebDAV file server exposed outside the container. |

### Nginx Routing & Exposed Endpoints on Port `6080` (Host Port `8080`)

All external traffic enters `mexal-automator` on container port `6080` (mapped to `localhost:8080`):

1. **`GET /` and `GET /index.html` — Web Dashboard**
   - Serves `/app/index.html` with links to the remote desktop and WebDAV shares, plus a dynamically populated `dav://<host>/webdav/` URI for Linux file managers (e.g., Thunar on Xubuntu).
2. **`/webdav/` — Exported Archives WebDAV Share**
   - Aliased to `/app/downloaded/`.
   - Enabled features: `autoindex on` (browsable HTML directory listing), standard WebDAV methods (`PUT`, `DELETE`, `MKCOL`, `COPY`, `MOVE`), and extended WebDAV methods (`PROPFIND`, `OPTIONS`).
   - Used by `build_and_run.sh` (`rclone copy --webdav-url="http://localhost:8080/webdav/"`) to continuously mirror exported `.csv` and `.rtf` files to `./downloads` on the host.
   - Note: `/app/downloaded/tmp` is symlinked to `/tmp/mex-puppet`, so syncing `/webdav/` also syncs the `tmp/` subfolder.
3. **`/webdav/tmp/` — Temporary Screenshots & OCR Debug WebDAV Share**
   - Aliased directly to `/tmp/mex-puppet/`.
   - Exposes all `<canvas>` screenshots (`canvas_*.png`, including red OpenCV debug bounding boxes) and Tesseract OCR DataFrame exports (`canvas_*.csv`).
4. **`/*` (Fallback Location) — noVNC Client & WebSocket Proxy**
   - Proxies all other requests (such as `/vnc.html`, `/websockify`, and static JS/CSS assets) to `http://127.0.0.1:6081` with HTTP/1.1 WebSocket `Upgrade` headers and a 24-hour read timeout (`86400s`).

---

## 2. `spark-sql` Image (`docker/spark-sql/`)

### Files
- **`Dockerfile`**: Built on `docker.io/apache/spark:3.5.3`. Installs `python3`, `python3-pip`, `supervisor`, and the Python packages in `requirements.txt` (`pyhive[hive_pure_sasl]>=0.7.0`, `thrift>=0.16.0`).
- **`supervisord.conf`**: Manages the Spark Thrift Server daemon and the periodic schema initialization loop.
- **`init_spark.py`**: Connects to the local Spark Thrift Server over HiveServer2 and registers all CSV files in `/app/downloaded` as external tables and views.

### Internal Process Stack (`supervisord.conf`)

| Priority | Program Name | Command / Behavior | Description |
| :--- | :--- | :--- | :--- |
| `100` | **`thriftserver`** | `/opt/spark/sbin/start-thriftserver.sh --master local[*] --conf spark.sql.warehouse.dir=/tmp/spark-warehouse --conf spark.sql.hive.thriftServer.singleSession=true` | Starts the Apache Spark SQL HiveServer2 Thrift Server in foreground mode (`SPARK_NO_DAEMONIZE=true`) sharing a single SparkSession across JDBC connections. |
| `200` | **`init-spark`** | Runs `python3 -u /opt/spark/scripts/init_spark.py`, sleeps `300` seconds (5 minutes), and exits so `supervisord` (`autorestart=true`) repeats the cycle indefinitely. | Waits for port `10000` to accept connections, scans `/app/downloaded` (`DOWNLOAD_DIR`), and creates/updates SQL tables and views for every `.csv` file found. |

### Exposed Ports & Services

1. **Port `10000` (Host Port `10000`) — Spark SQL HiveServer2 (JDBC / Thrift)**
   - **JDBC URL**: `jdbc:hive2://localhost:10000/default`
   - **Authentication**: `NONE` (no username or password required)
   - **Compatible Clients**: DBeaver, DataGrip, Apache Beeline (`/opt/spark/bin/beeline`), Python `pyhive` / `jaydebeapi`, Tableau, Metabase, etc.
2. **Port `4040` (Host Port `4040`) — Apache Spark Web UI**
   - **URL**: `http://localhost:4040`
   - Displays live and completed Spark SQL queries, execution DAGs, stages, storage/caching metrics, environment properties, and active JDBC/ODBC sessions under the **SQL / DataFrame** and **JDBC/ODBC Server** tabs.

### Automatic Table & View Registration (`init_spark.py`)

For every semicolon-delimited `.csv` file discovered in `/app/downloaded`, `init_spark.py` creates three layers of SQL objects:

1. **Per-File External Table (`ext_<file_id>`)**:
   - Reads the first line of the CSV to extract and sanitize column names.
   - Defines all columns as `STRING` to preserve exact formatting:
     ```sql
     CREATE EXTERNAL TABLE `ext_inventory_20260801_2026_11_06_22_31` (
       `Codice_articolo` STRING,
       `Descrizione_articolo` STRING,
       ...
     )
     USING csv
     OPTIONS (sep ';', header 'true')
     LOCATION '/app/downloaded/inventory_20260801_2026-11-06_22-31.csv'
     ```
2. **Per-File Enriched View (`v_<file_id>`)**:
   - Wraps the external table and prepends `file_name` (the original CSV filename) and `row_number` (1-based row index within that file):
     ```sql
     CREATE OR REPLACE VIEW `v_inventory_20260801_2026_11_06_22_31` AS
     SELECT
       'inventory_20260801_2026-11-06_22-31.csv' AS `file_name`,
       ROW_NUMBER() OVER (ORDER BY monotonically_increasing_id()) AS `row_number`,
       *
     FROM `ext_inventory_20260801_2026_11_06_22_31`
     ```
   - Automatically falls back to `CREATE OR REPLACE TEMPORARY VIEW` if a CSV has too many columns for the Hive metastore view definition limit (enabled by `spark.sql.hive.thriftServer.singleSession=true`).
3. **Unified Historical Group View (`<group_name>_all`)**:
   - Classifies files by their `CsvGroup` prefix and combines all `v_<file_id>` views sharing the same group with `UNION ALL` into a `<group_name>_all` view:
     - `inventory_<refdate>_<ts>.csv` -> **`inventory_all`**
     - `articles_1_anag_<ts>.csv` -> **`articles_1_anag_all`**
     - `articles_5_prices_<ts>.csv` -> **`articles_5_prices_all`**
     - `alias_articles_<ts>.csv` -> **`alias_articles_all`**
     - `suppliers_<ts>.csv` / `fornitori_<ts>.csv` -> **`suppliers_all`**
4. **Latest-Snapshot Group View (`<group_name>`)**:
   - Selects the file in each `CsvGroup` with the latest `reference_date` and `export_ts` extraction timestamp and creates a view named `<group_name>` (`SELECT * FROM v_<latest_file_id>`) as an alias for the most recent snapshot:
     - **`inventory`**, **`articles_1_anag`**, **`articles_5_prices`**, **`alias_articles`**, **`suppliers`**

---

## 3. `metabase` Image (`docker/metabase/`)

### Files
- **`Dockerfile`**: Built on `docker.io/metabase/metabase:latest`. Installs `python3`, creates `/metabase-data` for embedded H2 database persistence (`MB_DB_FILE=/metabase-data/metabase.db`), and adds the auto-provisioning scripts.
- **`entrypoint.sh`**: Launches `python3 -u /app/init_metabase.py` in the background and `exec`s `/app/run_metabase.sh` as PID 1.
- **`init_metabase.py`**: Waits for `http://127.0.0.1:3000/api/health` and `spark-sql:10000`, completes initial Metabase admin setup on first boot (`POST /api/setup`), registers the built-in `sparksql` connection to `spark-sql:10000/default` (`POST /api/database`) if not already present, and triggers an immediate schema sync (`POST /api/database/{id}/sync_schema`).

### Credentials & Configuration
Configured via `.env` (gitignored) and passed into `docker-compose.yml`:
- **URL**: `http://localhost:3000`
- **Admin Email (`MB_ADMIN_EMAIL`)**: Required — set in `.env` (startup fails with an error message if unset)
- **Admin Password (`MB_ADMIN_PASSWORD`)**: Required — set in `.env` (startup fails with an error message if unset)
- **Spark Data Source (`SPARK_DB_NAME`)**: `Spark SQL (Mexal)` pointing to `spark-sql:10000/default`
- **Automatic Schema Refresh**: `spark-sql` passes `METABASE_URL=http://metabase:3000` along with `MB_ADMIN_EMAIL` / `MB_ADMIN_PASSWORD` to `init-spark`, which automatically triggers a best-effort Metabase schema sync after each table/view/SQL-script refresh cycle.

---

## Volumes & Mounts (`docker-compose.yml`)

| Volume / Mount | Container (`mexal-automator`) | Container (`spark-sql`) | Container (`metabase`) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `downloaded_files` *(named volume)* | `/app/downloaded` (R/W) | `/app/downloaded` (R/W) | — | Shared storage where `mexal-automator` writes exported `.csv`/`.rtf` files and `spark-sql` reads them as SQL tables. |
| `metabase_data` *(named volume)* | — | — | `/metabase-data` (R/W) | Persists Metabase's embedded H2 database (users, saved questions, dashboards, and Spark SQL connection). |
| `./mex-puppet/automator/src` *(bind mount)* | `/app/src` (R/W) | — | — | Live-mounts the Python automation source code so edits on the host are immediately available via GUI hot-reloading. |
| `./mex-puppet/automator/sql` *(bind mount)* | `/app/sql` (RO) | — | — | Live-mounts SQL scripts used by the automator. |
| `./mex-puppet/init-spark/src` *(bind mount)* | — | `/opt/spark/scripts/src` (RO) | — | Live-mounts the `init-spark` Python package so updates take effect without rebuilding the `spark-sql` image. |
| `./mex-puppet/init-spark/sql` *(bind mount)* | — | `/opt/spark/scripts/sql` (RO) | — | Live-mounts custom `.sql` scripts executed in alphabetical order by `init-spark`. |
