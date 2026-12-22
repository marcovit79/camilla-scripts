import { Papa, Tabulator } from "./vendor/csv-viewer-bundle.min.js";

const CSV_EXT_PATTERN = /\.(csv|tsv)$/i;

/**
 * Maps a FileBrowser Quantum URL pathname (e.g. /files/files/Downloads/2026-12-21/foo.csv)
 * into a same-origin WebDAV file descriptor, or null if not a CSV/TSV file.
 */
export function parseFileBrowserCsvUrl(pathname) {
  if (!pathname || typeof pathname !== "string") return null;
  const match = /^\/files\/files\/(Downloads|Tmp)\/(.+)$/.exec(pathname);
  if (!match) return null;

  const source = match[1];
  const encodedRelPath = match[2];
  if (!CSV_EXT_PATTERN.test(encodedRelPath)) return null;

  const webdavPrefix = source === "Downloads" ? "/webdav/download/" : "/webdav/tmp/";
  const url = `${webdavPrefix}${encodedRelPath}`;
  let decodedRelPath = encodedRelPath;
  try {
    decodedRelPath = decodeURIComponent(encodedRelPath);
  } catch {
    // keep raw path
  }
  const segments = decodedRelPath.split("/").filter(Boolean);
  const name = segments[segments.length - 1] || decodedRelPath;

  return {
    url,
    name,
    source,
    relPath: decodedRelPath,
    displayPath: `${source}/${decodedRelPath}`,
  };
}

/**
 * Decodes raw CSV bytes as strict UTF-8, falling back to Windows-1252 (cp1252)
 * for legacy Italian Mexal exports.
 */
export function decodeCsvBuffer(buffer) {
  const bytes = new Uint8Array(buffer);
  let encoding = "UTF-8";
  let text;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    encoding = "Windows-1252";
    text = new TextDecoder("windows-1252").decode(bytes);
  }
  // Strip UTF-8 BOM if present
  if (text.charCodeAt(0) === 0xfeff) {
    text = text.slice(1);
  }
  return { text, encoding };
}

/**
 * Parses CSV text using PapaParse with delimiter auto-detection (supporting ;, ,, \t, |)
 * and safe unique column key generation.
 */
export function parseCsvText(text, delimiterMode = "auto") {
  const config = {
    header: false,
    skipEmptyLines: "greedy",
    delimitersToGuess: [";", ",", "\t", "|"],
  };
  if (delimiterMode && delimiterMode !== "auto") {
    config.delimiter = delimiterMode === "tab" ? "\t" : delimiterMode;
  }

  const parsed = Papa.parse(text, config);
  const rawRows = Array.isArray(parsed.data) ? parsed.data : [];
  const detectedDelimiter = parsed.meta?.delimiter || ";";

  if (!rawRows.length) {
    return {
      columns: [],
      rows: [],
      delimiter: detectedDelimiter,
      parseErrors: parsed.errors || [],
    };
  }

  const headerRow = rawRows[0];
  let maxCols = headerRow.length;
  for (let i = 1; i < rawRows.length; i += 1) {
    if (rawRows[i].length > maxCols) {
      maxCols = rawRows[i].length;
    }
  }

  const columns = [];
  for (let c = 0; c < maxCols; c += 1) {
    const rawTitle = String(headerRow[c] ?? "").trim();
    columns.push({
      field: `c${c}`,
      title: rawTitle || `Col ${c + 1}`,
    });
  }

  const rows = new Array(Math.max(0, rawRows.length - 1));
  for (let r = 1; r < rawRows.length; r += 1) {
    const src = rawRows[r];
    const obj = { _rowNum: r };
    for (let c = 0; c < maxCols; c += 1) {
      obj[`c${c}`] = src[c] !== undefined && src[c] !== null ? String(src[c]) : "";
    }
    rows[r - 1] = obj;
  }

  return {
    columns,
    rows,
    delimiter: detectedDelimiter,
    parseErrors: parsed.errors || [],
  };
}

function parseSortableNumber(val) {
  if (typeof val === "number") return Number.isFinite(val) ? val : null;
  const s = String(val ?? "").trim();
  if (!s) return null;
  // Standard number (e.g. 1234.56 or -42)
  if (/^[+-]?\d+(\.\d+)?$/.test(s)) {
    const n = Number(s);
    return Number.isFinite(n) ? n : null;
  }
  // Italian formatted number (e.g. 1.234,56 or -12,50)
  if (/^[+-]?\d{1,3}(\.\d{3})*(,\d+)?$/.test(s) || /^[+-]?\d+,\d+$/.test(s)) {
    const n = Number(s.replace(/\./g, "").replace(",", "."));
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

function smartCsvSorter(a, b) {
  const sa = String(a ?? "").trim();
  const sb = String(b ?? "").trim();
  if (sa === sb) return 0;
  if (!sa) return 1;
  if (!sb) return -1;
  const na = parseSortableNumber(sa);
  const nb = parseSortableNumber(sb);
  if (na !== null && nb !== null) {
    return na - nb;
  }
  return sa.localeCompare(sb, undefined, { numeric: true, sensitivity: "base" });
}

/**
 * Instantiates a Tabulator virtual-DOM table for parsed CSV data.
 */
export function createCsvTabulator(
  container,
  { columns, rows, showHeaderFilters = false, onCellClick, onDataFiltered }
) {
  const tabColumns = [
    {
      title: "#",
      field: "_rowNum",
      width: 62,
      minWidth: 48,
      hozAlign: "right",
      headerSort: true,
      sorter: "number",
      frozen: true,
      resizable: false,
      cssClass: "csv-row-num-cell",
    },
    ...columns.map((col) => ({
      title: col.title,
      field: col.field,
      minWidth: 90,
      widthGrow: 1,
      sorter: smartCsvSorter,
      headerFilter: showHeaderFilters ? "input" : false,
      headerFilterPlaceholder: "Filter...",
      tooltip: true,
      resizable: true,
    })),
  ];

  const table = new Tabulator(container, {
    data: rows,
    columns: tabColumns,
    layout: "fitDataStretch",
    height: "100%",
    renderVertical: "virtual",
    renderHorizontal: "virtual",
    movableColumns: true,
    placeholder: "No matching rows",
    headerFilterLiveFilterDelay: 120,
    columnDefaults: {
      headerSortTristate: true,
    },
  });

  if (onCellClick) {
    table.on("cellClick", (_e, cell) => {
      const def = cell.getColumn().getDefinition();
      onCellClick({
        columnTitle: def.title || def.field,
        rowNum: cell.getRow().getData()._rowNum,
        value: cell.getValue(),
      });
    });
  }

  if (onDataFiltered) {
    table.on("dataFiltered", (_filters, filteredRows) => {
      onDataFiltered(filteredRows.length);
    });
  }

  return table;
}

/**
 * Lists folders and CSV/TSV files inside a WebDAV directory via PROPFIND Depth: 1.
 */
export async function listWebdavDirectory(dirUrl) {
  const normalizedDir = dirUrl.endsWith("/") ? dirUrl : `${dirUrl}/`;
  const res = await fetch(normalizedDir, {
    method: "PROPFIND",
    headers: { Depth: "1" },
    cache: "no-store",
  });
  if (!res.ok && res.status !== 207) {
    throw new Error(`WebDAV listing failed (HTTP ${res.status})`);
  }
  const xmlText = await res.text();
  const xml = new DOMParser().parseFromString(xmlText, "application/xml");
  const responses = [...xml.getElementsByTagNameNS("*", "response")];

  const dirs = [];
  const files = [];

  for (const node of responses) {
    const hrefEl = node.getElementsByTagNameNS("*", "href")[0];
    if (!hrefEl || !hrefEl.textContent) continue;
    const href = hrefEl.textContent.trim();
    if (href === normalizedDir || `${href}/` === normalizedDir) continue;

    const isCollection = node.getElementsByTagNameNS("*", "collection").length > 0;
    const sizeEl = node.getElementsByTagNameNS("*", "getcontentlength")[0];
    const modEl = node.getElementsByTagNameNS("*", "getlastmodified")[0];

    const cleanHref = href.endsWith("/") ? href.slice(0, -1) : href;
    const rawName = cleanHref.split("/").pop() || cleanHref;
    let name = rawName;
    try {
      name = decodeURIComponent(rawName);
    } catch {
      // keep raw
    }

    if (isCollection) {
      dirs.push({
        name,
        href: href.endsWith("/") ? href : `${href}/`,
        isDir: true,
        modified: modEl?.textContent?.trim() || "",
      });
    } else if (CSV_EXT_PATTERN.test(name)) {
      files.push({
        name,
        href,
        isDir: false,
        size: sizeEl ? Number.parseInt(sizeEl.textContent, 10) || 0 : 0,
        modified: modEl?.textContent?.trim() || "",
      });
    }
  }

  // Sort directories descending (newest YYYY-MM-DD folders first), files alphabetically
  dirs.sort((a, b) => b.name.localeCompare(a.name, undefined, { numeric: true }));
  files.sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  return { dirs, files };
}
