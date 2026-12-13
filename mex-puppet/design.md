# mex-puppet Class Design

This document provides the UML class diagram and architectural relationships for the **mex-puppet** (`mex-puppet/src/`) package.

## Class Diagram

```mermaid
classDiagram
    direction TB

    %% ==========================================
    %% Control Plane Layer (main.py & src/control/)
    %% ==========================================
    class CommandRegistry {
        -dict~str, Command~ _commands
        +register(cmd: Command) void
        +validate(name: str, raw_params: dict) tuple
        +list_commands() list~str~
    }

    class CommandQueueManager {
        -MexalPuppet _puppet
        -CommandRegistry _registry
        -WebSocketHub _ws_hub
        +int retryAttempts
        +start() void
        +stop() void
        +enqueue(cmd: str, params: dict) QueuedJob
        +cancel(job_id: str) QueuedJob
        +clear_pending() list~str~
        +snapshot() QueueSnapshot
        +is_worker_alive() bool
    }

    class WebSocketHub {
        +connect(ws) void
        +disconnect(ws) void
        +broadcast(payload: dict) void
        +broadcast_threadsafe(payload: dict) void
    }

    class WebSocketPrompter {
        +emit(level: str, message: str) void
        +recent_logs(limit: int) list~LogEvent~
    }

    CommandQueueManager --> CommandRegistry : validates commands via
    CommandQueueManager --> MexalPuppet : executes sequentially on
    CommandQueueManager --> WebSocketHub : broadcasts queue & job events
    WebSocketPrompter --> WebSocketHub : streams live logs via

    %% ==========================================
    %% Orchestration / Controller Layer
    %% ==========================================
    class MexalPuppet {
        +Logger logger
        +WebDriver driver
        +str base_download_dir
        +str download_dir
        +str dest_folder
        +LoginPage login_page
        +ChooseRolePage choose_role_window
        +MenuBar menu_bar
        +PrintInventoryPage print_inventory_page
        +ExportArticlesArchivePage export_articles_archive_page
        +ExportAliasArchivePage export_alias_archive_page
        +__init__(logger: Logger, base_download_dir: str, download_dir: str)
        +set_download_dir(target_dir: str, create: bool) str
        +set_download_subdir(subdir: str, create: bool) str
        +reset_download_dir(ref_date: datetime, create: bool) str
        +get_download_subdir() str
        +start_firefox() void
        +is_browser_alive() bool
        +reopen_browser_if_needed() bool
        +close() void
        +go_to_login_page() void
        +do_login_and_choose_role() void
        +export_inventario(ref_date: datetime) void
        +export_archivi_articoli() void
        +export_archivi_alias() void
        +export_archivi_fornitori() void
    }

    %% ==========================================
    %% Page Object Models (src/pages/)
    %% ==========================================
    class LoginPage {
        +tuple DOMAIN_INPUT$
        +tuple USERNAME_INPUT$
        +tuple LOGIN_BUTTON$
        +WebDriver driver
        +Logger logger
        +WebDriverWait wait
        +str url
        +__init__(driver: WebDriver, logger: Logger, wait_seconds: int)
        +load() void
        +enter_domain(domain_text: str) void
        +enter_username(username_text: str) void
        +click_login() void
        +fill_form(domain: str, username: str) void
        +get_error_message() str
    }

    class ChooseRolePage {
        +tuple WINDOW_CANVAS_LOCATOR$
        +int APPLICATION_LOADING_MAX_SECONDS$
        +WebDriver driver
        +Logger logger
        +KeyboardInput keyword
        +bool do_hightlight
        +CanvasWrapper canvas_wrapper
        -dict _line_pos
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +wait_page_loading() bool
        +select_role(role_prefix: str) void
        +click_ok() void
    }

    class MenuBar {
        +tuple MENU_CANVAS_LOCATOR$
        +str MENU_LINE_REGEXP$
        +int SUBMENU_LEVELS$
        +list SUBMENU_CANVAS_LOCATORS$
        +WebDriver driver
        +Logger logger
        +KeyboardInput keyword
        +bool do_hightlight
        +CanvasWrapper menu_canvas_wrapper
        +list~CanvasWrapper~ submenu_canvas_wrapper
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +reinit() void
        +select_command(menu: str, submenus: list~str~, case_sensitive: bool) void
        -_select_menu(menu_name: str, case_sensitive: bool) bool
        -_select_submenu(lvl: int, menu_name: str, case_sensitive: bool) bool
        -_hightlight(canvas: CanvasWrapper, pos: dict) void
    }

    class PrintInventoryPage {
        +tuple WINDOW_CANVAS_LOCATOR$
        +int INVENTORY_COMPUTATION_MAX_SECONDS$
        +WebDriver driver
        +Logger logger
        +bool do_hightlight
        +CanvasWrapper canvas_wrapper
        +KeyboardInput keyword
        +DownloadManager downloads
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +export_inventory(type_string: str, dest_file_path: str, ref_date: datetime) void
    }

    class ExportArticlesArchivePage {
        +tuple WINDOW_CANVAS_LOCATOR$
        +int ARCHIVE_COMPUTATION_MAX_SECONDS$
        +WebDriver driver
        +Logger logger
        +bool do_hightlight
        +CanvasWrapper canvas_wrapper
        +KeyboardInput keyword
        +DownloadManager downloads
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +export_archive(anag_archive_dest_file: str, prices_archive_dest_file: str) void
    }

    class ExportAliasArchivePage {
        +tuple WINDOW_CANVAS_LOCATOR$
        +int ARCHIVE_COMPUTATION_MAX_SECONDS$
        +WebDriver driver
        +Logger logger
        +bool do_hightlight
        +CanvasWrapper canvas_wrapper
        +KeyboardInput keyword
        +DownloadManager downloads
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +export_archive(alias_dest_file: str) void
    }

    class ExportFornitoriArchivePage {
        +tuple WINDOW_CANVAS_LOCATOR$
        +int ARCHIVE_COMPUTATION_MAX_SECONDS$
        +WebDriver driver
        +Logger logger
        +bool do_hightlight
        +CanvasWrapper canvas_wrapper
        +KeyboardInput keyword
        +DownloadManager downloads
        +__init__(driver: WebDriver, logger: Logger, hightlight: bool, wait_seconds: int)
        +export_archive(type: str, fornitori_dest_file: str) void
    }

    MexalPuppet --> LoginPage : authenticates via
    MexalPuppet --> ChooseRolePage : selects role via
    MexalPuppet --> MenuBar : navigates menus via
    MexalPuppet --> PrintInventoryPage : exports RTF inventory via
    MexalPuppet --> ExportArticlesArchivePage : exports articles & prices via
    MexalPuppet --> ExportAliasArchivePage : exports aliases via
    MexalPuppet --> ExportFornitoriArchivePage : exports suppliers via
    MexalPuppet ..> RtfInventoryParser : converts RTF to CSV

    %% ==========================================
    %% Core Utilities Layer (src/utils/)
    %% ==========================================
    class CanvasWrapper {
        +WebDriver driver
        +tuple locator
        +Logger logger
        +WebDriverWait wait
        +bool keep
        -str _last_screenshot
        -OcrWrapper _last_ocr
        +__init__(driver: WebDriver, locator: tuple, logger: Logger, wait_seconds: int)
        -__get_screenshot() str
        +init_text_data() bool
        +get_line_position(regex_pattern: str, case_sensitive: bool) dict
        +get_word_position_inside_line(line_regex_pattern: str, word_regexp: str, case_sensitive: bool) dict
        +wait_for_line(wait_time_sec: int, line_regex_pattern: str, case_sensitive: bool) dict
        -_onscreen_hightlight(areas: list~dict~) bool
        +highlight(areas: list~dict~) bool
        +click(coords: dict) bool
    }

    class OcrWrapper {
        +int PAGE_LVL$
        +int BLOCK_LVL$
        +int PARAGRAPH_LVL$
        +int LINE_LVL$
        +int WORD_LVL$
        +str file_path
        +DataFrame text_df
        +DataFrame text_df_enanched
        +__init__(file_path: str)
        -_apply_ocr() void
        +to_csv(file_path: str) void
        +full_text() str
        +__str__() str
        -__find_rows_by_text_and_level(regex_pattern: str, target_level: int, case_sensitive: bool) DataFrame
        -_df_row_to_dict(df: DataFrame, idx: int) dict
        -__find_one_row_by_text_and_level(regex_pattern: str, target_level: int, case_sensitive: bool) dict
        +get_line_position(regex_pattern: str, case_sensitive: bool) dict
        +get_word_position_inside_line(line_regex_pattern: str, word_regexp: str, case_sensitive: bool) dict
        +get_block_position(regex_pattern: str, case_sensitive: bool) dict
    }

    class DownloadManager {
        +Logger logger
        +WebDriver driver
        +str download_dir
        +__init__(logger: Logger, driver: WebDriver, download_dir: str)
        +clean() bool
        -_has_active_downloads() bool
        +list_downloads(full_path: bool) list~str~
        +wait_for_download(expected_files: int, timeout_sec: int, poll_interval: float) list~str~
        +move_last_download(dest_path: str) str
        +mv_download_by_name(download_name: str, dest_path: str) str
        +close_downloads_panel(driver: WebDriver) bool
    }

    class KeyboardInput {
        +WebDriver driver
        +Logger logger
        +__init__(driver: WebDriver, logger: Logger)
        +send_characters(characters: str) bool
        +send_delete(count: int) bool
        +send_backspace(count: int) bool
    }

    class RtfInventoryParser {
        +list~str~ CSV_HEADERS$
        +parse_rtf(rtf_path: str)$ list~list~str~~
        +to_dataframe(rtf_path: str)$ DataFrame
        +convert_to_csv(rtf_path: str, csv_path: str, quote_strings: bool)$ str
    }

    class Logger {
        +Prompter prompter
        +__init__(prompter: Prompter)
        +debug(str: str) void
        +info(str: str) void
        +warn(str: str) void
        +error(str: str) void
        +fatal(str: str) void
    }

    class Prompter {
        +__init__()
        +print(text: str) void
        +prompt(text: str) str
    }

    ChooseRolePage *-- CanvasWrapper
    ChooseRolePage *-- KeyboardInput
    MenuBar *-- "1..*" CanvasWrapper
    MenuBar *-- KeyboardInput
    PrintInventoryPage *-- CanvasWrapper
    PrintInventoryPage *-- KeyboardInput
    PrintInventoryPage *-- DownloadManager
    ExportArticlesArchivePage *-- CanvasWrapper
    ExportArticlesArchivePage *-- KeyboardInput
    ExportArticlesArchivePage *-- DownloadManager
    ExportAliasArchivePage *-- CanvasWrapper
    ExportAliasArchivePage *-- KeyboardInput
    ExportAliasArchivePage *-- DownloadManager
    ExportFornitoriArchivePage *-- CanvasWrapper
    ExportFornitoriArchivePage *-- KeyboardInput
    ExportFornitoriArchivePage *-- DownloadManager

    CanvasWrapper *-- OcrWrapper : instantiates per screenshot
    Logger *-- Prompter : delegates output to
    MexalPuppet --> Logger : logs via
```

---

## Architectural Layers Summary

1. **Control Plane Layer (`main.py`, `src/control/`)**:
   - `main.py` runs FastAPI + Uvicorn (`workers=1`), launches `MexalPuppet` eagerly on `DISPLAY=:0`, exposes `/ws` for WebSocket commands and live logs, and exposes `/api/health`, `/api/queue*`, and `/api/logs` for health and FIFO queue inspection/cancellation/clearing (proxied from `front-end`).
2. **Workflow Orchestrator (`MexalPupet.py`)**:
   - `MexalPuppet` owns the Selenium `webdriver.Firefox` instance and coordinates high-level sequences across Page Objects (`LoginPage`, `ChooseRolePage`, `MenuBar`, and export pages) as well as post-processing (`RtfInventoryParser`).
3. **Page Object Layer (`src/pages/`)**:
   - `LoginPage` interacts with standard HTML DOM inputs on `https://passgo.cloud`.
   - `ChooseRolePage`, `MenuBar`, `PrintInventoryPage`, `ExportArticlesArchivePage`, `ExportAliasArchivePage`, and `ExportFornitoriArchivePage` interact with Mexal's HTML5 `<canvas>` windows (`#viewgroup_view_s:1-el:screen_container`, `#window_0` .. `#window_5`) by composing `CanvasWrapper`, `KeyboardInput`, and `DownloadManager`.
4. **Core Utilities Layer (`src/utils/`)**:
   - `CanvasWrapper` captures `<canvas>` screenshots, delegates OCR analysis to `OcrWrapper`, renders live SVG overlays (`#mex-puppet-highlight-svg`) and OpenCV debug rectangles (`drawing_utils.draw_debug_rectangle`), and executes W3C center-offset mouse clicks.
   - `OcrWrapper` preprocesses screenshots (grayscale, `2x` bicubic resize, Otsu thresholding), runs `pytesseract` (`-l ita --psm 3`), reconstructs hierarchical text (`populate_hierarchy_text`), and performs regex-based coordinate lookups.
   - `DownloadManager` monitors `~/Downloads` for completed transfers and moves exported files to `/app/downloaded`.
   - `RtfInventoryParser` parses `-INVARTM` RTF files into semicolon-delimited UTF-8 CSVs.
