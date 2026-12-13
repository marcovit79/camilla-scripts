# mex-puppet (Mexal Automator & DuckDB Analytics Stack)

**mex-puppet** is a containerized browser automation, Optical Character Recognition (OCR), and DuckDB SQL analytics platform built to automate data extraction and reporting workflows on **Passepartout Mexal / Passgo** (`https://passgo.cloud`).

Because the Mexal web client renders its application workspace inside HTML5 `<canvas>` elements rather than standard DOM nodes, traditional Selenium selectors cannot directly inspect or click internal UI controls after authentication. **mex-puppet** solves this by combining **Selenium WebDriver** with **OpenCV** and **Tesseract OCR** (configured for Italian) to capture canvas frames, reconstruct text hierarchies, overlay real-time SVG visual highlights, and calculate exact pixel coordinates for mouse and keyboard automation.

Exported data files (inventory reports and CSV archives) are automatically exposed over **WebDAV**, synced to the host filesystem via **rclone**, and indexed as lazy views by the optional **`csv-db`** (**DuckDB**) analytics container with an embedded browser UI.

---

## Key Features

- **Visual Desktop Environment (noVNC + `front-end` Nginx Dashboard)**:
  Runs a virtual X11 display (`Xvfb` at `1920x1080x24`), `Fluxbox` window manager, `x11vnc`, and `noVNC` inside the `mex-puppet` container, fronted by a dedicated `front-end` **Nginx** reverse proxy & WebDAV container so you can watch and interact with the browser and Tkinter GUI live from your host browser.
- **Interactive Tkinter Control Panel with Live Hot-Reloading**:
  Provides an on-screen GUI (`Gui.py`) with log output, a localized Italian date picker (`tkcalendar`), and one-click workflow buttons. Modules are dynamically reloaded via `importlib.reload()` before each action so code edits on the host take effect immediately without restarting Firefox.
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
  Recursively scans exported `.csv` files in the shared `downloaded_files` volume and registers lazy DuckDB `read_csv` views (`ext_*`), enriched per-file views (`v_*` with `file_name`, `row_number`, and filename metadata), unified multi-file `UNION ALL BY NAME` historical views (`*_all`), latest-snapshot alias views (`inventory`, `articles_1_anag`, `articles_5_prices`, `alias_articles`, `suppliers`, `articles_natures`, `articles_categories`), and custom views from `csv-db/sql/*.sql` (such as `foglio_articoli`), exposed via the embedded **DuckDB UI** on port `4213` and `http://duckdb.localhost:8080/`.
- **WebDAV File Sharing & Host Sync**:
  Exposes downloaded archives (`/webdav/`) and OCR debug artifacts (`/webdav/tmp/`) over HTTP/WebDAV, with automatic background synchronization to `./downloads` on the host via `build_and_run.sh`.

---

## Documentation Index

- **[Root README](./README.md)** *(this file)*: End-to-end project overview, architecture, quick start, and usage guide.
- **[Automator Software README (`mex-puppet/README.md`)](./mex-puppet/README.md)**: Detailed architecture and module reference for the `mex-puppet` Python application, GUI, Page Objects, OCR pipeline, and RTF parser.
- **[DuckDB CSV Analytics Service README (`csv-db/README.md`)](./csv-db/README.md)**: Standalone DuckDB CSV view initializer, supported export groups, configuration, and DuckDB UI guide (see also [`csv-db/design.md`](./csv-db/design.md)).
- **[Docker & Exposed Services README (`docker/README.md`)](./docker/README.md)**: Detailed breakdown of the `front-end`, `mex-puppet`, and `csv-db` Docker images, `supervisord` processes, ports, Nginx routes, WebDAV shares, and DuckDB UI proxy.

---

## Project Structure

```text
camilla-scripts/
├── README.md                                     # Main project documentation
├── docker-compose.yml                            # Multi-container definition (front-end + mex-puppet + optional csv-db)
├── build_and_run.sh                              # Build, launch, and background rclone WebDAV sync script
├── env.template                                  # Environment variables template (copy to .env)
├── downloads/                                    # Host folder synced from container WebDAV (/webdav/)
│   └── tmp/                                      # Synced temporary canvas PNG screenshots and OCR CSVs
├── docker/
│   ├── README.md                                 # Documentation of Docker images and exposed services
│   ├── front-end/
│   │   ├── Dockerfile                            # Debian slim + Nginx + libnginx-mod-http-dav-ext
│   │   ├── start_nginx.sh                        # Configures dynamic DNS resolver and launches Nginx
│   │   ├── nginx.conf                            # Reverse proxy for dashboard, noVNC, WebDAV, and DuckDB UI
│   │   └── index.html                            # Web dashboard linking to noVNC, WebDAV, and DuckDB UI
│   ├── mex-puppet/
│   │   ├── Dockerfile                            # Python 3.14, Firefox ESR, Geckodriver, VNC, Tesseract
│   │   └── supervisord.conf                      # Process manager for Xvfb, Fluxbox, x11vnc, and noVNC
│   └── csv-db/
│       └── Dockerfile                            # Python 3.14 + DuckDB 1.5.6 + pre-installed DuckDB UI extension
├── csv-db/
│   ├── README.md                                 # Documentation for the csv-db DuckDB analytics service
│   ├── design.md                                 # UML class diagram and OO design specification
│   ├── requirements.txt                          # Python dependencies (duckdb==1.5.6)
│   ├── sql/
│   │   └── 000__compute_foglio_articoli.sql      # Custom DuckDB views (foglio_articoli_no_formule, foglio_articoli)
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
        ├── main.py                               # Application entry point (launches MexalPuppet & Tkinter GUI)
        ├── Gui.py                                # Tkinter control panel with date picker & live module reload
        ├── MexalPupet.py                         # High-level automation controller (MexalPuppet class)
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
        Browser["Web Browser<br/>http://localhost:8080<br/>http://duckdb.localhost:8080<br/>http://localhost:4213"]
        Rclone["build_and_run.sh<br/>(rclone WebDAV sync)"]
        HostDownloads["./downloads/"]
    end

    subgraph Docker["Docker / Podman Compose Network"]
        subgraph FrontEnd["front-end Container"]
            Nginx["Nginx (:6080)<br/>Dashboard, noVNC, WebDAV, DuckDB UI Proxy"]
        end

        subgraph Automator["mex-puppet Container"]
            NoVNC["noVNC (:6081) + x11vnc + Xvfb (:0)<br/>Fluxbox Desktop"]
            App["mex-puppet (main.py)<br/>Tkinter GUI + Selenium + OCR"]
        end

        SharedVol[("downloaded_files<br/>Shared Volume<br/>(/app/downloaded)")]
        TmpVol[("mex_puppet_tmp<br/>Shared Volume<br/>(/tmp/mex-puppet)")]

        subgraph CsvDb["csv-db Container (profile: analytic)"]
            DuckDbDaemon["csv-db (main.py)<br/>Auto CSV/SQL View Refresh"]
            DuckDbUI["DuckDB UI (:4213 loopback)<br/>+ TCP Proxy (:4214)"]
        end
    end

    Browser -->|Port 8080| Nginx
    Browser -->|Port 4213| DuckDbUI
    Nginx -->|Proxy mex-puppet:6081| NoVNC
    Nginx -->|WebDAV /webdav/| SharedVol
    Nginx -->|WebDAV /webdav/tmp/| TmpVol
    Nginx -->|duckdb.localhost -> csv-db:4214| DuckDbUI
    App -->|Runs on DISPLAY :0| NoVNC
    App -->|Saves CSV / RTF| SharedVol
    App -->|Saves Debug PNG / CSV| TmpVol
    Rclone -->|Polls /webdav/ every 5s| Nginx
    Rclone --> HostDownloads
    SharedVol -->|Mounted R/W| CsvDb
    DuckDbDaemon -->|Registers Lazy Views| DuckDbUI
```

---

## Prerequisites

- **Docker** (with `docker compose`) or **Podman** (with `podman-compose`).
- **rclone** *(optional, used by `build_and_run.sh` to automatically mirror exported files from WebDAV to `./downloads` on the host)*.
- A modern web browser to access the **noVNC** remote desktop, **WebDAV** interface, and **DuckDB UI**.

---

## Getting Started

### 1. Configure Environment & Profiles (`.env`)

Before starting the stack, copy [`env.template`](./env.template) to `.env` in the project root directory (next to `docker-compose.yml`) and fill in your settings:

```dotenv
# Enable the optional DuckDB analytics container (csv-db).
# Leave empty (COMPOSE_PROFILES=) or comment out to run only front-end and mex-puppet.
COMPOSE_PROFILES=analytic
```

- **Compose Profiles (`COMPOSE_PROFILES`)**: `front-end` and `mex-puppet` are base services and always start. `csv-db` belongs to the `analytic` profile:
  - Set `COMPOSE_PROFILES=analytic` to run `front-end`, `mex-puppet`, and `csv-db`.
  - Set `COMPOSE_PROFILES=` (or comment it out) to run only `front-end` and `mex-puppet`.
  - With Docker Compose, you can also override `.env` per command via `docker compose --profile analytic up --build`.
- **Security**: `.env` is listed in `.gitignore` so your credentials and secrets are never committed to version control.

### 2. Build and Start the Stack

#### Option A: Using `build_and_run.sh` (Compose + Automatic Host Sync)
The repository includes a convenience script that builds the enabled services via `$COMPOSE_CMD` (default `docker compose`, overridable via `COMPOSE_CMD` in `.env`), starts a background `rclone` loop syncing `http://127.0.0.1:8080/webdav/` to `./downloads` every 5 seconds, and brings up the stack:

```bash
chmod +x build_and_run.sh
./build_and_run.sh
```

#### Option B: Using Docker Compose Directly
```bash
# Base stack (front-end + mex-puppet):
docker compose up --build

# Full stack (front-end + mex-puppet + csv-db DuckDB analytics):
docker compose --profile analytic up --build
```

- **Live Code Reloading**: `./mex-puppet/src` is bind-mounted at `/app/src` inside `mex-puppet`. Any edits made on the host are immediately picked up when clicking buttons in the Tkinter GUI.
- **Shared Volumes**: Exported files written to `/app/downloaded` are persisted in `downloaded_files` (shared across `front-end`, `mex-puppet`, and `csv-db`), and debug screenshots/CSVs in `/tmp/mex-puppet` are shared between `mex-puppet` and `front-end` via `mex_puppet_tmp`.

---

### 3. Access the Web Services

Once the containers are running, the following endpoints are available on your host:

| Service | URL / Endpoint | Description |
| :--- | :--- | :--- |
| **mex-puppet Dashboard** | `http://localhost:8080/` | Landing page with links to noVNC, WebDAV directories, and DuckDB UI |
| **noVNC Remote Desktop** | `http://localhost:8080/vnc.html?autoconnect=true` | Interactive browser view of the Fluxbox X11 desktop (`1920x1080`) |
| **WebDAV — Downloaded Files** | `http://localhost:8080/webdav/` | Browse/download exported `.csv` and `.rtf` files (`dav://localhost:8080/webdav/`) |
| **WebDAV — Temp & OCR Debug** | `http://localhost:8080/webdav/tmp/` | Inspect captured `<canvas>` `.png` screenshots and `.csv` OCR hierarchies |
| **DuckDB UI (via Nginx)** | `http://duckdb.localhost:8080/` | Interactive DuckDB SQL UI proxied through `front-end` *(requires `analytic` profile)* |
| **DuckDB UI (direct)** | `http://localhost:4213/` | Direct host port mapping to the `csv-db` container *(requires `analytic` profile)* |

---

### 4. Launch and Use the Automator GUI

Open the **noVNC Remote Desktop** at `http://localhost:8080/vnc.html?autoconnect=true` and start the Python application either from the Fluxbox desktop menu (*Right-click on desktop -> Terminal*) or from your host terminal:

```bash
docker compose exec -e DISPLAY=:0 mex-puppet python3 /app/src/main.py
```

When `main.py` starts:
1. **Firefox ESR** launches on the virtual desktop along with the **mex-puppet Tkinter GUI** window.
2. Click **Open** in the GUI:
   - Firefox navigates to `https://passgo.cloud` and automatically populates the **Domain** and **Username** fields.
3. **Enter Password Manually**:
   - In the noVNC window, type your password into the Mexal login form (do **not** click the web page's login button yourself).
4. Click **Login** in the GUI:
   - The automator submits the login form, waits for the `<canvas>` workspace to load, uses OCR to detect the *"Livello di gestione temporaneo per questa sessione"* dialog, selects role `A`, and clicks *Continua*.
5. **Run Exports**:
   - **Esporta Inventario**: Select a reference date (`Data rif.`) using the calendar widget and click **Esporta Inventario**. Both the raw `.rtf` and converted `.csv` (`inventory_<YYYYMMDD>_<YYYY-MM-DD_HH-MM>.csv`) are saved to `/app/downloaded/<YYYY-MM-DD>/`.
   - **Articoli**: Click **Articoli** to export `articles_1_anag_<ts>.csv` and `articles_5_prices_<ts>.csv`.
   - **Alias**: Click **Alias** to export `alias_articles_<ts>.csv`.
   - **Fornitori**: Click **Fornitori** to export supplier records (`suppliers_<ts>.csv`).
   - **Nature Art. / Cat. Art.**: Export and convert article natures and categories lookup CSVs.

---

### 5. Query Exported Data with DuckDB (`csv-db`)

When the `analytic` profile is enabled, `csv-db` scans `/app/downloaded` on startup and every 30 seconds thereafter, automatically refreshing all DuckDB views whenever CSV or SQL files change. Open **`http://localhost:4213/`** or **`http://duckdb.localhost:8080/`** to run SQL queries interactively:

```sql
SHOW TABLES;

-- Query the computed articles sheet (from csv-db/sql/000__compute_foglio_articoli.sql)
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
