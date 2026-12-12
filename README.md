# mex-puppet (Mexal Automator & Analytics Stack)

**mex-puppet** is a containerized browser automation, Optical Character Recognition (OCR), and SQL analytics platform built to automate data extraction and reporting workflows on **Passepartout Mexal / Passgo** (`https://passgo.cloud`).

Because the Mexal web client renders its application workspace inside HTML5 `<canvas>` elements rather than standard DOM nodes, traditional Selenium selectors cannot directly inspect or click internal UI controls after authentication. **mex-puppet** solves this by combining **Selenium WebDriver** with **OpenCV** and **Tesseract OCR** (configured for Italian) to capture canvas frames, reconstruct text hierarchies, overlay real-time SVG visual highlights, and calculate exact pixel coordinates for mouse and keyboard automation.

Exported data files (inventory reports and CSV archives) are automatically exposed over **WebDAV**, synced to the host filesystem via **rclone**, and indexed into an **Apache Spark SQL Thrift Server** for immediate SQL querying.

---

## Key Features

- **Visual Desktop Environment (noVNC + Nginx Dashboard)**:
  Runs a virtual X11 display (`Xvfb` at `1920x1080x24`), `Fluxbox` window manager, `x11vnc`, `noVNC`, and an `Nginx` reverse proxy inside the `mexal-automator` container so you can watch and interact with the browser and Tkinter GUI live from your host browser.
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
- **Zero-Config Spark SQL Analytics (`spark-sql`)**:
  Automatically discovers all exported `.csv` files in the shared Docker volume and registers per-file `EXTERNAL TABLE`s (`ext_*`), enriched per-file views (`v_*` with `file_name`, `row_number`, and filename metadata), unified multi-file `UNION ALL` historical views (`inventory_all`, `articles_1_anag_all`, `articles_5_prices_all`, `alias_articles_all`, `suppliers_all`), latest-snapshot alias views (`inventory`, `articles_1_anag`, `articles_5_prices`, `alias_articles`, `suppliers`), and custom views from `mex-puppet/init-spark/sql/*.sql` queryable via JDBC/HiveServer2 on port `10000`.
- **Self-Hosted Metabase BI (`metabase`)**:
  Automatically provisions Metabase on port `3000` (persisted via embedded H2 volume `metabase_data`), connects it to the `spark-sql` Thrift Server (`spark-sql:10000/default`) on startup, and refreshes Metabase's schema automatically after `init-spark` updates views.
- **WebDAV File Sharing & Host Sync**:
  Exposes downloaded archives (`/webdav/`) and OCR debug artifacts (`/webdav/tmp/`) over HTTP/WebDAV, with automatic background synchronization to `./downloads` on the host via `build_and_run.sh`.

---

## Documentation Index

- **[Root README](./README.md)** *(this file)*: End-to-end project overview, architecture, quick start, and usage guide.
- **[Automator Software README (`mex-puppet/automator/README.md`)](./mex-puppet/automator/README.md)**: Detailed architecture and module reference for the `mex-automator` Python application, GUI, Page Objects, OCR pipeline, and RTF parser.
- **[Docker & Exposed Services README (`docker/README.md`)](./docker/README.md)**: Detailed breakdown of the `mexal-automator` and `spark-sql` Docker images, `supervisord` processes, ports, Nginx routes, WebDAV shares, and Spark SQL endpoints.

---

## Project Structure

```text
camilla-scripts/
├── README.md                                     # Main project documentation
├── docker-compose.yml                            # Multi-container definition (mexal-automator + spark-sql + metabase)
├── build_and_run.sh                              # Build, launch, and background rclone WebDAV sync script
├── env.template                                  # Environment variables template (copy to .env)
├── downloads/                                    # Host folder synced from container WebDAV (/webdav/)
│   └── tmp/                                      # Synced temporary canvas PNG screenshots and OCR CSVs
├── docker/
│   ├── README.md                                 # Documentation of Docker images and exposed services
│   ├── mexal-automator/
│   │   ├── Dockerfile                            # Python 3.14, Firefox ESR, Geckodriver, VNC, Tesseract, Nginx
│   │   ├── supervisord.conf                      # Process manager for Xvfb, Fluxbox, x11vnc, noVNC, and Nginx
│   │   ├── nginx.conf                            # Reverse proxy for dashboard, noVNC, and WebDAV shares
│   │   └── index.html                            # Web dashboard linking to noVNC and WebDAV endpoints
│   └── spark-sql/
│       ├── Dockerfile                            # Apache Spark 3.5.3 + Python PyHive/Thrift + Supervisor
│       ├── supervisord.conf                      # Process manager for Spark Thrift Server and init_spark.py
│       ├── requirements.txt                      # Python dependencies for Spark initializer (pyhive, thrift)
│       └── init_spark.py                         # Auto-registers CSV external tables and views every 5 min
└── mex-puppet/
    ├── init-spark/                               # Spark SQL table/view initialization scripts and SQL views
    └── automator/
        ├── README.md                             # Detailed documentation of the mex-automator software
        ├── requirements.txt                      # Python dependencies (Selenium, OpenCV, PyTesseract, Pandas, etc.)
        ├── design.md                             # Design notes
        └── src/
            ├── main.py                           # Application entry point (launches MexalPuppet & Tkinter GUI)
            ├── Gui.py                            # Tkinter control panel with date picker & live module reload
            ├── MexalPupet.py                     # High-level automation controller (MexalPuppet class)
            ├── test_highlight.py                 # Offline HTML5 <canvas> test harness for OCR & SVG highlighting
            ├── pages/
            │   ├── LoginPage.py                  # DOM Page Object for https://passgo.cloud login
            │   ├── ChooseRolePage.py             # Canvas Page Object for post-login role selection
            │   ├── MenuBar.py                    # Multi-canvas navigator for top bar and cascading submenus
            │   ├── PrintInventoryPage.py         # Canvas Page Object for Warehouse Inventory RTF export
            │   ├── ExportArticlesArchivePage.py  # Canvas Page Object for Articles & Prices CSV export
            │   ├── ExportAliasArchivePage.py     # Canvas Page Object for Article Aliases CSV export
            │   └── ExportFornitoriArchivePage.py # Canvas Page Object for Suppliers (Fornitori) CSV export
            └── utils/
                ├── CanvasWrapper.py              # Selenium <canvas> screenshot, OCR, SVG highlight & click engine
                ├── OcrWrapper.py                 # OpenCV preprocessing, Tesseract OCR & hierarchy aggregation
                ├── RtfInventoryParser.py         # Converts Mexal -INVARTM RTF exports into semicolon CSVs
                ├── DownloadManager.py            # Monitors ~/Downloads and moves completed files
                ├── KeyboardInput.py              # Selenium ActionChains keyboard input helper
                ├── drawing_utils.py              # OpenCV bounding-box and center-point image annotator
                ├── Logger.py                     # Logging wrapper around Prompter
                └── Prompter.py                   # CLI output and interactive user prompt helper
```

---

## System Architecture

```mermaid
flowchart LR
    subgraph Host["Host Machine"]
        Browser["Web Browser<br/>http://localhost:8080"]
        SQLClient["SQL Client / DBeaver<br/>jdbc:hive2://localhost:10000"]
        Rclone["build_and_run.sh<br/>(rclone WebDAV sync)"]
        HostDownloads["./downloads/"]
    end

    subgraph Docker["Docker / Podman Compose Network"]
        subgraph Automator["mexal-automator Container"]
            Nginx["Nginx (:6080)<br/>Dashboard, noVNC Proxy, WebDAV"]
            NoVNC["noVNC + x11vnc + Xvfb (:0)<br/>Fluxbox Desktop"]
            App["mex-automator (main.py)<br/>Tkinter GUI + Selenium + OCR"]
            TmpDir["/tmp/mex-puppet<br/>(Screenshots & OCR CSVs)"]
        end

        SharedVol[("downloaded_files<br/>Shared Volume<br/>(/app/downloaded)")]

        subgraph Spark["spark-sql Container"]
            Thrift["Spark Thrift Server<br/>(:10000 JDBC / :4040 UI)"]
            InitSpark["init_spark.py<br/>(Auto DDL Refresh)"]
        end
    end

    Browser -->|Port 8080| Nginx
    Nginx -->|Proxy :6081| NoVNC
    Nginx -->|WebDAV /webdav/| SharedVol
    Nginx -->|WebDAV /webdav/tmp/| TmpDir
    App -->|Runs on DISPLAY :0| NoVNC
    App -->|Saves CSV / RTF| SharedVol
    App -->|Saves Debug PNG / CSV| TmpDir
    Rclone -->|Polls /webdav/ every 5s| Nginx
    Rclone --> HostDownloads
    SharedVol -->|Mounted R/W| Spark
    InitSpark -->|Creates Tables & Views| Thrift
    SQLClient -->|Port 10000| Thrift
```

---

## Prerequisites

- **Docker** (with `docker compose`) or **Podman** (with `podman-compose`).
- **rclone** *(optional, used by `build_and_run.sh` to automatically mirror exported files from WebDAV to `./downloads` on the host)*.
- A modern web browser to access the **noVNC** remote desktop and **WebDAV** interface.

---

## Getting Started

### 1. Configure Environment & Profiles (`.env`)

Before starting the stack, create or edit the `.env` file in the project root directory (next to `docker-compose.yml`):

```dotenv
# Enable the optional analytics stack (spark-sql + metabase).
# Leave empty (COMPOSE_PROFILES=) or comment out to run only mexal-automator.
COMPOSE_PROFILES=analytic

MB_ADMIN_EMAIL=admin@mex-puppet.local
MB_ADMIN_PASSWORD=your-strong-password-123
```

- **Compose Profiles (`COMPOSE_PROFILES`)**: `mexal-automator` is a base service and always starts. `spark-sql` and `metabase` belong to the `analytic` profile:
  - Set `COMPOSE_PROFILES=analytic` to run all three containers.
  - Set `COMPOSE_PROFILES=` (or comment it out) to disable `spark-sql` and `metabase` and run only `mexal-automator`.
  - With Docker Compose, you can also override `.env` per command via `docker compose --profile analytic up --build`.
- **Security**: `.env` is listed in `.gitignore` so your credentials are never committed to version control.
- **Required Variables (when `analytic` is enabled)**: Both `MB_ADMIN_EMAIL` and `MB_ADMIN_PASSWORD` must be set when running `metabase`. If either variable is missing or empty, the Metabase initialization script will print an error message and stop startup immediately.
- **Password Requirements**: Metabase requires passwords to be at least 6 characters long and contain at least 1 digit.
- **Shared Credentials**: Both `metabase` (initial setup & Spark registration) and `spark-sql` (automatic post-refresh schema sync) read these variables from `.env`.
- **Changing Credentials After First Boot**: First-boot setup only runs when the `metabase_data` volume is empty. To change credentials later, either update them in Metabase (**Account Settings**) and update `.env` to match, or remove the `metabase_data` volume and restart the stack.

### 2. Build and Start the Stack

#### Option A: Using `build_and_run.sh` (Podman Compose + Automatic Host Sync)
The repository includes a convenience script that builds the containers via `podman-compose`, starts a background `rclone` loop syncing `http://localhost:8080/webdav/` to `./downloads` every 5 seconds, and brings up both services:

```bash
chmod +x build_and_run.sh
./build_and_run.sh
```

#### Option B: Using Docker Compose Directly
If you use standard Docker Compose:

```bash
docker compose up --build
```

- **Live Code Reloading**: `./mex-puppet/automator/src` is bind-mounted at `/app/src` inside `mexal-automator`. Any edits made on the host are immediately picked up when clicking buttons in the Tkinter GUI.
- **Shared Volume**: Exported files written to `/app/downloaded` are persisted in the `downloaded_files` volume shared between `mexal-automator` and `spark-sql`.

---

### 3. Access the Web Services

Once the containers are running, the following endpoints are available on your host:

| Service | URL / Endpoint | Description |
| :--- | :--- | :--- |
| **mex-puppet Dashboard** | `http://localhost:8080/` | Landing page with links to noVNC and WebDAV directories |
| **noVNC Remote Desktop** | `http://localhost:8080/vnc.html?autoconnect=true` | Interactive browser view of the Fluxbox X11 desktop (`1920x1080`) |
| **WebDAV — Downloaded Files** | `http://localhost:8080/webdav/` | Browse/download exported `.csv` and `.rtf` files (`dav://localhost:8080/webdav/`) |
| **WebDAV — Temp & OCR Debug** | `http://localhost:8080/webdav/tmp/` | Inspect captured `<canvas>` `.png` screenshots and `.csv` OCR hierarchies |
| **Spark SQL Thrift Server** | `localhost:10000` | HiveServer2 JDBC endpoint (`jdbc:hive2://localhost:10000/default`) |
| **Spark Web UI** | `http://localhost:4040/` | Apache Spark monitoring dashboard (active jobs, stages, SQL queries) |
| **Metabase BI** | `http://localhost:3000/` | Visual analytics & SQL workspace auto-connected to Spark SQL (credentials configured via `.env`) |

---

### 4. Launch and Use the Automator GUI

Open the **noVNC Remote Desktop** at `http://localhost:8080/vnc.html?autoconnect=true` and start the Python application either from the Fluxbox desktop menu (*Right-click on desktop -> Terminal*) or from your host terminal:

```bash
# Using docker:
docker compose exec -e DISPLAY=:0 mexal-automator python3 /app/src/main.py

# Or using podman:
podman exec -it -e DISPLAY=:0 mex-puppet_mexal-automator_1 python3 /app/src/main.py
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
   - **Esporta Inventario**: Select a reference date (`Data rif.`) using the calendar widget and click **Esporta Inventario**. Both the raw `.rtf` and converted `.csv` (`inventory_<YYYYMMDD>_<YYYY-MM-DD_HH-MM>.csv`) are saved to `/app/downloaded`.
   - **Articoli**: Click **Articoli** to export `articles_1_anag_<ts>.csv` and `articles_5_prices_<ts>.csv`.
   - **Alias**: Click **Alias** to export `alias_articles_<ts>.csv`.
   - **Fornitori**: Click **Fornitori** to export supplier records.

---

### 5. Query Exported Data with Spark SQL

Every 5 minutes (and immediately on container startup), the `spark-sql` container scans `/app/downloaded` and registers all `.csv` files as SQL tables and views. You can also trigger an immediate refresh at any time:

```bash
docker compose exec spark-sql python3 /opt/spark/scripts/src/main.py
```

Connect using **DBeaver**, **Beeline**, or **PyHive** (`Host: localhost`, `Port: 10000`, `Database: default`, `Auth: NONE`):

```bash
docker compose exec spark-sql /opt/spark/bin/beeline -u jdbc:hive2://localhost:10000/default
```

Example SQL queries:
```sql
SHOW VIEWS;

-- Query the latest inventory snapshot (alias for latest reference_date & export_ts)
SELECT file_name, row_number, reference_date, export_ts, `Codice_articolo`, `Descrizione_articolo`, `Esistenza`, `Prezzo`, `Valore`
FROM inventory
LIMIT 20;

-- Query the unified historical inventory view across all exported snapshots
SELECT file_name, row_number, reference_date, export_ts, `Codice_articolo`, `Descrizione_articolo`, `Esistenza`, `Prezzo`, `Valore`
FROM inventory_all
LIMIT 20;

-- Join latest article master data with latest price lists
SELECT a.`CODICE`, a.`DESCRIZIONE`, p.`PREZZO_1`
FROM articles_1_anag a
JOIN articles_5_prices p ON a.`CODICE` = p.`CODICE`
LIMIT 20;
```
