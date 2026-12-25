# Docker Images & Exposed Services (`docker/`)

This directory contains the Docker build definitions, process manager configurations (`supervisord`), and Nginx proxy configuration for the containers orchestrated by [`docker-compose.yml`](../docker-compose.yml):

1. **`front-end` (`docker/front-end/`)** *(base service — always enabled)*: Nginx reverse proxy, landing dashboard, and WebDAV gateway on port `8080` (container port `6080`).
2. **`mex-puppet` (`docker/mex-puppet/`)** *(base service — always enabled)*: Virtual X11 desktop, Firefox + Selenium + OCR environment, and noVNC/websockify server (`:6081` internal).
3. **`csv-db` (`docker/csv-db/`)** *(`analytic` profile)*: Standalone DuckDB 1.5.6 service that recursively discovers exported `.csv` files in the shared `mex_puppet_files` volume (`/app/files/downloads`), incrementally loads them into unified zone-map-sorted DuckDB tables (`<group>_all`) persisted at `/app/files/duckdb/csv_db.duckdb`, registers latest-snapshot views (`<group>`) and custom SQL scripts (`csv-db/sql/`), and exposes DuckDB UI and Dash.

Enable or disable the `analytic` profile via `COMPOSE_PROFILES=analytic` (or `COMPOSE_PROFILES=` to disable) in `.env`, or pass `--profile analytic` with `docker compose`.

---

## Summary of Exposed Services & Ports

| Image / Service | Host Port | Container Port | Internal Daemon(s) | Protocol / Endpoint | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`front-end`** | `8080` | `6080` | `nginx` | `http://localhost:8080/` | Web Control Panel (`index.html`) |
| **`front-end`** -> **`mex-puppet`** | `8080` | `6080` -> `mex-puppet:8000` | `nginx` -> `uvicorn` (`main.py`) | `http://localhost:8080/api/*`, `ws://localhost:8080/ws` | Health/queue REST API and WebSocket command/log channel |
| **`front-end`** -> **`mex-puppet`** | `8080` | `6080` -> `mex-puppet:6081` -> `localhost:5900` | `nginx` -> `websockify` (`novnc`) -> `x11vnc` -> `Xvfb :0` | `http://localhost:8080/vnc.html` (HTTP + WebSocket) | Interactive **noVNC** remote desktop (`1920x1080x24` Fluxbox session) |
| **`front-end`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/download/` (`dav://localhost:8080/webdav/download/`) | **WebDAV & HTTP Autoindex** for exported files in `/app/files/downloads/` |
| **`front-end`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/tmp/` | **WebDAV & HTTP Autoindex** for OCR debug screenshots & CSVs in `/app/files/tmp/` |
| **`front-end`** -> **`csv-db`** | `8080` | `6080` -> `csv-db:4214` | `nginx` -> `TcpLoopbackProxy` -> DuckDB UI | `http://duckdb.localhost:8080/` | Reverse proxy to the `csv-db` **DuckDB UI** *(when `analytic` profile is enabled)* |
| **`front-end`** -> **`csv-db`** | `8080` | `6080` -> `csv-db:4200` | `nginx` -> Dash (`gropaul/dash`) HTTP server | `http://dash.localhost:8080/` | Reverse proxy to the `csv-db` **Dash** visual SQL canvas & dashboards *(when `analytic` profile is enabled)* |

> **Host Port Isolation**: Only `front-end` publishes a port (`127.0.0.1:8080 -> 6080`) to the host. `mex-puppet` (`6081`, `8000`) and `csv-db` (`4200`, `4214`) are reachable exclusively over the Docker Compose internal network.

---

## 1. `front-end` Image (`docker/front-end/`)

### Files
- **`Dockerfile`**: Built on `debian:bookworm-slim`. Installs `nginx` and `libnginx-mod-http-dav-ext`, creates `appuser` (UID/GID `1000` matching `mex-puppet` and `csv-db`), copies the Nginx configuration and dashboard, and launches `/app/start_nginx.sh`.
- **`start_nginx.sh`**: Detects the container's DNS resolver from `/etc/resolv.conf`, writes `/tmp/nginx_resolver.conf`, and `exec`s Nginx so request-time DNS resolution works across both Docker Compose (`127.0.0.11`) and Podman Compose without failing when `csv-db` is disabled.
- **`nginx.conf`**: Configures port `6080` as a single unified entrypoint for the dashboard, WebDAV shares, noVNC WebSocket reverse proxy (`mex-puppet:6081`), `duckdb.localhost` proxy (`csv-db:4214`), and `dash.localhost` proxy (`csv-db:4200`).
- **`index.html` & `assets/`**: Dark-themed browser Control Panel (`/`) for sending WebSocket commands, managing the FIFO queue, changing `download_dir`, streaming live logs, viewing embedded noVNC, and opening noVNC, WebDAV, WebDAV Tmp, DuckDB UI, and Dash in new tabs.

### Nginx Routing & Exposed Endpoints on Port `6080` (Host Port `8080`)

All external traffic enters `front-end` on container port `6080` (mapped to `127.0.0.1:8080`):

1. **`GET /`, `GET /index.html`, `/assets/` — Web Control Panel**
   - Serves the Control Panel and static assets directly from `/app` (`/control.html` redirects `301` to `/`).
2. **`/api/` and `/ws` — `mex-puppet` Control API & WebSocket Proxy**
   - Dynamically resolves `mex-puppet:8000` for health/queue REST endpoints (`/api/health`, `/api/queue*`, `/api/logs`) and upgrades `/ws` for bidirectional WebSocket command execution and live log streaming.
2. **`/webdav/download/` — Exported Archives WebDAV Share**
   - Aliased to `/app/files/downloads/` (inside the shared `mex_puppet_files` volume; bare `/webdav` and `/webdav/` redirect `301` here).
   - Enabled features: `autoindex on` (browsable HTML directory listing), standard WebDAV methods (`PUT`, `DELETE`, `MKCOL`, `COPY`, `MOVE`), and extended WebDAV methods (`PROPFIND`, `OPTIONS`).
3. **`/webdav/tmp/` — Temporary Screenshots & OCR Debug WebDAV Share**
   - Aliased directly to `/app/files/tmp/` (inside the shared `mex_puppet_files` volume).
   - Exposes all `<canvas>` screenshots (`canvas_*.png`, including red OpenCV debug bounding boxes) and Tesseract OCR DataFrame exports (`canvas_*.csv`).
4. **`Host: duckdb.localhost` — DuckDB UI Reverse Proxy**
   - Dynamically resolves `csv-db:4214` via `/tmp/nginx_resolver.conf` and sets `Host: localhost:4213` / `Origin: http://localhost:4213` required by DuckDB's UI server.
5. **`Host: dash.localhost` — Dash (`gropaul/dash`) Reverse Proxy**
   - Dynamically resolves `csv-db:4200` via `/tmp/nginx_resolver.conf`, redirects bare `/` to `/?api=http` so Dash connects to the container's DuckDB HTTP server, and sets `client_max_body_size 0` for file uploads.
6. **`/*` (Fallback Location) — noVNC Client & WebSocket Proxy**
   - Dynamically resolves `mex-puppet:6081` and proxies all other requests (such as `/vnc.html`, `/websockify`, and static JS/CSS assets) with HTTP/1.1 WebSocket `Upgrade` headers and a 24-hour read timeout (`86400s`).

---

## 2. `mex-puppet` Image (`docker/mex-puppet/`)

### Files
- **`Dockerfile`**: Built on `python:3.14.8-slim`. Installs `xvfb`, `fluxbox`, `x11vnc`, `novnc`, `websockify`, `supervisor`, `firefox-esr`, latest `geckodriver`, `xterm`, `tesseract-ocr`, and `tesseract-ocr-ita`. Runs as non-root user `appuser` (UID `1000`) and exposes ports `6081` (noVNC) and `8000` (FastAPI/WebSocket API) internally to `front-end` only.
- **`supervisord.conf`**: Starts and monitors the 5 background services inside the container.

### Internal Process Stack (`supervisord.conf`)

When the container starts, `supervisord` launches five programs in priority order:

| Priority | Program Name | Command | Internal Binding | Description |
| :--- | :--- | :--- | :--- | :--- |
| `100` | **`xvfb`** | `Xvfb :0 -screen 0 1920x1080x24 -nolisten tcp -ac` | Display `:0` | Virtual X11 framebuffer providing a `1920x1080` 24-bit color screen in memory. |
| `200` | **`fluxbox`** | `fluxbox` (`DISPLAY=":0"`) | Display `:0` | Lightweight window manager configured with a desktop right-click menu for *Firefox Browser* and *Terminal (`xterm`)*. |
| `300` | **`x11vnc`** | `x11vnc -display :0 -nopw -forever -shared` | `localhost:5900` | VNC server attached to X11 display `:0` without password prompts, allowing multiple shared connections. |
| `400` | **`novnc`** | `websockify --web=/usr/share/novnc/ 0.0.0.0:6081 localhost:5900` | `0.0.0.0:6081` | Serves the HTML5 noVNC web client files and translates WebSocket traffic from `front-end` into VNC TCP traffic on port `5900`. |
| `500` | **`mex-puppet-api`** | `python3 -u /app/src/main.py` (`DISPLAY=":0"`) | `0.0.0.0:8000` | Starts Firefox eagerly and serves the FastAPI WebSocket command server and health/queue REST API (internal network only). |

---

## 3. `csv-db` Image (`docker/csv-db/`)

### Files
- **`Dockerfile`**: Built on `python:3.14.8-slim`. Installs `tzdata` (for `ZoneInfo("Europe/Rome")`), runs as non-root `appuser` (UID `1000`, matching `front-end` and `mex-puppet`), installs `csv-db/requirements.txt` (`duckdb==1.5.6`), pre-installs the DuckDB `ui` and `dash` (`gropaul/dash`) extensions at build time, copies `csv-db/src/` and `csv-db/sql/`, and launches `python3 -u /app/src/main.py`.

### Behavior
- Recursively scans `/app/files/downloads` (`DOWNLOAD_DIR`) on startup and every `REFRESH_INTERVAL_SEC` seconds (default `30s`) whenever CSV or SQL files change.
- Incrementally loads exported CSVs into unified zone-map-sorted DuckDB tables (`<group>_all`, tracked via `_csv_loaded_files`) persisted in `/app/files/duckdb/csv_db.duckdb` (`DATABASE_PATH`), registers latest-snapshot views (`<group>`), and executes custom `.sql` scripts in `/app/sql` (`SQL_SCRIPT_DIR`) in alphabetical order.
- Starts DuckDB's embedded UI server on `localhost:4213` (`DUCKDB_UI_INTERNAL_PORT`) and forwards `0.0.0.0:4214` (`DUCKDB_UI_PROXY_PORT`) internally to `localhost:4213` so `front-end`'s Nginx (`http://duckdb.localhost:8080/`) can connect without exposing any extra port on the host.
- Starts the `gropaul/dash` HTTP server on `0.0.0.0:4200` (`DASH_HOST` / `DASH_PORT`) so `front-end`'s Nginx (`http://dash.localhost:8080/`) can proxy the Dash visual SQL workbench and dashboard UI.
- See [`csv-db/README.md`](../csv-db/README.md) and [`csv-db/design.md`](../csv-db/design.md) for full details.

---

## Volumes & Mounts (`docker-compose.yml`)

| Volume / Mount | Container (`front-end`) | Container (`mex-puppet`) | Container (`csv-db`) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `mex_puppet_files` *(named volume)* | `/app/files` (R/W) | `/app/files` (R/W) | `/app/files` (R/W) | Shared storage containing `downloads/` (exported `.csv`/`.rtf`/`.xlsx`, served via `/webdav/download/` and loaded by `csv-db`), `tmp/` (`<canvas>` PNG screenshots and OCR CSVs, served via `/webdav/tmp/`), `scripts/` (command scripts), and `duckdb/` (persistent `csv_db.duckdb` database file). |
| `dash_data` *(named volume)* | — | — | `/home/appuser/.duckdb/extension_data/dash` (R/W) | Persistent storage for `gropaul/dash` saved canvases, queries, and dashboards (`dash.duckdb`). |
| `./mex-puppet/src` *(dev bind mount)* | — | `/app/src` (R/W) | — | Live-mounts the Python automation and FastAPI control server source code (`docker-compose.develop.yml`, enabled when `DEVELOP=true` in `./build_and_run.sh`). |
| `./mex-puppet/scripts` *(dev bind mount)* | `/app/files/scripts` (R/W) | `/app/files/scripts` (R/W) | — | Nested dev bind mount over `/app/files/scripts` (`docker-compose.develop.yml`, enabled when `DEVELOP=true` in `./build_and_run.sh`). In non-dev mode, `/app/files/scripts` uses `mex_puppet_files` and seeds missing files / overrides bundled `*.cmds` from `/app/scripts` on startup. |
| `./csv-db/src` *(dev bind mount)* | — | — | `/app/src` (RO) | Live-mounts the `csv-db` Python source code (`docker-compose.develop.yml`, enabled when `DEVELOP=true`). |
| `./csv-db/sql` *(dev bind mount)* | — | — | `/app/sql` (RO) | Live-mounts custom `.sql` scripts executed in alphabetical order by `csv-db` (`docker-compose.develop.yml`, enabled when `DEVELOP=true`). |
