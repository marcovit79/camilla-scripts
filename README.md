# mex-puppet (Mexal Automator & DuckDB Analytics Stack)

**mex-puppet** is a containerized browser automation, Optical Character Recognition (OCR), and DuckDB SQL analytics platform built to automate data extraction and reporting workflows on **Passepartout Mexal / Passgo** (`https://passgo.cloud`).

Because the Mexal web client renders its application workspace inside HTML5 `<canvas>` elements rather than standard DOM nodes, traditional Selenium selectors cannot directly inspect or click internal UI controls after authentication. **mex-puppet** solves this by combining **Selenium WebDriver** with **OpenCV** and **Tesseract OCR** (configured for Italian) to capture canvas frames, reconstruct text hierarchies, overlay real-time SVG visual highlights, and calculate exact pixel coordinates for mouse and keyboard automation.

Exported data files (inventory reports and CSV archives) are automatically exposed over **WebDAV**, optionally synced to the host filesystem via **rclone** (`WEBDAV_SYNC=true`, disabled by default), and loaded into in-memory tables and SQL views by the optional **`csv-db`** (**DuckDB**) analytics container with embedded **DuckDB UI** and **Dash** web interfaces.

---

## Key Features

- **Visual Desktop Environment & Web Control Panel (`front-end` Nginx + WebSocket)**:
  Runs a virtual X11 display (`Xvfb` at `1920x1080x24`), `Fluxbox` window manager, `x11vnc`, `noVNC`, and an auto-started **FastAPI + Uvicorn** WebSocket/REST control server inside `mex-puppet` (with Firefox launched eagerly on `DISPLAY=:0`). A dedicated `front-end` **Nginx** container serves the browser Control Panel (`/`) — featuring one-click commands, FIFO queue management, `download_dir` controls, real-time log streaming, and an embedded noVNC viewer — and is the **only** container publishing a port (`127.0.0.1:8080`) to the host.
- **Canvas Screenshot, OCR & Live SVG Highlighting Pipeline**:
  - Captures `<canvas>` screenshots directly via Selenium (`CanvasWrapper`).
  - Preprocesses images using OpenCV (grayscale conversion, `2x` bicubic upscaling, and Otsu binarization) for high OCR accuracy (`OcrWrapper`).
  - Extracts structured layout data with `pytesseract` (`-l ita --psm 3`) and aggregates words into lines, paragraphs, and blocks using `pandas`.
  - Renders live, non-intrusive SVG bounding boxes (`#mex-puppet-highlight-svg`) directly over the browser canvas and saves annotated debug PNGs/CSVs.
- **Automated Mexal Data Exports**:
  - **Inventory (`Esporta Inventario`)**: Navigates *Magazzino -> Stampe -> Stampa inventario*, exports the `-INVARTM` Word/RTF report for a selected reference date, and converts it into a clean, semicolon-delimited UTF-8 `.csv` via `RtfInventoryParser`.
  - **Articles & Prices (`Articoli`)**: Navigates *Servizi -> Trasferimento archivi -> Export CSV -> Export articoli CSV* and exports both master data (`articles_1_anag_*.csv`) and price lists (`articles_5_prices_*.csv`).
  - **Aliases (`Alias`)**: Exports article barcode/alias mappings (`alias_articles_*.csv`).
  - **Suppliers (`Fornitori`)**: Exports supplier chart-of-accounts records from *Export rubrica piano dei conti CSV*.
  - **Article Natures & Categories (`Nature Art.`, `Cat. Art.`)**: Exports and converts RTF lookup tables (`articles_natures_*.csv`, `articles_categories_*.csv`).
- **Zero-Config DuckDB Analytics & UI (`csv-db`, `analytic` profile)**:
  Recursively scans exported `.csv` files in the shared `downloaded_files` volume, incrementally loads them into unified zone-map-sorted in-memory DuckDB tables (`*_all` with pre-computed `file_name`, `row_number`, and filename metadata), and registers latest-snapshot alias views (`inventory`, `articles_1_anag`, `articles_5_prices`, `alias_articles`, `suppliers`, `articles_natures`, `articles_categories`) plus custom views from `csv-db/sql/*.sql` (such as `foglio_articoli` and `inventory_description_changes`), exposed via `front-end` at `http://duckdb.localhost:8080/` and `http://dash.localhost:8080/`.
- **WebDAV File Sharing & Optional Host Sync**:
  Exposes downloaded archives (`/webdav/`) and OCR debug artifacts (`/webdav/tmp/`) over HTTP/WebDAV, with optional background synchronization to `./downloads` on the host via `build_and_run.sh` when `WEBDAV_SYNC=true` is set in `.env` (disabled by default).

---

## Documentation Index

- **[Root README](./README.md)** *(this file)*: End-to-end project overview, architecture, quick start, and usage guide.
- **[Automator Software README (`mex-puppet/README.md`)](./mex-puppet/README.md)**: Detailed architecture and module reference for the `mex-puppet` Python application, WebSocket command server, Page Objects, OCR pipeline, and RTF parser.
- **[DuckDB CSV Analytics Service README (`csv-db/README.md`)](./csv-db/README.md)**: Standalone DuckDB CSV view initializer, supported export groups, configuration, and DuckDB UI guide (see also [`csv-db/design.md`](./csv-db/design.md)).
- **[Docker & Exposed Services README (`docker/README.md`)](./docker/README.md)**: Detailed breakdown of the `front-end`, `mex-puppet`, and `csv-db` Docker images, `supervisord` processes, ports, Nginx routes, WebDAV shares, and DuckDB UI proxy.

---

## Project Structure

```text
camilla-scripts/
├── README.md                                     # Main project documentation
├── docker-compose.yml                            # Multi-container definition (front-end + mex-puppet + optional csv-db)
├── build_and_run.sh                              # Build, launch, and optional background rclone WebDAV sync script
├── env.template                                  # Environment variables template (copy to .env)
├── downloads/                                    # Host folder synced from container WebDAV (/webdav/) when WEBDAV_SYNC=true
│   └── tmp/                                      # Synced temporary canvas PNG screenshots and OCR CSVs
├── docker/
│   ├── README.md                                 # Documentation of Docker images and exposed services
│   ├── front-end/
│   │   ├── Dockerfile                            # Debian slim + Nginx + libnginx-mod-http-dav-ext
│   │   ├── start_nginx.sh                        # Configures dynamic DNS resolver and launches Nginx
│   │   ├── nginx.conf                            # Reverse proxy for dashboard, control UI, /api, /ws, noVNC, WebDAV & DuckDB UI
│   │   ├── index.html                            # Browser Control Panel (commands, queue, logs, embedded noVNC, quick links)
│   │   └── assets/                               # Control Panel CSS and vanilla JS WebSocket/REST client
│   ├── mex-puppet/
│   │   ├── Dockerfile                            # Python 3.14, Firefox ESR, Geckodriver, VNC, Tesseract, FastAPI/Uvicorn
│   │   └── supervisord.conf                      # Process manager for Xvfb, Fluxbox, x11vnc, noVNC, and main.py API server
│   └── csv-db/
│       └── Dockerfile                            # Python 3.14 + DuckDB 1.5.6 + pre-installed DuckDB UI extension
├── csv-db/
│   ├── README.md                                 # Documentation for the csv-db DuckDB analytics service
│   ├── design.md                                 # UML class diagram and OO design specification
│   ├── requirements.txt                          # Python dependencies (duckdb==1.5.6)
│   ├── sql/
│   │   ├── 000__comment_group_views.sql          # DuckDB COMMENT ON VIEW/COLUMN metadata for group views
│   │   ├── 001__compute_foglio_articoli.sql      # Custom DuckDB views (foglio_articoli_no_formule, foglio_articoli)
│   │   └── 002__inventory_description_changes.sql # Per-article before/after description change history
│   └── src/
│       ├── main.py                               # Long-running daemon, workspace watcher, DuckDB UI & TCP proxy
│       ├── DuckDbInitializer.py                  # Orchestrator for CSV view registration, SQL scripts & CSV export
│       ├── SqlClient.py                          # DuckDB connection lifecycle & query wrapper
│       ├── CsvRepository.py                      # Recursive CSV scanner, encoding detector & header reader
│       ├── CsvGroup.py                           # Mexal CSV filename classification & metadata parser
│       ├── CsvInfo.py                            # Immutable CSV metadata value object
│       ├── Csv2ViewTransformerFactory.py         # Factory for Csv2ViewTransformer
│       ├── Csv2ViewTransformer.py                # Identifier sanitizer and DuckDB view DDL generator
│       ├── SqlScriptRepository.py                # Discovers and parses ===-delimited .sql scripts
│       ├── SqlStatement.py                       # Immutable SQL statement value object
│       └── errors.py                             # Domain exceptions
└── mex-puppet/
    ├── README.md                                 # Detailed documentation of the mex-puppet software
    ├── requirements.txt                          # Python dependencies (Selenium, OpenCV, PyTesseract, Pandas, etc.)
    ├── design.md                                 # Design notes
    └── src/
        ├── main.py                               # FastAPI + Uvicorn entrypoint (WebSocket commands, REST queue/health, eager Firefox)
        ├── MexalPupet.py                         # High-level automation controller (MexalPuppet class)
        ├── control/                              # Command Pattern registry, FIFO queue manager, log bridge & WebSocket hub
        ├── test_highlight.py                     # Offline HTML5 <canvas> test harness for OCR & SVG highlighting
        ├── pages/                                # DOM and Canvas Page Object Models
        ├── generators/                           # Excel template downloader & Articoli.xlsx generator
        └── utils/                                # Canvas, OCR, RTF parsers, DownloadManager, Telegram & logging
```

---

## System Architecture

```mermaid
flowchart LR
    subgraph Host["Host Machine"]
        Browser["Web Browser<br/>http://localhost:8080<br/>http://duckdb.localhost:8080<br/>http://dash.localhost:8080"]
        Rclone["build_and_run.sh<br/>(optional rclone WebDAV sync)"]
        HostDownloads["./downloads/"]
    end

    subgraph Docker["Docker / Podman Compose Network (Internal Only)"]
        subgraph FrontEnd["front-end Container (Only Host Port :8080)"]
            Nginx["Nginx (:6080)<br/>Dashboard, Control UI, /api, /ws, noVNC, WebDAV, DuckDB UI"]
        end

        subgraph Automator["mex-puppet Container (Internal :6081, :8000)"]
            NoVNC["noVNC (:6081) + x11vnc + Xvfb (:0)<br/>Fluxbox Desktop"]
            App["mex-puppet (main.py :8000)<br/>FastAPI WS/REST + FIFO Queue + Selenium/OCR"]
        end

        SharedVol[("downloaded_files<br/>Shared Volume<br/>(/app/downloaded)")]
        TmpVol[("mex_puppet_tmp<br/>Shared Volume<br/>(/tmp/mex-puppet)")]

        subgraph CsvDb["csv-db Container (profile: analytic, Internal :4200, :4214)"]
            DuckDbDaemon["csv-db (main.py)<br/>Auto CSV/SQL View Refresh"]
            DuckDbUI["DuckDB UI (:4213 loopback)<br/>+ TCP Proxy (:4214)"]
            DashUI["Dash (gropaul/dash)<br/>HTTP Server (:4200)"]
        end
    end

    Browser -->|Port 8080| Nginx
    Nginx -->|Proxy /api & /ws -> mex-puppet:8000| App
    Nginx -->|Proxy mex-puppet:6081| NoVNC
    Nginx -->|WebDAV /webdav/| SharedVol
    Nginx -->|WebDAV /webdav/tmp/| TmpVol
    Nginx -->|duckdb.localhost -> csv-db:4214| DuckDbUI
    Nginx -->|dash.localhost -> csv-db:4200| DashUI
    App -->|Runs Firefox on DISPLAY :0| NoVNC
    App -->|Saves CSV / RTF| SharedVol
    App -->|Saves Debug PNG / CSV| TmpVol
    Rclone -.->|Polls /webdav/ every 5s<br/>when WEBDAV_SYNC=true| Nginx
    Rclone --> HostDownloads
    SharedVol -->|Mounted R/W| CsvDb
    DuckDbDaemon -->|Registers Lazy Views| DuckDbUI
    DuckDbDaemon -->|Registers Lazy Views| DashUI
```

---

## Prerequisites

- **Docker** (with `docker compose`) or **Podman** (with `podman-compose`).
- **rclone** *(optional, only required when `WEBDAV_SYNC=true` is enabled in `.env` so `build_and_run.sh` can mirror exported files from WebDAV to `./downloads` on the host)*.
- A modern web browser to access the **noVNC** remote desktop, **WebDAV** interface, and **DuckDB UI**.

---

## Getting Started

### 1. Configure Environment & Profiles (`.env`)

Before starting the stack, copy [`env.template`](./env.template) to `.env` in the project root directory (next to `docker-compose.yml`) and fill in your settings:

```dotenv
# Enable the optional DuckDB analytics container (csv-db).
# Leave empty (COMPOSE_PROFILES=) or comment out to disable it and run only front-end and mex-puppet.
COMPOSE_PROFILES=analytic

# Enable optional background rclone WebDAV-to-host sync in build_and_run.sh (disabled by default).
#WEBDAV_SYNC=true
```

- **Compose Profiles (`COMPOSE_PROFILES`)**: `front-end` and `mex-puppet` are base services and always start. `csv-db` belongs to the `analytic` profile:
  - Set `COMPOSE_PROFILES=analytic` to run `front-end`, `mex-puppet`, and `csv-db`.
  - Set `COMPOSE_PROFILES=` (or comment it out) to run only `front-end` and `mex-puppet`.
  - With Docker Compose, you can also override `.env` per command via `docker compose --profile analytic up --build`.
- **WebDAV Host Sync (`WEBDAV_SYNC`)**: Background `rclone` mirroring of `/webdav/` to `./downloads` in `build_and_run.sh` is **disabled by default**. Set `WEBDAV_SYNC=true` in `.env` (requires `rclone` installed on the host) to enable it.
- **Security**: `.env` is listed in `.gitignore` so your credentials and secrets are never committed to version control.

### 2. Build and Start the Stack

#### Option A: Using `build_and_run.sh` (Compose + Optional Host Sync)
The repository includes a convenience script that builds and brings up the enabled services via `$COMPOSE_CMD` (default `docker compose`, overridable via `COMPOSE_CMD` in `.env`). If `WEBDAV_SYNC=true` is set in `.env`, it also starts a background `rclone` loop syncing `http://127.0.0.1:8080/webdav/` to `./downloads` every 5 seconds:

```bash
chmod +x build_and_run.sh

# Run in foreground (Ctrl+C stops containers and rclone sync):
./build_and_run.sh

# Build and start containers (and rclone sync if enabled) in the background:
./build_and_run.sh --detach

# Stop running containers (if present) and any background rclone sync:
./build_and_run.sh --stop
```

#### Option B: Using Docker Compose Directly
```bash
# Base stack (front-end + mex-puppet):
docker compose up --build

# Full stack (front-end + mex-puppet + csv-db DuckDB analytics):
docker compose --profile analytic up --build
```

- **Host Port Isolation**: Only `front-end` publishes a port to the host (`127.0.0.1:8080 -> 6080`). Both `mex-puppet` (`6081`, `8000`) and `csv-db` (`4200`, `4214`) are reachable exclusively inside the Compose internal network.
- **Shared Volumes**: Exported files written to `/app/downloaded` are persisted in `downloaded_files` (shared across `front-end`, `mex-puppet`, and `csv-db`), and debug screenshots/CSVs in `/tmp/mex-puppet` are shared between `mex-puppet` and `front-end` via `mex_puppet_tmp`.

---

### 3. Access the Web Services

Once the containers are running, all host traffic enters through `front-end` on port `8080`:

| Service | URL / Endpoint | Description |
| :--- | :--- | :--- |
| **Web Control Panel** | `http://localhost:8080/` | Browser UI to trigger commands via WebSocket, manage the FIFO queue, set `download_dir`, watch live logs, toggle embedded noVNC, and open WebDAV / DuckDB UI / Dash |
| **WebSocket Command Channel** | `ws://localhost:8080/ws` | Bidirectional JSON command submission + live log & queue event stream |
| **Health & Queue REST API** | `http://localhost:8080/api/health`, `/api/queue` | `GET /api/health`, `GET /api/queue`, `GET /api/queue/{id}`, `DELETE /api/queue/{id}`, `DELETE /api/queue`, `GET /api/logs` |
| **noVNC Remote Desktop** | `http://localhost:8080/vnc.html?autoconnect=true` | Interactive browser view of the Fluxbox X11 desktop (`1920x1080`) |
| **WebDAV — Downloaded Files** | `http://localhost:8080/webdav/` | Browse/download exported `.csv` and `.rtf` files (`dav://localhost:8080/webdav/`) |
| **WebDAV — Temp & OCR Debug** | `http://localhost:8080/webdav/tmp/` | Inspect captured `<canvas>` `.png` screenshots and `.csv` OCR hierarchies |
| **DuckDB UI (via `front-end`)** | `http://duckdb.localhost:8080/` | Interactive DuckDB SQL UI proxied through `front-end` *(requires `analytic` profile)* |
| **Dash Workbench (via `front-end`)** | `http://dash.localhost:8080/` | Interactive `gropaul/dash` visual SQL canvas & dashboards proxied through `front-end` *(requires `analytic` profile)* |

---

### 4. Use the Web Control Panel

`mex-puppet` automatically launches **Firefox ESR** and the **FastAPI WebSocket/REST server** on startup via `supervisord`. Open **`http://localhost:8080/`**:

1. Click **Show Embedded noVNC** (or open `/vnc.html?autoconnect=true` in another tab) to see Firefox.
2. Click **Open** in the Control Panel:
   - Firefox navigates to `https://passgo.cloud` and automatically populates the **Domain** and **Username** fields.
3. **Enter Password Manually**:
   - In the noVNC desktop, type your password into the Mexal login form (do **not** click the web page's login button yourself).
4. Click **Login** in the Control Panel:
   - The automator submits the login form, waits for the `<canvas>` workspace to load, selects role `A`, and clicks *Continua*.
5. **Queue Exports & Reports**:
   - Optionally change the active subfolder under `base_download_dir` using the **Download Directory** bar (`Set Folder` / `Reset Today`).
   - Trigger **Esporta Inventario** (with date picker), **Articoli**, **Alias**, **Fornitori**, **Nature Art.**, **Cat. Art.**, **Weekly XLSX**, **Send Telegram**, **Send Message** (`send_telegram_message`), **Clear Queue on Error** (`clear_queue_on_error`, with signed `count`: `>0` remove `N`, `0` remove all, `<0` keep `|N|` trailing commands), or **Clear Tmp** (`clear_tmp_dir`, empties `/tmp/mex-puppet`). Commands clicked while another command is running are automatically queued in FIFO order and can be inspected or cancelled in the **Command Queue** panel while live logs stream below.

---

### 5. Query Exported Data with DuckDB (`csv-db`)

When the `analytic` profile is enabled, `csv-db` scans `/app/downloaded` on startup and every 30 seconds thereafter, automatically refreshing all DuckDB views whenever CSV or SQL files change. Open **`http://duckdb.localhost:8080/`** (DuckDB UI) or **`http://dash.localhost:8080/`** (Dash visual workbench & dashboards) to run SQL queries interactively:

```sql
SHOW TABLES;

-- Query the computed articles sheet (from csv-db/sql/001__compute_foglio_articoli.sql)
SELECT * FROM foglio_articoli LIMIT 20;

-- Query the latest inventory snapshot
SELECT file_name, row_number, reference_date, export_ts, "Codice_articolo", "Descrizione_articolo", "Esistenza", "Prezzo", "Valore"
FROM inventory
LIMIT 20;

-- Query the unified historical inventory view across all exported snapshots
SELECT file_name, row_number, reference_date, export_ts, "Codice_articolo", "Descrizione_articolo", "Esistenza", "Prezzo", "Valore"
FROM inventory_all
LIMIT 20;
```
