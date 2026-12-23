import {
  createCsvTabulator,
  decodeCsvBuffer,
  parseCsvText,
  parseFileBrowserCsvUrl,
} from "./csv-viewer.js";

const SHELL_ID = "fb-csv-shell";
const HEADER_BTN_ID = "fb-csv-switch-btn";

let activeSession = null;
let rawModeKey = null;

function decodePathSegments(raw) {
  return raw
    .split("/")
    .map((seg) => {
      try {
        return decodeURIComponent(seg);
      } catch {
        return seg;
      }
    })
    .join("/");
}

/**
 * Parses a FileBrowser Quantum file view pathname for any *.csv / *.tsv file.
 * Uses fast WebDAV URLs for Downloads/Tmp (from parseFileBrowserCsvUrl) and falls
 * back to FileBrowser Quantum's /files/api/resources endpoint for other sources.
 */
function parseCsvRoute(pathname) {
  if (!pathname || typeof pathname !== "string") return null;

  const webdavDesc = parseFileBrowserCsvUrl(pathname);
  if (webdavDesc) {
    return {
      ...webdavDesc,
      key: `${webdavDesc.source}::/${webdavDesc.relPath}`,
      apiPath: `/${webdavDesc.relPath}`,
    };
  }

  const match = /^\/files\/files\/([^/]+)\/(.+\.(?:csv|tsv))$/i.exec(pathname);
  if (!match) return null;

  const source = decodePathSegments(match[1]);
  const relPath = decodePathSegments(match[2]).replace(/^\/+/, "");
  if (!source || !relPath) return null;

  const apiPath = `/${relPath}`;
  const segments = relPath.split("/").filter(Boolean);
  const name = segments[segments.length - 1] || relPath;

  return {
    key: `${source}::${apiPath}`,
    url: null,
    name,
    source,
    relPath,
    apiPath,
    displayPath: `${source}/${relPath}`,
  };
}

async function loadCsvFile(desc) {
  if (desc.url) {
    const res = await fetch(desc.url, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const buf = await res.arrayBuffer();
    const { text, encoding } = decodeCsvBuffer(buf);
    return { text, encoding, size: buf.byteLength };
  }

  const params = new URLSearchParams({
    source: desc.source,
    path: desc.apiPath,
    content: "true",
  });
  const res = await fetch(`/files/api/resources?${params.toString()}`, {
    credentials: "same-origin",
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.message || data.detail || `HTTP ${res.status}`);
  }
  const text = typeof data.content === "string" ? data.content : "";
  const size = typeof data.size === "number" ? data.size : new Blob([text]).size;
  return { text, encoding: "UTF-8", size };
}

function removeHeaderSwitchButton() {
  const btn = document.getElementById(HEADER_BTN_ID);
  if (btn) btn.remove();
}

function ensureHeaderSwitchButton(desc) {
  const header = document.querySelector("header.flexbar, header");
  if (!header) return;

  let btn = document.getElementById(HEADER_BTN_ID);
  if (!btn) {
    btn = document.createElement("button");
    btn.id = HEADER_BTN_ID;
    btn.type = "button";
    btn.className = "fb-csv-header-btn";
    btn.textContent = "Table Viewer";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      rawModeKey = null;
      removeHeaderSwitchButton();
      syncCsvViewer();
    });
  }

  btn.title = `Switch ${desc.name} back to CSV Table Viewer`;

  if (!header.contains(btn)) {
    const overflowBtn = header.querySelector(".overflow-menu-button");
    if (overflowBtn) {
      header.insertBefore(btn, overflowBtn);
    } else {
      header.append(btn);
    }
  }
}

class FileBrowserCsvSession {
  constructor(hostRoot, desc) {
    this.hostRoot = hostRoot;
    this.desc = desc;
    this.isPreviewHost = hostRoot.id === "previewer";
    this.disposed = false;
    this.table = null;
    this.rawText = "";
    this.encoding = "";
    this.fileSize = null;
    this.delimiterMode = "auto";
    this.detectedDelimiter = ";";
    this.showHeaderFilters = false;
    this.totalRows = 0;
    this.filteredRows = 0;
    this.totalCols = 0;
    this.selectedCellValue = "";
    this.searchTimer = null;

    this.shell = document.createElement("div");
    this.shell.id = SHELL_ID;
    this.shell.className = "fb-csv-shell";
  }

  async mount() {
    this.shell.innerHTML = `
      <div class="fb-csv-topbar">
        <div class="fb-csv-group">
          <span class="fb-csv-title"></span>
        </div>
        <div class="fb-csv-group">
          <label class="fb-csv-field" title="CSV delimiter">
            <span>Delim</span>
            <select class="fb-csv-select">
              <option value="auto" selected>Auto</option>
              <option value=";">;</option>
              <option value=",">,</option>
              <option value="tab">Tab</option>
              <option value="|">|</option>
            </select>
          </label>
          <input class="fb-csv-search" type="text" placeholder="Search all columns..." autocomplete="off">
          <label class="fb-csv-field" style="cursor:pointer;">
            <input class="fb-csv-colfilters" type="checkbox">
            <span>Col Filters</span>
          </label>
          <button class="fb-csv-btn fb-csv-reload" type="button" title="Reload CSV from server">Reload</button>
          <button class="fb-csv-btn fb-csv-btn-primary fb-csv-export" type="button" disabled>Export CSV</button>
          ${this.isPreviewHost ? "" : '<button class="fb-csv-btn fb-csv-raw" type="button" title="Switch to FileBrowser Quantum built-in Raw Editor">Raw Editor</button>'}
        </div>
      </div>
      <div class="fb-csv-cellbar fb-csv-hidden">
        <span class="fb-csv-cell-ref"></span>
        <span class="fb-csv-cell-val"></span>
        <button class="fb-csv-btn fb-csv-copy" type="button">Copy</button>
      </div>
      <div class="fb-csv-host"></div>
      <div class="fb-csv-statusbar">Loading...</div>
    `;

    this.titleEl = this.shell.querySelector(".fb-csv-title");
    this.delimSelect = this.shell.querySelector(".fb-csv-select");
    this.searchInput = this.shell.querySelector(".fb-csv-search");
    this.colFiltersCb = this.shell.querySelector(".fb-csv-colfilters");
    this.reloadBtn = this.shell.querySelector(".fb-csv-reload");
    this.exportBtn = this.shell.querySelector(".fb-csv-export");
    this.rawBtn = this.shell.querySelector(".fb-csv-raw");
    this.cellBar = this.shell.querySelector(".fb-csv-cellbar");
    this.cellRef = this.shell.querySelector(".fb-csv-cell-ref");
    this.cellVal = this.shell.querySelector(".fb-csv-cell-val");
    this.copyBtn = this.shell.querySelector(".fb-csv-copy");
    this.host = this.shell.querySelector(".fb-csv-host");
    this.statusBar = this.shell.querySelector(".fb-csv-statusbar");

    this.titleEl.textContent = this.desc.displayPath || this.desc.name;
    this.titleEl.title = this.desc.displayPath || this.desc.name;

    this.delimSelect.addEventListener("change", () => {
      this.delimiterMode = this.delimSelect.value;
      if (this.rawText) this._rebuildTable();
    });

    this.colFiltersCb.addEventListener("change", () => {
      this.showHeaderFilters = Boolean(this.colFiltersCb.checked);
      if (this.rawText) this._rebuildTable();
    });

    this.searchInput.addEventListener("input", () => {
      if (this.searchTimer) clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => this._applySearch(), 140);
    });

    this.reloadBtn.addEventListener("click", () => {
      this._load();
    });

    this.exportBtn.addEventListener("click", () => {
      if (!this.table) return;
      const base = (this.desc.name || "export.csv").replace(/\.(csv|tsv)$/i, "");
      this.table.download("csv", `${base}_view.csv`, {
        delimiter: this.detectedDelimiter || ";",
      });
    });

    if (this.rawBtn) {
      this.rawBtn.addEventListener("click", () => {
        const key = this.desc.key;
        const desc = this.desc;
        rawModeKey = key;
        unmountActiveSession();
        ensureHeaderSwitchButton(desc);
        // Trigger resize so FileBrowser's ACE editor recalculates its viewport height
        requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
      });
    }

    this.copyBtn.addEventListener("click", async () => {
      if (!this.selectedCellValue) return;
      try {
        await navigator.clipboard.writeText(this.selectedCellValue);
        this.copyBtn.textContent = "Copied!";
        setTimeout(() => {
          if (!this.disposed) this.copyBtn.textContent = "Copy";
        }, 1200);
      } catch {
        // ignore clipboard errors
      }
    });

    this.hostRoot.classList.add("fb-csv-active");
    this.hostRoot.append(this.shell);

    await this._load();
  }

  _destroyTable() {
    if (this.table) {
      try {
        this.table.destroy();
      } catch {
        // ignore
      }
      this.table = null;
    }
  }

  _updateStatus() {
    const delimLabel =
      this.detectedDelimiter === "\t" ? "TAB" : JSON.stringify(this.detectedDelimiter);
    const sizeKb =
      typeof this.fileSize === "number"
        ? `${(this.fileSize / 1024).toFixed(1)} KB`
        : "";
    const rowText =
      this.filteredRows !== this.totalRows
        ? `${this.filteredRows.toLocaleString()} / ${this.totalRows.toLocaleString()} rows`
        : `${this.totalRows.toLocaleString()} rows`;
    this.statusBar.textContent = [
      rowText,
      `${this.totalCols} cols`,
      `Encoding: ${this.encoding}`,
      `Delimiter: ${delimLabel}`,
      sizeKb,
    ]
      .filter(Boolean)
      .join(" · ");
  }

  _applySearch() {
    if (!this.table) return;
    const q = this.searchInput.value.trim().toLowerCase();
    if (!q) {
      this.table.clearFilter(false);
      return;
    }
    this.table.setFilter((rowData) => {
      for (const [k, v] of Object.entries(rowData)) {
        if (k === "_rowNum") continue;
        if (String(v ?? "").toLowerCase().includes(q)) return true;
      }
      return false;
    });
  }

  _rebuildTable() {
    this._destroyTable();
    const { columns, rows, delimiter } = parseCsvText(this.rawText, this.delimiterMode);
    this.detectedDelimiter = delimiter;
    this.totalRows = rows.length;
    this.filteredRows = rows.length;
    this.totalCols = columns.length;

    this.host.innerHTML = "";
    if (!columns.length) {
      this.host.innerHTML = '<div class="fb-csv-msg">CSV file is empty.</div>';
      this.exportBtn.disabled = true;
      this._updateStatus();
      return;
    }

    const mount = document.createElement("div");
    mount.className = "fb-csv-mount";
    this.host.append(mount);

    this.table = createCsvTabulator(mount, {
      columns,
      rows,
      showHeaderFilters: this.showHeaderFilters,
      onCellClick: ({ columnTitle, rowNum, value }) => {
        const s = value !== undefined && value !== null ? String(value) : "";
        this.selectedCellValue = s;
        this.cellRef.textContent = `R${rowNum} · ${columnTitle}`;
        this.cellVal.textContent = s || "(empty)";
        this.cellVal.title = s;
        this.cellBar.classList.remove("fb-csv-hidden");
      },
      onDataFiltered: (count) => {
        this.filteredRows = count;
        this._updateStatus();
      },
    });

    this.exportBtn.disabled = false;
    if (this.searchInput.value.trim()) {
      this._applySearch();
    }
    this._updateStatus();
  }

  async _load() {
    if (this.disposed) return;
    this.cellBar.classList.add("fb-csv-hidden");
    this.exportBtn.disabled = true;
    this.reloadBtn.disabled = true;
    this._destroyTable();
    this.host.innerHTML = '<div class="fb-csv-msg">Loading CSV...</div>';
    this.statusBar.textContent = `Loading ${this.desc.displayPath || this.desc.name}...`;

    try {
      const { text, encoding, size } = await loadCsvFile(this.desc);
      if (this.disposed) return;
      this.rawText = text;
      this.encoding = encoding;
      this.fileSize = size;
      this._rebuildTable();
    } catch (err) {
      if (this.disposed) return;
      this.host.innerHTML = `<div class="fb-csv-msg fb-csv-err">Failed to load CSV: ${err.message}</div>`;
      this.statusBar.textContent = `Error: ${err.message}`;
    } finally {
      if (!this.disposed) {
        this.reloadBtn.disabled = false;
      }
    }
  }

  dispose() {
    this.disposed = true;
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    this._destroyTable();
    if (this.shell.isConnected) {
      this.shell.remove();
    }
    if (this.hostRoot) {
      this.hostRoot.classList.remove("fb-csv-active");
    }
  }
}

function unmountActiveSession() {
  if (activeSession) {
    activeSession.dispose();
    activeSession = null;
  }
}

function syncCsvViewer() {
  const desc = parseCsvRoute(window.location.pathname);

  if (!desc) {
    unmountActiveSession();
    rawModeKey = null;
    removeHeaderSwitchButton();
    return;
  }

  const hostRoot =
    document.getElementById("editor-root") ||
    document.getElementById("previewer");
  if (!hostRoot) {
    unmountActiveSession();
    removeHeaderSwitchButton();
    return;
  }

  if (rawModeKey === desc.key) {
    unmountActiveSession();
    ensureHeaderSwitchButton(desc);
    return;
  }

  removeHeaderSwitchButton();

  if (
    activeSession &&
    activeSession.desc.key === desc.key &&
    activeSession.hostRoot === hostRoot &&
    activeSession.shell.isConnected
  ) {
    return;
  }

  unmountActiveSession();
  const session = new FileBrowserCsvSession(hostRoot, desc);
  activeSession = session;
  session.mount();
}

// Watch FileBrowser Quantum SPA route & DOM transitions
const observer = new MutationObserver(() => syncCsvViewer());
observer.observe(document.body, {
  childList: true,
  subtree: true,
});

window.addEventListener("popstate", syncCsvViewer);
setInterval(syncCsvViewer, 350);
syncCsvViewer();
