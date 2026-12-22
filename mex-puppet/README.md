# mex-puppet (`mex-puppet/`)

**mex-puppet** is the Python browser automation, Optical Character Recognition (OCR), and FastAPI WebSocket/REST control server for automating data extraction from **Passepartout Mexal / Passgo** (`https://passgo.cloud`). It drives **Firefox ESR** via **Selenium WebDriver** inside a virtual X11 desktop and is controlled from the `front-end` browser Control Panel (`http://localhost:8080/`).

> **Class Diagram & Architecture**: For a complete UML class diagram and layered relationship breakdown, see **[`design.md`](./design.md)**.

---

## Why OCR-Driven Automation?

After the initial HTML login form on `https://passgo.cloud`, the Passepartout Mexal web client renders its entire ERP interface—including menus, modal dialogs, text inputs, dropdowns, and buttons—inside HTML5 `<canvas>` elements (`#viewgroup_view_s:1-el:screen_container`, `#window_0`, `#window_1`, etc.).

Standard DOM locators (XPath/CSS) cannot inspect elements drawn inside a `<canvas>`. **mex-puppet** bridges this gap through a multi-stage pipeline:
1. **Canvas Capture**: Captures a PNG screenshot of the target `<canvas>` element via Selenium (`CanvasWrapper`).
2. **Image Preprocessing**: Converts the screenshot to grayscale, upscales it by `2x` using bicubic interpolation, and applies Otsu binarization (`OcrWrapper`).
3. **Hierarchical OCR**: Runs **Tesseract OCR** (`-l ita --psm 3`) to extract words along with their bounding boxes, then reconstructs full lines, paragraphs, and blocks using `pandas`.
4. **Regex Coordinate Lookup**: Matches UI labels or buttons via regular expressions, rescales coordinates back to `1x` CSS pixel space, and computes center points (`x`, `y`) or relative offsets for adjacent input fields.
5. **Live SVG Overlay & W3C Actions**: Draws red SVG bounding boxes directly over the browser `<canvas>` for visual verification, then dispatches center-relative W3C `ActionChains` mouse clicks and keyboard sequences.

---

## Directory Structure

```text
mex-puppet/
├── README.md                                 # This documentation file
├── Command-Categorization-README.md          # Guide to editing command categories, order, and GUI metadata
├── requirements.txt                          # Python dependencies
├── design.md                                 # UML Mermaid class diagram & architectural layers
└── src/
    ├── main.py                               # Entry point: FastAPI + Uvicorn WS/REST server with eager Firefox startup
    ├── MexalPupet.py                         # Main automation controller (MexalPuppet class)
    ├── control/                              # Command Pattern registry, FIFO queue manager, log bridge & WebSocket hub
    │   ├── models.py                         # Pydantic schemas for jobs, queue snapshots, logs, and health
    │   ├── commands.py                       # Concrete Command wrappers around MexalPuppet methods
    │   ├── script_parser.py                  # Multiline command script parser & validator
    │   ├── queue_manager.py                  # FIFO command queue with single worker thread & cancellation
    │   ├── log_bridge.py                     # Thread-safe WebSocketPrompter + log ring buffer
    │   └── ws_hub.py                         # WebSocket client manager & broadcaster
    ├── cron/                                 # APScheduler service for /app/files/scripts/schedule.yaml & *.cmds files
    │   ├── models.py                         # Pydantic schemas for schedule entries & REST payloads
    │   ├── parser.py                         # Validates at/cron schedule items and builds APScheduler triggers
    │   ├── repository.py                     # Thread-safe atomic YAML persistence & *.cmds file lookup
    │   └── scheduler.py                      # BackgroundScheduler integration with ScriptParser & CommandQueueManager
    ├── test_highlight.py                     # Offline HTML5 <canvas> test harness for OCR & SVG highlighting
    ├── pages/                                # Page Object Models (DOM & Canvas)
    │   ├── LoginPage.py                      # DOM Page Object for https://passgo.cloud authentication
    │   ├── ChooseRolePage.py                 # Canvas Page Object for post-login role selection dialog
    │   ├── MenuBar.py                        # Multi-canvas navigator for top menu bar and cascading submenus
    │   ├── PrintInventoryPage.py             # Canvas Page Object for Warehouse Inventory RTF export
    │   ├── ExportArticlesArchivePage.py      # Canvas Page Object for Articles & Prices CSV export
    │   ├── ExportAliasArchivePage.py         # Canvas Page Object for Article Aliases CSV export
    │   └── ExportFornitoriArchivePage.py     # Canvas Page Object for Suppliers (Fornitori) CSV export
    └── utils/                                # Core OCR, Canvas, Download, and Parsing Utilities
        ├── CanvasWrapper.py                  # Selenium <canvas> screenshot, OCR, SVG highlight & click engine
        ├── OcrWrapper.py                     # OpenCV preprocessing, Tesseract OCR & hierarchy aggregation
        ├── RtfInventoryParser.py             # Converts Mexal -INVARTM RTF exports into semicolon CSVs
        ├── DownloadManager.py                # Monitors ~/Downloads and moves completed files to destination
        ├── KeyboardInput.py                  # Selenium ActionChains keyboard input wrapper
        ├── drawing_utils.py                  # OpenCV bounding-box and center-point debug image annotator
        ├── Logger.py                         # Logging facade (debug, info, warn, error, fatal)
        ├── Prompter.py                       # CLI output and interactive user prompt helper
        └── TmpDirCleaner.py                  # Safe temporary directory cleanup under system TMP_DIR
```

---

## Core Components

### 1. Application Entry Point & Control Plane (`main.py`, `control/`, `MexalPupet.py`)

- **`main.py`**:
  Reads `DOWNLOAD_DIR` (defaults to `/app/files/downloads` in `docker/mex-puppet/Dockerfile`), waits for the X11 display `:0` socket, eagerly launches `MexalPuppet(logger, base_download_dir, startup_date, raise_on_error=True)`, starts the single-worker `CommandQueueManager`, and serves FastAPI + Uvicorn on `0.0.0.0:8000` (internal Docker network only, proxied by `front-end` Nginx):
  - **WebSocket (`/ws`)**: Sends an initial state/queue/log snapshot on connect, accepts JSON `command` frames (validated and queued in FIFO order — including utility/flow-control commands `send_telegram_message` with `{"message": "<text>"}`, never-failing `clear_queue_on_error` with `{"count": <int>}`, and `clear_tmp_dir` to empty `MEX_PUPPET_TMP_DIR` / `/app/files/tmp`), and broadcasts live `log`, `job_event`, `queue_updated`, and `state_updated` events.
  - **REST API (`/api/*`)**: Health, command catalog/metadata, script validation/enqueueing, schedule management (`GET/POST /api/schedules`, `PATCH/DELETE /api/schedules/{id}`, `POST /api/schedules/reload`), and queue inspection/cancellation/clearing (`GET /api/health`, `GET /api/commands`, `GET /api/commands/{command_name}`, `POST /api/script/validate`, `POST /api/script/enqueue`, `GET /api/queue`, `GET /api/queue/{job_id}`, `DELETE /api/queue/{job_id}`, `DELETE /api/queue`, `GET /api/logs`). See [`Command-Categorization-README.md`](./Command-Categorization-README.md) for how to customize command categories and GUI annotations.
- **`MexalPupet.py` (`MexalPuppet`)**:
  Manages the Selenium `webdriver.Firefox` session (with a custom Windows Chrome User-Agent override and `browser.download.alwaysOpenPanel = False`) and coordinates all high-level workflows, writing timestamped outputs to `/app/files/downloads`.

---

### 2. Page Object Models (`src/pages/`)

| Class | Target Element | Workflow Responsibility |
| :--- | :--- | :--- |
| **`LoginPage`** | Standard HTML DOM (`input[name='demetra']`, `input[name='urania']`, `input#login`) | Loads `https://passgo.cloud`, fills Domain and Username, and clicks the submit button when triggered by the user. |
| **`ChooseRolePage`** | `//canvas[@id='viewgroup_view_s:1-el:screen_container']` | Polls up to 120s for `"Livello di gestione temporaneo per questa sessione"`, clicks the role dropdown (offset `+50px` right of the longest instruction line), sends role key `"A"`, and clicks `"Continua"`. |
| **`MenuBar`** | Top bar `//canvas[@id='window_0']` & submenus `//canvas[@id='window_1']` .. `window_5` | Matches the top menu bar (`Azienda Contabilità Magazzino Fiscali Servizi Aiuto...`), clicks a top-level menu word, and traverses up to 5 cascading submenu levels via regex matching. Provides `reinit()` (`click(10, 10)`) to close open menus. |
| **`PrintInventoryPage`** | `//canvas[@id='window_1']` | Automates *Magazzino -> Stampe -> Stampa inventario*: selects the `-INVARTM` layout, sets `Tipo articolo` to `A`, toggles `Includi precancellati`, opens `Opzioni stampa`, sets `Con esistenza` to `T`, types the `dd/mm/yyyy` reference date into `Elabora alla data`, triggers `Stampa`, waits up to 180s for the print output dialog, selects `Word` + `Esegui`, and waits for the `.rtf` download to finish. |
| **`ExportArticlesArchivePage`** | `//canvas[@id='window_1']` | Automates *Servizi -> Trasferimento archivi -> Export CSV -> Export articoli CSV*: sets `Tipo articolo/prestazione` to `A`, navigates to the next page, enables `Articoli/prestazioni precanc`, enters filenames `articolo_1.csv` (anagrafica) and `articolo_5.csv` (listini), clicks `Elabora`, confirms file overwrite dialogs (`Cancella il file`), waits for completion (`Continua`), and moves the 2 downloaded CSVs to `articles_1_anag_<ts>.csv` and `articles_5_prices_<ts>.csv`. |
| **`ExportAliasArchivePage`** | `//canvas[@id='window_1']` | Automates *Servizi -> Trasferimento archivi -> Export CSV -> Export codici alias CSV*: sets physical filename to `alias.csv`, runs `Elabora`, handles optional file overwrite prompt, clicks `Continua`, and moves the downloaded file to `alias_articles_<ts>.csv`. |
| **`ExportFornitoriArchivePage`** | `//canvas[@id='window_1']` | Automates *Servizi -> Trasferimento archivi -> Export CSV -> Export rubrica piano dei conti CSV*: sets `Tipo conto` to `F` (Fornitori), sets physical filename to `fornitori.csv`, runs `Elabora`, confirms overwrite prompts, and moves the downloaded file. *(Note: in `MexalPupet.py` line 145, `fornitori_dest_file` is currently formatted as `alias_articles_<ts>.csv`)*. |

---

### 3. OCR, Canvas & File Utilities (`src/utils/`)

#### `OcrWrapper.py`
Encapsulates OpenCV image preprocessing and `pytesseract` DataFrame querying:
- **Preprocessing (`_apply_ocr`)**:
  Reads the PNG screenshot with `cv2.imread()`, converts BGR to grayscale, scales by `fx=2, fy=2` with `cv2.INTER_CUBIC`, and applies Otsu thresholding (`cv2.THRESH_BINARY + cv2.THRESH_OTSU`).
- **Hierarchy Aggregation (`populate_hierarchy_text`)**:
  Tesseract outputs rows at 5 levels (`1=page`, `2=block`, `3=paragraph`, `4=line`, `5=word`), but only populates the `text` column for level `5` (words). `populate_hierarchy_text()` aggregates word strings upward into lines (space-joined), paragraphs (`\n`-joined), and blocks (`\n\n`-joined).
- **Coordinate Rescaling & Lookup**:
  - `get_line_position(regex_pattern, case_sensitive=True)`: Finds a single matching line (`level == 4`).
  - `get_word_position_inside_line(line_regex_pattern, word_regexp, case_sensitive=True)`: Finds a unique line first, then locates a specific word (`level == 5`) inside that line.
  - `get_block_position(regex_pattern, case_sensitive=True)`: Finds a single matching block (`level == 2`).
  - All returned bounding boxes divide `top`, `left`, `width`, and `height` by `2` to map from the `2x` upscaled image back to `1x` canvas coordinates:
    ```python
    {
      'page': 1, 'block': 2, 'parag': 1, 'line': 1, 'word': 3,
      'top': 412, 'left': 310, 'width': 68, 'height': 18,
      'text': 'Continua',
      'center': {'x': 344, 'y': 421}
    }
    ```

#### `CanvasWrapper.py`
Bridges Selenium `<canvas>` elements with `OcrWrapper`:
- **`init_text_data()`**: Saves a canvas screenshot to `/app/files/tmp/canvas_<random>.png` (configured via `MEX_PUPPET_TMP_DIR`), runs `OcrWrapper`, and exports the OCR hierarchy DataFrame to `/app/files/tmp/canvas_<random>.csv` (`;` separated).
- **`wait_for_line(wait_time_sec, line_regex_pattern)`**: Polls the canvas every 5 seconds until a line matching the regex appears or the timeout expires.
- **`highlight(areas)`**:
  1. Annotates the saved screenshot on disk using `draw_debug_rectangle()` (`utils/drawing_utils.py`).
  2. Injects an absolute-positioned `<svg id="mex-puppet-highlight-svg">` overlay (`pointer-events: none; z-index: 2147483647`) into the live browser DOM directly over the `<canvas>`, drawing red `<rect>` bounding boxes and `<circle>` target points. Passing `[]` clears the overlay.
- **`click(coords)`**: Accepts either an OCR area dict (containing `'center': {'x', 'y'}`) or a point dict (`{'x', 'y'}`). Converts top-left canvas coordinates into center-relative offsets (`coords['x'] - rect['width']/2`, `coords['y'] - rect['height']/2`) required by Selenium 4 W3C `ActionChains.move_to_element_with_offset()`.

#### `RtfInventoryParser.py`
Converts Passepartout Mexal `-INVARTM` RTF inventory files into structured CSVs:
- Reads the exported `.rtf` file using `cp1252` encoding and strips RTF markup via `striprtf.rtf_to_text()`.
- Filters valid 11-column tab-separated article rows and splits any trailing alpha price flag (such as `u` for *Prezzo ultimo*) from the `Prezzo` column into a separate `Flag prezzo` column.
- Preserves all values as explicit strings (`dtype="string"`) so leading zeros in article codes and Italian locale number formatting (`.` thousands separator, `,` decimal separator) are never corrupted by floating-point casting.
- Writes a semicolon-separated (`;`) UTF-8 `.csv` with headers:
  `Codice articolo;Descrizione articolo;Cod. secondario;UM;Inventario;Carico;Scarico;Esistenza;Prezzo;Flag prezzo;Valore`.

#### `DownloadManager.py`
Handles browser file downloads inside `~/Downloads`:
- `clean()`: Empties `~/Downloads` prior to triggering an export so new files can be unambiguously identified.
- `wait_for_download(expected_files=1, timeout_sec=60, poll_interval=1.0)`: Polls until no `.part` temporary files remain and at least `expected_files` non-empty files exist.
- `move_last_download(dest_path)` / `mv_download_by_name(download_name, dest_path)`: Moves completed files from `~/Downloads` into `/app/files/downloads` with timestamped filenames.

---

## Dependencies

### Python Packages (`mex-puppet/requirements.txt`)
| Package | Version | Purpose |
| :--- | :--- | :--- |
| `selenium` | `4.51.0` | Firefox WebDriver automation & W3C ActionChains |
| `opencv-python-headless` | `5.0.0.93` | Canvas screenshot preprocessing & debug rectangle drawing |
| `numpy` | `2.5.4` | Array operations for OpenCV and Pandas |
| `pytesseract` | `0.3.13` | Python wrapper for Tesseract OCR (`image_to_data`) |
| `pandas` | `3.1.0` | OCR hierarchy aggregation and CSV serialization |
| `striprtf` | `0.0.35` | Extracting plain text tables from Mexal `.rtf` inventory exports |
| `fastapi` | `>=0.115,<1.0` | WebSocket command server and health/queue REST API |
| `uvicorn[standard]` | `>=0.32,<1.0` | ASGI server (runs with `workers=1`) |

### System Packages (Installed in `docker/mex-puppet/Dockerfile`)
- `firefox-esr` & latest `geckodriver`
- `tesseract-ocr` & `tesseract-ocr-ita` (Italian language pack)

---

## Running & Testing

### Launching the Control Server
Started automatically via `supervisord` (`[program:mex-puppet-api]`). To launch manually inside the `mex-puppet` container:

```bash
export DISPLAY=:0
python3 /app/src/main.py
```

### Running the Offline Canvas & Highlight Test (`test_highlight.py`)
`src/test_highlight.py` creates a local HTML page (`file:///tmp/mex-puppet/test_canvas_9u30k3ne.html`) that renders a saved screenshot (`/tmp/mex-puppet/canvas_9u30k3ne.png`) onto an HTML5 `<canvas>` with an active clipping region, allowing you to test OCR regexes, SVG overlays, and click coordinates offline without logging into Mexal:

```bash
export DISPLAY=:0
python3 /app/src/test_highlight.py
```

### Converting an RTF Inventory File Standalone
You can invoke `RtfInventoryParser` directly from Python to convert any `.rtf` inventory file:

```python
from utils.RtfInventoryParser import RtfInventoryParser

csv_path = RtfInventoryParser.convert_to_csv("/app/downloaded/inventory_20260801_2026-11-06_22-31.rtf")
print("Generated CSV:", csv_path)
```
