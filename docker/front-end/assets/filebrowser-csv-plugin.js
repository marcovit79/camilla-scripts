import {
  createCsvTabulator,
  decodeCsvBuffer,
  parseCsvText,
  parseFileBrowserCsvUrl,
} from "./csv-viewer.js";

const BTN_ID = "fb-csv-view-as-table-btn";
const OVERLAY_ID = "fb-csv-table-overlay";

let activeCsv = null;
let overlayState = null;

function resolveSelectedCsvFromDom() {
  // 1. Check current route (opened CSV file)
  const fromPath = parseFileBrowserCsvUrl(window.location.pathname);
  if (fromPath) return fromPath;

  // 2. Check selected listing item in folder view (single-click selection)
  const selected = document.querySelector(
    '.listing-item[aria-selected="true"], a.listing-item.active'
  );
  if (selected) {
    const href =
      selected.getAttribute("href") ||
      selected.querySelector("a[href]")?.getAttribute("href") ||
      "";
    if (href) {
      try {
        const u = new URL(href, window.location.origin);
        const fromSel = parseFileBrowserCsvUrl(u.pathname);
        if (fromSel) return fromSel;
      } catch {
        // ignore invalid href
      }
    }
    // Fallback: build path from current folder pathname + selected item name
    const nameEl = selected.querySelector(".name") || selected;
    const itemName = (nameEl.textContent || "").trim();
    if (/\.(csv|tsv)$/i.test(itemName)) {
      const base = window.location.pathname.replace(/\/+$/, "");
      const candidate = `${base}/${encodeURIComponent(itemName)}`;
      const fromFolder = parseFileBrowserCsvUrl(candidate);
      if (fromFolder) return fromFolder;
    }
  }

  return null;
}

function ensureOverlay() {
  if (overlayState) return overlayState;

  const overlay = document.createElement("div");
  overlay.id = OVERLAY_ID;
  overlay.className = "fb-csv-overlay fb-csv-hidden";
  overlay.innerHTML = `
    <div class="fb-csv-topbar">
      <div class="fb-csv-group">
        <span class="fb-csv-title">CSV Table Viewer</span>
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
        <button class="fb-csv-btn fb-csv-btn-primary fb-csv-export" type="button" disabled>Export CSV</button>
        <button class="fb-csv-btn fb-csv-btn-danger fb-csv-close" type="button">Close (Esc)</button>
      </div>
    </div>
    <div class="fb-csv-cellbar fb-csv-hidden">
      <span class="fb-csv-cell-ref"></span>
      <span class="fb-csv-cell-val"></span>
      <button class="fb-csv-btn fb-csv-copy" type="button">Copy</button>
    </div>
    <div class="fb-csv-host"></div>
    <div class="fb-csv-statusbar">Ready</div>
  `;
  document.body.append(overlay);

  const state = {
    overlay,
    titleEl: overlay.querySelector(".fb-csv-title"),
    delimSelect: overlay.querySelector(".fb-csv-select"),
    searchInput: overlay.querySelector(".fb-csv-search"),
    colFiltersCb: overlay.querySelector(".fb-csv-colfilters"),
    exportBtn: overlay.querySelector(".fb-csv-export"),
    closeBtn: overlay.querySelector(".fb-csv-close"),
    cellBar: overlay.querySelector(".fb-csv-cellbar"),
    cellRef: overlay.querySelector(".fb-csv-cell-ref"),
    cellVal: overlay.querySelector(".fb-csv-cell-val"),
    copyBtn: overlay.querySelector(".fb-csv-copy"),
    host: overlay.querySelector(".fb-csv-host"),
    statusBar: overlay.querySelector(".fb-csv-statusbar"),
    table: null,
    rawText: "",
    encoding: "",
    delimiterMode: "auto",
    detectedDelimiter: ";",
    showHeaderFilters: false,
    fileDesc: null,
    totalRows: 0,
    filteredRows: 0,
    totalCols: 0,
    selectedCellValue: "",
  };

  const destroyTable = () => {
    if (state.table) {
      try {
        state.table.destroy();
      } catch {
        // ignore
      }
      state.table = null;
    }
  };

  const updateStatus = () => {
    if (!state.fileDesc) return;
    const delimLabel =
      state.detectedDelimiter === "\t" ? "TAB" : JSON.stringify(state.detectedDelimiter);
    const sizeKb =
      typeof state.fileDesc.size === "number"
        ? `${(state.fileDesc.size / 1024).toFixed(1)} KB`
        : "";
    const rowText =
      state.filteredRows !== state.totalRows
        ? `${state.filteredRows.toLocaleString()} / ${state.totalRows.toLocaleString()} rows`
        : `${state.totalRows.toLocaleString()} rows`;
    state.statusBar.textContent = [
      rowText,
      `${state.totalCols} cols`,
      `Encoding: ${state.encoding}`,
      `Delimiter: ${delimLabel}`,
      sizeKb,
    ]
      .filter(Boolean)
      .join(" · ");
  };

  const applySearch = () => {
    if (!state.table) return;
    const q = state.searchInput.value.trim().toLowerCase();
    if (!q) {
      state.table.clearFilter(false);
      return;
    }
    state.table.setFilter((rowData) => {
      for (const [k, v] of Object.entries(rowData)) {
        if (k === "_rowNum") continue;
        if (String(v ?? "").toLowerCase().includes(q)) return true;
      }
      return false;
    });
  };

  const rebuildTable = () => {
    destroyTable();
    const { columns, rows, delimiter } = parseCsvText(state.rawText, state.delimiterMode);
    state.detectedDelimiter = delimiter;
    state.totalRows = rows.length;
    state.filteredRows = rows.length;
    state.totalCols = columns.length;

    state.host.innerHTML = "";
    if (!columns.length) {
      state.host.innerHTML = '<div class="fb-csv-msg">CSV file is empty.</div>';
      state.exportBtn.disabled = true;
      updateStatus();
      return;
    }

    const mount = document.createElement("div");
    mount.className = "fb-csv-mount";
    state.host.append(mount);

    state.table = createCsvTabulator(mount, {
      columns,
      rows,
      showHeaderFilters: state.showHeaderFilters,
      onCellClick: ({ columnTitle, rowNum, value }) => {
        const s = value !== undefined && value !== null ? String(value) : "";
        state.selectedCellValue = s;
        state.cellRef.textContent = `R${rowNum} · ${columnTitle}`;
        state.cellVal.textContent = s || "(empty)";
        state.cellVal.title = s;
        state.cellBar.classList.remove("fb-csv-hidden");
      },
      onDataFiltered: (count) => {
        state.filteredRows = count;
        updateStatus();
      },
    });

    state.exportBtn.disabled = false;
    if (state.searchInput.value.trim()) {
      applySearch();
    }
    updateStatus();
  };

  const closeOverlay = () => {
    destroyTable();
    state.overlay.classList.add("fb-csv-hidden");
  };

  state.closeOverlay = closeOverlay;
  state.openFile = async (fileDesc) => {
    state.fileDesc = fileDesc;
    state.titleEl.textContent = fileDesc.displayPath || fileDesc.name;
    state.titleEl.title = fileDesc.displayPath || fileDesc.name;
    state.cellBar.classList.add("fb-csv-hidden");
    state.searchInput.value = "";
    state.exportBtn.disabled = true;
    destroyTable();
    state.host.innerHTML = '<div class="fb-csv-msg">Loading CSV...</div>';
    state.statusBar.textContent = `Loading ${fileDesc.displayPath || fileDesc.name}...`;
    state.overlay.classList.remove("fb-csv-hidden");

    try {
      const res = await fetch(fileDesc.url, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const buf = await res.arrayBuffer();
      const { text, encoding } = decodeCsvBuffer(buf);
      state.rawText = text;
      state.encoding = encoding;
      state.fileDesc = { ...fileDesc, size: buf.byteLength };
      rebuildTable();
    } catch (err) {
      state.host.innerHTML = `<div class="fb-csv-msg fb-csv-err">Failed to load CSV: ${err.message}</div>`;
      state.statusBar.textContent = `Error: ${err.message}`;
    }
  };

  state.delimSelect.addEventListener("change", () => {
    state.delimiterMode = state.delimSelect.value;
    if (state.rawText) rebuildTable();
  });

  state.colFiltersCb.addEventListener("change", () => {
    state.showHeaderFilters = Boolean(state.colFiltersCb.checked);
    if (state.rawText) rebuildTable();
  });

  let timer = null;
  state.searchInput.addEventListener("input", () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(applySearch, 140);
  });

  state.exportBtn.addEventListener("click", () => {
    if (!state.table) return;
    const base = (state.fileDesc?.name || "export.csv").replace(/\.csv$/i, "");
    state.table.download("csv", `${base}_view.csv`, {
      delimiter: state.detectedDelimiter || ";",
    });
  });

  state.copyBtn.addEventListener("click", async () => {
    if (!state.selectedCellValue) return;
    try {
      await navigator.clipboard.writeText(state.selectedCellValue);
      state.copyBtn.textContent = "Copied!";
      setTimeout(() => {
        state.copyBtn.textContent = "Copy";
      }, 1200);
    } catch {
      // ignore clipboard errors
    }
  });

  state.closeBtn.addEventListener("click", closeOverlay);

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !state.overlay.classList.contains("fb-csv-hidden")) {
      e.preventDefault();
      e.stopPropagation();
      closeOverlay();
    }
  });

  overlayState = state;
  return state;
}

function syncToolbarButton() {
  const csvDesc = resolveSelectedCsvFromDom();
  activeCsv = csvDesc;

  const existingBtn = document.getElementById(BTN_ID);
  if (!csvDesc) {
    if (existingBtn) existingBtn.remove();
    return;
  }

  const header = document.querySelector("header.flexbar, header");
  if (!header) return;

  let btn = existingBtn;
  if (!btn) {
    btn = document.createElement("button");
    btn.id = BTN_ID;
    btn.type = "button";
    btn.className = "fb-csv-table-btn";
    btn.textContent = "View as Table";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!activeCsv) return;
      ensureOverlay().openFile(activeCsv);
    });
  }

  btn.title = `Open ${csvDesc.name} in spreadsheet table viewer`;

  if (!header.contains(btn)) {
    const overflowBtn = header.querySelector(".overflow-menu-button");
    if (overflowBtn) {
      header.insertBefore(btn, overflowBtn);
    } else {
      header.append(btn);
    }
  }
}

// Watch Vue SPA route changes and DOM selection updates inside FileBrowser Quantum
const observer = new MutationObserver(() => syncToolbarButton());
observer.observe(document.body, {
  childList: true,
  subtree: true,
  attributes: true,
  attributeFilter: ["aria-selected", "class"],
});

window.addEventListener("popstate", syncToolbarButton);
setInterval(syncToolbarButton, 400);
syncToolbarButton();
