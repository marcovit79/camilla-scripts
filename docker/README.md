# Docker Images & Exposed Services (`docker/`)

This directory contains the Docker build definitions, process manager configurations (`supervisord`), and Nginx proxy configuration for the containers orchestrated by [`docker-compose.yml`](../docker-compose.yml):

1. **`front-end` (`docker/front-end/`)** *(base service — always enabled)*: Nginx reverse proxy, landing dashboard, and WebDAV gateway on port `8080` (container port `6080`).
2. **`mex-puppet` (`docker/mex-puppet/`)** *(base service — always enabled)*: Virtual X11 desktop, Firefox + Selenium + OCR environment, and noVNC/websockify server (`:6081` internal).
3. **`csv-db` (`docker/csv-db/`)** *(`analytic` profile)*: Standalone DuckDB 1.5.6 service that recursively discovers exported `.csv` files in the shared `downloaded_files` volume, registers lazy DuckDB views and custom SQL scripts (`csv-db/sql/`), and exposes the built-in DuckDB UI.

Enable or disable the `analytic` profile via `COMPOSE_PROFILES=analytic` (or `COMPOSE_PROFILES=` to disable) in `.env`, or pass `--profile analytic` with `docker compose`.

---

## Summary of Exposed Services & Ports

| Image / Service | Host Port | Container Port | Internal Daemon(s) | Protocol / Endpoint | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`front-end`** | `8080` | `6080` | `nginx` | `http://localhost:8080/` | Landing dashboard (`index.html`) |
| **`front-end`** -> **`mex-puppet`** | `8080` | `6080` -> `mex-puppet:6081` -> `localhost:5900` | `nginx` -> `websockify` (`novnc`) -> `x11vnc` -> `Xvfb :0` | `http://localhost:8080/vnc.html` (HTTP + WebSocket) | Interactive **noVNC** remote desktop (`1920x1080x24` Fluxbox session) |
| **`front-end`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/` (`dav://localhost:8080/webdav/`) | **WebDAV & HTTP Autoindex** for exported files in `/app/downloaded/` |
| **`front-end`** | `8080` | `6080` | `nginx` (`http_dav_ext`) | `http://localhost:8080/webdav/tmp/` | **WebDAV & HTTP Autoindex** for OCR debug screenshots & CSVs in `/tmp/mex-puppet/` |
| **`front-end`** -> **`csv-db`** | `8080` | `6080` -> `csv-db:4214` | `nginx` | `http://duckdb.localhost:8080/` | Reverse proxy to the `csv-db` **DuckDB UI** *(when `analytic` profile is enabled)* |
| **`csv-db`** | `4213` | `4214` -> `localhost:4213` | `main.py` (`TcpLoopbackProxy` -> DuckDB UI) | `http://localhost:4213/` | Direct access to the **DuckDB UI** HTTP server |

---

## 1. `front-end` Image (`docker/front-end/`)

### Files
- **`Dockerfile`**: Built on `debian:bookworm-slim`. Installs `nginx` and `libnginx-mod-http-dav-ext`, creates `appuser` (UID/GID `1000` matching `mex-puppet` and `csv-db`), copies the Nginx configuration and dashboard, and launches `/app/start_nginx.sh`.
- **`start_nginx.sh`**: Detects the container's DNS resolver from `/etc/resolv.conf`, writes `/tmp/nginx_resolver.conf`, and `exec`s Nginx so request-time DNS resolution works across both Docker Compose (`127.0.0.11`) and Podman Compose without failing when `csv-db` is disabled.
- **`nginx.conf`**: Configures port `6080` as a single unified entrypoint for the dashboard, WebDAV shares, noVNC WebSocket reverse proxy (`mex-puppet:6081`), and `duckdb.localhost` proxy (`csv-db:4214`).
- **`index.html`**: Dark-themed landing page served at `/` with quick links to noVNC, WebDAV directories, and DuckDB UI.

### Nginx Routing & Exposed Endpoints on Port `6080` (Host Port `8080`)

All external traffic enters `front-end` on container port `6080` (mapped to `127.0.0.1:8080`):

1. **`GET /` and `GET /index.html` — Web Dashboard**
   - Serves `/app/index.html` with links to noVNC, WebDAV shares, and DuckDB UI, plus a dynamically populated `dav://<host>/webdav/` URI for Linux file managers (e.g., Thunar on Xubuntu).
2. **`/webdav/` — Exported Archives WebDAV Share**
   - Aliased to `/app/downloaded/`.
   - Enabled features: `autoindex on` (browsable HTML directory listing), standard WebDAV methods (`PUT`, `DELETE`, `MKCOL`, `COPY`, `MOVE`), and extended WebDAV methods (`PROPFIND`, `OPTIONS`).
   - Used by `build_and_run.sh` (`rclone copy --webdav-url="http://127.0.0.1:8080/webdav/"`) to continuously mirror exported `.csv` and `.rtf` files to `./downloads` on the host.
   - Note: `/app/downloaded/tmp` is symlinked to `/tmp/mex-puppet` (backed by the shared `mex_puppet_tmp` volume), so syncing `/webdav/` also syncs the `tmp/` subfolder.
3. **`/webdav/tmp/` — Temporary Screenshots & OCR Debug WebDAV Share**
   - Aliased directly to `/tmp/mex-puppet/` (shared `mex_puppet_tmp` volume).
   - Exposes all `<canvas>` screenshots (`canvas_*.png`, including red OpenCV debug bounding boxes) and Tesseract OCR DataFrame exports (`canvas_*.csv`).
4. **`Host: duckdb.localhost` — DuckDB UI Reverse Proxy**
   - Dynamically resolves `csv-db:4214` via `/tmp/nginx_resolver.conf` and sets `Host: localhost:4213` / `Origin: http://localhost:4213` required by DuckDB's UI server.
5. **`/*` (Fallback Location) — noVNC Client & WebSocket Proxy**
   - Dynamically resolves `mex-puppet:6081` and proxies all other requests (such as `/vnc.html`, `/websockify`, and static JS/CSS assets) with HTTP/1.1 WebSocket `Upgrade` headers and a 24-hour read timeout (`86400s`).

---

## 2. `mex-puppet` Image (`docker/mex-puppet/`)

### Files
- **`Dockerfile`**: Built on `python:3.14.8-slim`. Installs `xvfb`, `fluxbox`, `x11vnc`, `novnc`, `websockify`, `supervisor`, `firefox-esr`, latest `geckodriver`, `xterm`, `tesseract-ocr`, and `tesseract-ocr-ita`. Runs as non-root user `appuser` (UID `1000`) and exposes port `6081` internally to `front-end`.
- **`supervisord.conf`**: Starts and monitors the 4 desktop/VNC background services inside the container.

### Internal Process Stack (`supervisord.conf`)

When the container starts, `supervisord` launches four programs in priority order:

| Priority | Program Name | Command | Internal Binding | Description |
| :--- | :--- | :--- | :--- | :--- |
| `100` | **`xvfb`** | `Xvfb :0 -screen 0 1920x1080x24 -nolisten tcp -ac` | Display `:0` | Virtual X11 framebuffer providing a `1920x1080` 24-bit color screen in memory. |
| `200` | **`fluxbox`** | `fluxbox` (`DISPLAY=":0"`) | Display `:0` | Lightweight window manager configured with a desktop right-click menu for *Firefox Browser* and *Terminal (`xterm`)*. |
| `300` | **`x11vnc`** | `x11vnc -display :0 -nopw -forever -shared` | `localhost:5900` | VNC server attached to X11 display `:0` without password prompts, allowing multiple shared connections. |
| `400` | **`novnc`** | `websockify --web=/usr/share/novnc/ 0.0.0.0:6081 localhost:5900` | `0.0.0.0:6081` | Serves the HTML5 noVNC web client files and translates WebSocket traffic from `front-end` into VNC TCP traffic on port `5900`. |

---

## 3. `csv-db` Image (`docker/csv-db/`)

### Files
- **`Dockerfile`**: Built on `python:3.14.8-slim`. Installs `tzdata` (for `ZoneInfo("Europe/Rome")`), runs as non-root `appuser` (UID `1000`, matching `front-end` and `mex-puppet`), installs `csv-db/requirements.txt` (`duckdb==1.5.6`), pre-installs the DuckDB `ui` extension at build time, copies `csv-db/src/` and `csv-db/sql/`, and launches `python3 -u /app/src/main.py`.

### Behavior
- Recursively scans `/app/downloaded` (`DOWNLOAD_DIR`) on startup and every `REFRESH_INTERVAL_SEC` seconds (default `30s`) whenever CSV or SQL files change.
- Registers lazy DuckDB views (`ext_*`, `v_*`, `<group>_all`, `<group>`) and executes custom `.sql` scripts in `/app/sql` (`SQL_SCRIPT_DIR`) in alphabetical order.
- Starts DuckDB's embedded UI server on `localhost:4213` (`DUCKDB_UI_INTERNAL_PORT`) and forwards `0.0.0.0:4214` (`DUCKDB_UI_PROXY_PORT`) to `localhost:4213` so both the host (`127.0.0.1:4213`) and `front-end`'s Nginx (`duckdb.localhost:8080`) can connect.
- See [`csv-db/README.md`](../csv-db/README.md) and [`csv-db/design.md`](../csv-db/design.md) for full details.

---

## Volumes & Mounts (`docker-compose.yml`)

| Volume / Mount | Container (`front-end`) | Container (`mex-puppet`) | Container (`csv-db`) | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| `downloaded_files` *(named volume)* | `/app/downloaded` (R/W) | `/app/downloaded` (R/W) | `/app/downloaded` (R/W) | Shared storage where `mex-puppet` writes exported `.csv`/`.rtf` files, `front-end` serves them over WebDAV, and `csv-db` reads them as lazy DuckDB views. |
| `mex_puppet_tmp` *(named volume)* | `/tmp/mex-puppet` (R/W) | `/tmp/mex-puppet` (R/W) | — | Shared temporary storage for `<canvas>` PNG screenshots and OCR CSV debug files exposed over `/webdav/tmp/`. |
| `./mex-puppet/src` *(bind mount)* | — | `/app/src` (R/W) | — | Live-mounts the Python automation source code so edits on the host are immediately available via GUI hot-reloading. |
| `./csv-db/src` *(bind mount)* | — | — | `/app/src` (RO) | Live-mounts the `csv-db` Python source code. |
| `./csv-db/sql` *(bind mount)* | — | — | `/app/sql` (RO) | Live-mounts custom `.sql` scripts executed in alphabetical order by `csv-db`. |
