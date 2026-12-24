import { ControlStore } from "./store.js";
import {
  CommandsPanel,
  FileBrowserPanel,
  LogsPanel,
  NoVncPanel,
  PANEL_DEFINITIONS,
  QueuePanel,
  SchedulerPanel,
  ScriptPanel,
  WorkspaceWatermark,
} from "./panels.js";

const LAYOUT_STORAGE_KEY = "mex_puppet_dockview_layout_v1";
const CUSTOM_PRESETS_STORAGE_KEY = "mex_puppet_custom_presets_v1";
const SELECTED_PRESET_STORAGE_KEY = "mex_puppet_selected_preset_v1";
const EMBEDDED_PRESETS_URL = "/assets/embedded_preset.json";
const SAVE_DEBOUNCE_MS = 180;
const VALID_PLACEMENT_MODES = new Set([
  "right",
  "below",
  "within",
  "left",
  "above",
  "floating",
  "edge-left",
  "edge-right",
  "edge-bottom",
]);

function resolveDefaultPlacementMode() {
  const configured = window.__FRONTEND_CONFIG__?.newPanelsPlacementMode;
  if (typeof configured === "string" && VALID_PLACEMENT_MODES.has(configured)) {
    return configured;
  }
  return "right";
}

const DEFAULT_PLACEMENT_MODE = resolveDefaultPlacementMode();

const dockviewModule = window["dockview-core"];
if (!dockviewModule || typeof dockviewModule.createDockview !== "function") {
  throw new Error("dockview-core failed to load.");
}

const { createDockview, themeCatppuccinMochaSpaced } = dockviewModule;

const dockviewRoot = document.getElementById("dockview-root");
const wsBadge = document.getElementById("ws-badge");
const healthBadge = document.getElementById("health-badge");
const duckdbLink = document.getElementById("duckdb-link");
const dashLink = document.getElementById("dash-link");
const otherTabsDropdown = document.getElementById("other-tabs-dropdown");
const otherTabsDropdownBtn = document.getElementById("other-tabs-dropdown-btn");
const otherTabsDropdownMenu = document.getElementById("other-tabs-dropdown-menu");
const panelsDropdown = document.getElementById("panels-dropdown");
const panelsDropdownBtn = document.getElementById("panels-dropdown-btn");
const panelsDropdownMenu = document.getElementById("panels-dropdown-menu");
const presetCombobox = document.getElementById("preset-combobox");
const presetNameInput = document.getElementById("preset-name-input");
const presetDropdownBtn = document.getElementById("preset-dropdown-btn");
const presetDropdownMenu = document.getElementById("preset-dropdown-menu");
const savePresetBtn = document.getElementById("save-preset-btn");
const resetLayoutBtn = document.getElementById("reset-layout-btn");
const toastContainer = document.getElementById("toast-container");
const panelToggleButtons = [...document.querySelectorAll(".panel-toggle-btn")];

// Conditional, port-aware DuckDB & Dash links (shown only when COMPOSE_PROFILES includes "analytic")
const ANALYTIC_ENABLED = Boolean(window.__FRONTEND_CONFIG__?.analyticEnabled);
if (ANALYTIC_ENABLED) {
  const currentPort = window.location.port ? `:${window.location.port}` : "";
  if (duckdbLink) {
    duckdbLink.href = `${window.location.protocol}//duckdb.localhost${currentPort}/`;
    duckdbLink.classList.remove("hidden");
  }
  if (dashLink) {
    dashLink.href = `${window.location.protocol}//dash.localhost${currentPort}/?api=http`;
    dashLink.classList.remove("hidden");
  }
} else {
  duckdbLink?.remove();
  dashLink?.remove();
}

const store = new ControlStore();

// Toast notifications (floating so layout height never shifts)
function showToast(message, isError = false) {
  const el = document.createElement("div");
  el.className = `toast ${isError ? "toast-err" : "toast-ok"}`;
  el.textContent = message;
  toastContainer.append(el);
  while (toastContainer.children.length > 4) {
    toastContainer.removeChild(toastContainer.firstChild);
  }
  setTimeout(() => {
    el.classList.add("toast-fade");
    setTimeout(() => el.remove(), 220);
  }, 4500);
}

store.subscribe("ws", (wsStatus) => {
  wsBadge.textContent = wsStatus.label;
  wsBadge.className = `pill ${wsStatus.cssClass}`;
});

store.subscribe("health", (health) => {
  healthBadge.textContent = health.label;
  healthBadge.className = `pill ${health.cssClass}`;
});

store.subscribe("feedback", ({ message, isError }) => {
  showToast(message, isError);
});

let api = null;
let isRestoringLayout = false;
let saveTimer = null;

function persistLayoutNow() {
  if (!api || isRestoringLayout) return;
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
  }
  try {
    const serialized = api.toJSON();
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(serialized));
  } catch (err) {
    console.warn("Failed to save dockview layout to localStorage:", err);
  }
}

function schedulePersistLayout() {
  if (!api || isRestoringLayout) return;
  if (saveTimer) {
    clearTimeout(saveTimer);
  }
  saveTimer = setTimeout(persistLayoutNow, SAVE_DEBOUNCE_MS);
}

function isValidSerializedLayout(data) {
  if (!data || typeof data !== "object") return false;
  if (!data.grid || typeof data.grid !== "object") return false;
  if (!data.panels || typeof data.panels !== "object") return false;
  for (const panelState of Object.values(data.panels)) {
    if (!panelState || typeof panelState !== "object") return false;
    const comp = panelState.contentComponent;
    if (typeof comp !== "string" || !PANEL_DEFINITIONS[comp]) {
      return false;
    }
  }
  return true;
}

const EDGE_DEFAULTS = {
  left: { id: "edge-left", initialSize: 380, minimumSize: 220 },
  right: { id: "edge-right", initialSize: 380, minimumSize: 220 },
  bottom: { id: "edge-bottom", initialSize: 260, minimumSize: 150 },
};

function ensureEdgeGroup(position, { collapsed = true } = {}) {
  const existing = api.getEdgeGroup(position);
  if (existing) {
    return existing;
  }
  const cfg = EDGE_DEFAULTS[position] || EDGE_DEFAULTS.left;
  return api.addEdgeGroup(position, {
    id: cfg.id,
    initialSize: cfg.initialSize,
    minimumSize: cfg.minimumSize,
    collapsed,
    autoHide: true,
    autoReveal: true,
  });
}

function dockPanelToEdge(panel, position, { collapse = true } = {}) {
  if (!panel || !api) return;
  const edgeApi = ensureEdgeGroup(position, { collapsed: collapse });
  const edgeGroup = api.getGroup(edgeApi.id);
  if (!edgeGroup) return;
  if (panel.group !== edgeGroup) {
    panel.api.moveTo({ group: edgeGroup });
  }
  if (collapse) {
    edgeApi.collapse();
  }
  syncToolbarState();
  schedulePersistLayout();
}

function addOrFocusPanel(panelKey, explicitMode = null) {
  const def = PANEL_DEFINITIONS[panelKey];
  if (!def || !api) return null;

  const existing = api.getPanel(def.id);
  if (existing) {
    existing.api.setActive();
    existing.focus();
    return existing;
  }

  const mode = explicitMode || DEFAULT_PLACEMENT_MODE;
  const options = {
    id: def.id,
    component: def.component,
    title: def.title,
  };

  if (mode.startsWith("edge-")) {
    const edgePos = mode.slice("edge-".length);
    const edgeApi = ensureEdgeGroup(edgePos, { collapsed: true });
    options.position = {
      referenceGroup: edgeApi.id,
      direction: "within",
    };
    const panel = api.addPanel(options);
    edgeApi.collapse();
    return panel;
  }

  if (mode === "floating") {
    const width = Math.max(420, Math.min(720, Math.round(api.width * 0.5)));
    const height = Math.max(320, Math.min(540, Math.round(api.height * 0.6)));
    options.floating = {
      width,
      height,
      x: Math.max(24, Math.round((api.width - width) / 2)),
      y: Math.max(24, Math.round((api.height - height) / 2)),
    };
  } else if (api.groups.length > 0) {
    const refGroup = api.activeGroup || api.groups[0];
    options.position = {
      referenceGroup: refGroup,
      direction: mode,
    };
  }

  return api.addPanel(options);
}

function applyDefaultLayout(persist = true) {
  if (!api) return;
  isRestoringLayout = true;
  try {
    api.clear();
    const { commands, queue, logs, novnc } = PANEL_DEFINITIONS;

    // Default Workspace: top 3-column split (Commands | Queue | noVNC), bottom full-width Logs
    const cmdPanel = api.addPanel({
      id: commands.id,
      component: commands.component,
      title: commands.title,
    });
    const logsPanel = api.addPanel({
      id: logs.id,
      component: logs.component,
      title: logs.title,
      position: { referencePanel: cmdPanel, direction: "below" },
    });
    const queuePanel = api.addPanel({
      id: queue.id,
      component: queue.component,
      title: queue.title,
      position: { referencePanel: cmdPanel, direction: "right" },
    });
    const vncPanel = api.addPanel({
      id: novnc.id,
      component: novnc.component,
      title: novnc.title,
      position: { referencePanel: queuePanel, direction: "right" },
    });
    if (api.height > 0) {
      logsPanel.group.api.setSize({ height: Math.max(190, Math.round(api.height * 0.27)) });
    }
    if (api.width > 0) {
      cmdPanel.group.api.setSize({ width: Math.round(api.width * 0.33) });
      queuePanel.group.api.setSize({ width: Math.round(api.width * 0.30) });
      vncPanel.group.api.setSize({ width: Math.round(api.width * 0.37) });
    }
    cmdPanel.api.setActive();
  } finally {
    isRestoringLayout = false;
  }

  syncToolbarState();
  if (persist) {
    persistLayoutNow();
  }
}

function loadCustomPresets() {
  try {
    const raw = localStorage.getItem(CUSTOM_PRESETS_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    const valid = {};
    for (const [name, layout] of Object.entries(parsed)) {
      const trimmed = name.trim();
      if (trimmed && isValidSerializedLayout(layout)) {
        valid[trimmed] = layout;
      }
    }
    return valid;
  } catch (err) {
    console.warn("Failed to load custom layout presets from localStorage:", err);
    return {};
  }
}

function saveCustomPresets(presets) {
  try {
    localStorage.setItem(CUSTOM_PRESETS_STORAGE_KEY, JSON.stringify(presets));
  } catch (err) {
    console.warn("Failed to save custom layout presets to localStorage:", err);
    showToast("Failed to save preset to browser storage.", true);
  }
}

function loadSelectedPresetName() {
  try {
    const raw = localStorage.getItem(SELECTED_PRESET_STORAGE_KEY);
    return typeof raw === "string" ? raw.trim() : "";
  } catch {
    return "";
  }
}

function saveSelectedPresetName(name) {
  try {
    const trimmed = typeof name === "string" ? name.trim() : "";
    if (trimmed) {
      localStorage.setItem(SELECTED_PRESET_STORAGE_KEY, trimmed);
    } else {
      localStorage.removeItem(SELECTED_PRESET_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

function clearSelectedPreset() {
  saveSelectedPresetName("");
  presetNameInput.value = "";
  syncPresetSaveButton();
}

let customPresets = loadCustomPresets();
let embeddedDefaultPresetName = "";
let presetMenuOpen = false;

async function loadAndMergeEmbeddedPresets() {
  try {
    const res = await fetch(EMBEDDED_PRESETS_URL, { cache: "no-store" });
    if (!res.ok) {
      console.warn(`Failed to fetch embedded presets (${res.status}).`);
      return;
    }
    const data = await res.json();
    if (!data || typeof data !== "object" || Array.isArray(data)) return;

    const rawPresets =
      data.presets && typeof data.presets === "object" && !Array.isArray(data.presets)
        ? data.presets
        : {};

    let injected = false;
    for (const [name, layout] of Object.entries(rawPresets)) {
      const trimmed = String(name || "").trim();
      if (!trimmed) continue;
      if (Object.prototype.hasOwnProperty.call(customPresets, trimmed)) continue;
      if (!isValidSerializedLayout(layout)) {
        console.warn(`Skipping invalid embedded preset "${trimmed}".`);
        continue;
      }
      customPresets[trimmed] = layout;
      injected = true;
    }

    if (injected) {
      saveCustomPresets(customPresets);
    }

    const defaultCandidate =
      typeof data.default_preset === "string" ? data.default_preset.trim() : "";
    if (
      defaultCandidate &&
      Object.prototype.hasOwnProperty.call(customPresets, defaultCandidate)
    ) {
      embeddedDefaultPresetName = defaultCandidate;
    }
  } catch (err) {
    console.warn("Failed to load embedded layout presets:", err);
  }
}

function getSortedPresetNames() {
  return Object.keys(customPresets).sort((a, b) =>
    a.localeCompare(b, undefined, { sensitivity: "base" })
  );
}

function syncPresetSaveButton() {
  const name = presetNameInput.value.trim();
  if (!name) {
    savePresetBtn.textContent = "Save";
    savePresetBtn.disabled = true;
    savePresetBtn.classList.remove("tool-btn-create");
    savePresetBtn.title = "Enter a preset name to create or save";
    resetLayoutBtn.title = "Clear all panels (no preset selected)";
    return;
  }

  const exists = Object.prototype.hasOwnProperty.call(customPresets, name);
  savePresetBtn.disabled = false;
  if (exists) {
    savePresetBtn.textContent = "Save";
    savePresetBtn.classList.remove("tool-btn-create");
    savePresetBtn.title = `Overwrite preset "${name}" with current layout`;
    resetLayoutBtn.title = `Reload preset "${name}"`;
  } else {
    savePresetBtn.textContent = "Create";
    savePresetBtn.classList.add("tool-btn-create");
    savePresetBtn.title = `Create new preset "${name}" from current layout`;
    resetLayoutBtn.title = "Clear all panels (no existing preset selected)";
  }
}

function closePresetMenu() {
  presetMenuOpen = false;
  presetDropdownMenu.classList.add("hidden");
  presetNameInput.setAttribute("aria-expanded", "false");
  presetDropdownBtn.setAttribute("aria-expanded", "false");
}

function renderPresetMenu({ filterText = "" } = {}) {
  presetDropdownMenu.innerHTML = "";
  const allNames = getSortedPresetNames();
  const needle = filterText.trim().toLowerCase();
  const currentValue = presetNameInput.value.trim();
  const names = needle
    ? allNames.filter((n) => n.toLowerCase().includes(needle))
    : allNames;

  if (!names.length) {
    const empty = document.createElement("div");
    empty.className = "preset-menu-empty";
    empty.textContent = allNames.length ? "No matching presets" : "No saved presets yet";
    presetDropdownMenu.append(empty);
    return;
  }

  for (const name of names) {
    const row = document.createElement("div");
    row.className = `preset-menu-item${name === currentValue ? " is-selected" : ""}`;
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", name === currentValue ? "true" : "false");

    const loadBtn = document.createElement("button");
    loadBtn.type = "button";
    loadBtn.className = "preset-menu-load";
    loadBtn.textContent = name;
    loadBtn.title = `Load preset "${name}"`;
    loadBtn.addEventListener("click", () => {
      applyCustomPreset(name);
      closePresetMenu();
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "preset-menu-delete";
    delBtn.innerHTML = "&times;";
    delBtn.title = `Delete preset "${name}"`;
    delBtn.setAttribute("aria-label", `Delete preset ${name}`);
    delBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      deleteCustomPreset(name);
    });

    row.append(loadBtn, delBtn);
    presetDropdownMenu.append(row);
  }
}

function openPresetMenu({ filterText = "" } = {}) {
  closePanelsMenu();
  closeOtherTabsMenu();
  closeActiveGroupMenu();
  renderPresetMenu({ filterText });
  presetMenuOpen = true;
  presetDropdownMenu.classList.remove("hidden");
  presetNameInput.setAttribute("aria-expanded", "true");
  presetDropdownBtn.setAttribute("aria-expanded", "true");
}

let panelsMenuOpen = false;
let otherTabsMenuOpen = false;

function closePanelsMenu() {
  if (!panelsMenuOpen) return;
  panelsMenuOpen = false;
  panelsDropdownMenu.classList.add("hidden");
  panelsDropdownBtn.setAttribute("aria-expanded", "false");
}

function openPanelsMenu() {
  closePresetMenu();
  closeOtherTabsMenu();
  closeActiveGroupMenu();
  panelsMenuOpen = true;
  panelsDropdownMenu.classList.remove("hidden");
  panelsDropdownBtn.setAttribute("aria-expanded", "true");
}

function closeOtherTabsMenu() {
  if (!otherTabsMenuOpen) return;
  otherTabsMenuOpen = false;
  otherTabsDropdownMenu.classList.add("hidden");
  otherTabsDropdownBtn.setAttribute("aria-expanded", "false");
}

function openOtherTabsMenu() {
  closePresetMenu();
  closePanelsMenu();
  closeActiveGroupMenu();
  otherTabsMenuOpen = true;
  otherTabsDropdownMenu.classList.remove("hidden");
  otherTabsDropdownBtn.setAttribute("aria-expanded", "true");
}

function applyCustomPreset(name, { silent = false } = {}) {
  if (!api) return false;
  const layout = customPresets[name];
  if (!isValidSerializedLayout(layout)) {
    if (!silent) {
      showToast(`Preset "${name}" is no longer compatible with current panels.`, true);
    }
    return false;
  }

  isRestoringLayout = true;
  try {
    api.fromJSON(layout);
  } catch (err) {
    console.warn(`Failed to apply preset "${name}":`, err);
    if (!silent) {
      showToast(`Failed to load preset "${name}".`, true);
    }
    return false;
  } finally {
    isRestoringLayout = false;
  }

  presetNameInput.value = name;
  saveSelectedPresetName(name);
  syncPresetSaveButton();
  syncToolbarState();
  persistLayoutNow();
  if (!silent) {
    showToast(`Loaded preset "${name}".`);
  }
  return true;
}

function restoreDefaultLayout({ silent = false } = {}) {
  if (
    embeddedDefaultPresetName &&
    Object.prototype.hasOwnProperty.call(customPresets, embeddedDefaultPresetName)
  ) {
    if (applyCustomPreset(embeddedDefaultPresetName, { silent })) {
      return;
    }
  }
  clearSelectedPreset();
  applyDefaultLayout(true);
}

function saveOrCreateCurrentPreset() {
  if (!api) return;
  const name = presetNameInput.value.trim();
  if (!name) return;

  const isUpdate = Object.prototype.hasOwnProperty.call(customPresets, name);
  customPresets[name] = api.toJSON();
  saveCustomPresets(customPresets);
  presetNameInput.value = name;
  saveSelectedPresetName(name);
  syncPresetSaveButton();
  closePresetMenu();
  showToast(isUpdate ? `Saved preset "${name}".` : `Created preset "${name}".`);
}

function deleteCustomPreset(name) {
  if (!Object.prototype.hasOwnProperty.call(customPresets, name)) return;
  delete customPresets[name];
  saveCustomPresets(customPresets);
  if (loadSelectedPresetName() === name) {
    saveSelectedPresetName("");
  }
  syncPresetSaveButton();
  if (presetMenuOpen) {
    renderPresetMenu();
  }
  showToast(`Deleted preset "${name}".`);
}

function syncToolbarState() {
  if (!api) return;
  const activePanelId = api.activePanel ? api.activePanel.id : null;

  for (const btn of panelToggleButtons) {
    const def = PANEL_DEFINITIONS[btn.dataset.panelKey];
    const panel = def ? api.getPanel(def.id) : null;
    btn.classList.toggle("is-open", Boolean(panel));
    btn.classList.toggle("is-active", Boolean(panel && panel.id === activePanelId));
  }
}

const GROUP_ACTION_ICONS = {
  "dock-left": `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="3.5" height="10" rx="0.5" fill="currentColor" fill-opacity="0.35" stroke="none"></rect><rect x="1.5" y="2.5" width="13" height="11" rx="1.5"></rect><line x1="6" y1="2.5" x2="6" y2="13.5"></line></svg>`,
  "dock-bottom": `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="10" width="12" height="3" rx="0.5" fill="currentColor" fill-opacity="0.35" stroke="none"></rect><rect x="1.5" y="2.5" width="13" height="11" rx="1.5"></rect><line x1="1.5" y1="9.5" x2="14.5" y2="9.5"></line></svg>`,
  "dock-right": `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="10.5" y="3" width="3.5" height="10" rx="0.5" fill="currentColor" fill-opacity="0.35" stroke="none"></rect><rect x="1.5" y="2.5" width="13" height="11" rx="1.5"></rect><line x1="10" y1="2.5" x2="10" y2="13.5"></line></svg>`,
  float: `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3.5H3a1.5 1.5 0 0 0-1.5 1.5v7.5A1.5 1.5 0 0 0 3 14h7.5A1.5 1.5 0 0 0 12 12.5V8.5"></path><path d="M9.5 2H14v4.5"></path><line x1="14" y1="2" x2="8" y2="8"></line></svg>`,
  maximize: `<svg class="icon-maximize" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9.5 2.5H13.5V6.5"></path><line x1="13.5" y1="2.5" x2="9" y2="7"></line><path d="M6.5 13.5H2.5V9.5"></path><line x1="2.5" y1="13.5" x2="7" y2="9"></line></svg>`,
  restore: `<svg class="icon-restore" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 6.5H9.5V3"></path><line x1="9.5" y1="6.5" x2="14" y2="2"></line><path d="M3 9.5H6.5V13"></path><line x1="6.5" y1="9.5" x2="2" y2="14"></line></svg>`,
  more: `<svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><circle cx="8" cy="3.25" r="1.35"></circle><circle cx="8" cy="8" r="1.35"></circle><circle cx="8" cy="12.75" r="1.35"></circle></svg>`,
};

const GROUP_HEADER_COLLAPSE_MIN_WIDTH = 340;
let activeGroupMenuCleanup = null;

function closeActiveGroupMenu() {
  if (activeGroupMenuCleanup) {
    const cleanup = activeGroupMenuCleanup;
    activeGroupMenuCleanup = null;
    cleanup();
  }
}

function getGroupEdgePosition(containerApi, group) {
  if (!containerApi || !group) return null;
  for (const pos of ["left", "right", "bottom"]) {
    const edgeApi = containerApi.getEdgeGroup(pos);
    if (edgeApi && edgeApi.id === group.id) {
      return pos;
    }
  }
  return null;
}

function floatPanel(panel) {
  if (!panel || !api) return;
  const width = Math.max(420, Math.min(720, Math.round(api.width * 0.5)));
  const height = Math.max(320, Math.min(540, Math.round(api.height * 0.6)));
  api.addFloatingGroup(panel, {
    width,
    height,
    x: Math.max(24, Math.round((api.width - width) / 2)),
    y: Math.max(24, Math.round((api.height - height) / 2)),
  });
}

class GroupHeaderActions {
  constructor() {
    this._element = document.createElement("div");
    this._element.className = "dv-group-actions";
    this._disposables = [];
    this._resizeObserver = null;
    this._headerEl = null;
    this._rafId = null;
    this._containerApi = null;
    this._groupApi = null;
    this._group = null;
    this._inlineWrap = null;
    this._moreBtn = null;
    this._buttons = {};
    this._menuOpen = false;
  }

  get element() {
    return this._element;
  }

  init({ containerApi, api: groupApi, group }) {
    this._containerApi = containerApi;
    this._groupApi = groupApi;
    this._group = group;

    this._inlineWrap = document.createElement("div");
    this._inlineWrap.className = "dv-group-actions-inline";

    const stopDrag = (event) => {
      event.stopPropagation();
    };

    const makeIconBtn = (key, html, title, onClick) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dv-group-action-btn";
      btn.innerHTML = html;
      btn.title = title;
      btn.setAttribute("aria-label", title);
      btn.addEventListener("pointerdown", stopDrag);
      btn.addEventListener("mousedown", stopDrag);
      btn.addEventListener("click", (event) => {
        event.stopPropagation();
        closeActiveGroupMenu();
        onClick();
      });
      this._buttons[key] = btn;
      this._inlineWrap.append(btn);
      return btn;
    };

    makeIconBtn(
      "dock-left",
      GROUP_ACTION_ICONS["dock-left"],
      "Dock panel to left edge (collapsed)",
      () => this._runDockEdge("left")
    );
    makeIconBtn(
      "dock-bottom",
      GROUP_ACTION_ICONS["dock-bottom"],
      "Dock panel to bottom edge (collapsed)",
      () => this._runDockEdge("bottom")
    );
    makeIconBtn(
      "dock-right",
      GROUP_ACTION_ICONS["dock-right"],
      "Dock panel to right edge (collapsed)",
      () => this._runDockEdge("right")
    );
    makeIconBtn(
      "float",
      GROUP_ACTION_ICONS.float,
      "Pop panel into a floating window",
      () => this._runFloat()
    );
    makeIconBtn(
      "maximize",
      `${GROUP_ACTION_ICONS.maximize}${GROUP_ACTION_ICONS.restore}`,
      "Maximize panel group",
      () => this._runToggleMaximize()
    );

    this._moreBtn = document.createElement("button");
    this._moreBtn.type = "button";
    this._moreBtn.className = "dv-group-action-btn dv-group-actions-more-btn";
    this._moreBtn.innerHTML = GROUP_ACTION_ICONS.more;
    this._moreBtn.title = "Panel actions";
    this._moreBtn.setAttribute("aria-label", "Panel actions");
    this._moreBtn.setAttribute("aria-haspopup", "menu");
    this._moreBtn.setAttribute("aria-expanded", "false");
    this._moreBtn.addEventListener("pointerdown", stopDrag);
    this._moreBtn.addEventListener("mousedown", stopDrag);
    this._moreBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      if (this._menuOpen) {
        closeActiveGroupMenu();
      } else {
        this._openMenu();
      }
    });

    this._element.append(this._inlineWrap, this._moreBtn);

    const refresh = () => {
      this._syncState();
      this._scheduleResponsiveCheck();
    };

    if (typeof groupApi.onDidLocationChange === "function") {
      this._disposables.push(groupApi.onDidLocationChange(refresh));
    }
    if (typeof containerApi.onDidMaximizedGroupChange === "function") {
      this._disposables.push(containerApi.onDidMaximizedGroupChange(refresh));
    }
    if (typeof containerApi.onDidAddPanel === "function") {
      this._disposables.push(containerApi.onDidAddPanel(refresh));
    }
    if (typeof containerApi.onDidRemovePanel === "function") {
      this._disposables.push(containerApi.onDidRemovePanel(refresh));
    }
    if (typeof containerApi.onDidLayoutChange === "function") {
      this._disposables.push(containerApi.onDidLayoutChange(refresh));
    }

    this._syncState();
    requestAnimationFrame(() => {
      this._attachResizeObserver();
      this._updateResponsiveCollapse();
    });
  }

  _getTargetPanel() {
    if (!this._group) return null;
    return this._group.activePanel || this._group.panels?.[0] || null;
  }

  _getActionSpecs() {
    const locType = this._groupApi?.location?.type || "grid";
    const edgePos = locType === "edge" ? getGroupEdgePosition(this._containerApi, this._group) : null;
    const hasPanel = Boolean(this._getTargetPanel());
    const isMax = Boolean(this._groupApi?.isMaximized?.());

    return [
      {
        key: "dock-left",
        label: "Dock Left Edge",
        icon: GROUP_ACTION_ICONS["dock-left"],
        visible: edgePos !== "left",
        disabled: !hasPanel,
        active: false,
        run: () => this._runDockEdge("left"),
      },
      {
        key: "dock-bottom",
        label: "Dock Bottom Edge",
        icon: GROUP_ACTION_ICONS["dock-bottom"],
        visible: edgePos !== "bottom",
        disabled: !hasPanel,
        active: false,
        run: () => this._runDockEdge("bottom"),
      },
      {
        key: "dock-right",
        label: "Dock Right Edge",
        icon: GROUP_ACTION_ICONS["dock-right"],
        visible: edgePos !== "right",
        disabled: !hasPanel,
        active: false,
        run: () => this._runDockEdge("right"),
      },
      {
        key: "float",
        label: "Float Window",
        icon: GROUP_ACTION_ICONS.float,
        visible: locType !== "floating",
        disabled: !hasPanel,
        active: false,
        run: () => this._runFloat(),
      },
      {
        key: "maximize",
        label: isMax ? "Restore Group" : "Maximize Group",
        icon: isMax ? GROUP_ACTION_ICONS.restore : GROUP_ACTION_ICONS.maximize,
        visible: locType === "grid",
        disabled: !hasPanel && !isMax,
        active: isMax,
        run: () => this._runToggleMaximize(),
      },
    ];
  }

  _syncState() {
    const specs = this._getActionSpecs();
    for (const spec of specs) {
      const btn = this._buttons[spec.key];
      if (!btn) continue;
      btn.classList.toggle("hidden", !spec.visible);
      btn.disabled = spec.disabled;
      btn.classList.toggle("is-active", spec.active);
      if (spec.key === "maximize") {
        const tooltip = spec.active ? "Restore maximized panel group" : "Maximize panel group";
        btn.title = tooltip;
        btn.setAttribute("aria-label", tooltip);
      }
    }
    const anyEnabled = specs.some((s) => s.visible && !s.disabled);
    this._moreBtn.disabled = !anyEnabled;
  }

  _attachResizeObserver() {
    if (this._resizeObserver) return;
    const headerEl = this._element.closest(".dv-tabs-and-actions-container");
    if (!headerEl || typeof ResizeObserver !== "function") return;
    this._headerEl = headerEl;
    this._resizeObserver = new ResizeObserver(() => {
      this._scheduleResponsiveCheck();
    });
    this._resizeObserver.observe(headerEl);
  }

  _scheduleResponsiveCheck() {
    if (this._rafId !== null) return;
    this._rafId = requestAnimationFrame(() => {
      this._rafId = null;
      this._attachResizeObserver();
      this._updateResponsiveCollapse();
    });
  }

  _updateResponsiveCollapse() {
    const headerEl = this._headerEl || this._element.closest(".dv-tabs-and-actions-container");
    if (!headerEl) return;

    if (headerEl.classList.contains("dv-groupview-header-vertical")) {
      this._element.classList.add("is-collapsed");
      return;
    }

    const headerWidth = headerEl.clientWidth;
    if (headerWidth <= 0) return;

    const visibleCount = this._getActionSpecs().filter((s) => s.visible).length;
    const inlineActionsWidth = visibleCount * 24 + Math.max(0, visibleCount - 1) * 2 + 12;

    const tabsEl = headerEl.querySelector(".dv-tabs-container");
    let tabsContentWidth = 0;
    if (tabsEl) {
      for (const tab of tabsEl.querySelectorAll(".dv-tab")) {
        tabsContentWidth += tab.getBoundingClientRect().width;
      }
    }

    const shouldCollapse =
      headerWidth < GROUP_HEADER_COLLAPSE_MIN_WIDTH ||
      tabsContentWidth + inlineActionsWidth + 16 > headerWidth;

    this._element.classList.toggle("is-collapsed", shouldCollapse);
    if (!shouldCollapse && this._menuOpen) {
      closeActiveGroupMenu();
    }
  }

  _openMenu() {
    closeActiveGroupMenu();
    closePresetMenu();
    closePanelsMenu();
    closeOtherTabsMenu();

    const specs = this._getActionSpecs().filter((s) => s.visible);
    if (!specs.length) return;

    const menu = document.createElement("div");
    menu.className = "dv-group-actions-menu";
    menu.setAttribute("role", "menu");
    menu.setAttribute("aria-label", "Panel actions");

    for (const spec of specs) {
      const item = document.createElement("button");
      item.type = "button";
      item.className = `dv-group-actions-menu-item${spec.active ? " is-active" : ""}`;
      item.setAttribute("role", "menuitem");
      item.disabled = spec.disabled;
      item.innerHTML = `${spec.icon}<span></span>`;
      item.querySelector("span").textContent = spec.label;
      item.addEventListener("click", (event) => {
        event.stopPropagation();
        closeActiveGroupMenu();
        spec.run();
      });
      menu.append(item);
    }

    document.body.append(menu);

    const anchorRect = this._moreBtn.getBoundingClientRect();
    const menuRect = menu.getBoundingClientRect();
    const margin = 8;

    let left = anchorRect.right - menuRect.width;
    left = Math.max(margin, Math.min(left, window.innerWidth - menuRect.width - margin));

    let top = anchorRect.bottom + 4;
    if (top + menuRect.height > window.innerHeight - margin) {
      top = Math.max(margin, anchorRect.top - menuRect.height - 4);
    }

    menu.style.left = `${Math.round(left)}px`;
    menu.style.top = `${Math.round(top)}px`;

    this._menuOpen = true;
    this._moreBtn.setAttribute("aria-expanded", "true");

    const onPointerDown = (event) => {
      if (
        event.target instanceof Node &&
        (menu.contains(event.target) || this._moreBtn.contains(event.target))
      ) {
        return;
      }
      closeActiveGroupMenu();
    };
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        closeActiveGroupMenu();
      }
    };
    const onWindowChange = () => closeActiveGroupMenu();

    document.addEventListener("pointerdown", onPointerDown, true);
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("resize", onWindowChange);
    window.addEventListener("blur", onWindowChange);

    activeGroupMenuCleanup = () => {
      this._menuOpen = false;
      this._moreBtn.setAttribute("aria-expanded", "false");
      document.removeEventListener("pointerdown", onPointerDown, true);
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("resize", onWindowChange);
      window.removeEventListener("blur", onWindowChange);
      menu.remove();
    };
  }

  _runDockEdge(pos) {
    const panel = this._getTargetPanel();
    if (!panel) return;
    dockPanelToEdge(panel, pos, { collapse: true });
  }

  _runFloat() {
    const panel = this._getTargetPanel();
    if (!panel) return;
    floatPanel(panel);
  }

  _runToggleMaximize() {
    if (!this._groupApi) return;
    if (this._groupApi.isMaximized()) {
      this._groupApi.exitMaximized();
      return;
    }
    if (this._groupApi.location?.type === "grid") {
      this._groupApi.maximize();
    }
  }

  dispose() {
    if (this._menuOpen) {
      closeActiveGroupMenu();
    }
    if (this._rafId !== null) {
      cancelAnimationFrame(this._rafId);
      this._rafId = null;
    }
    if (this._resizeObserver) {
      this._resizeObserver.disconnect();
      this._resizeObserver = null;
    }
    for (const d of this._disposables) {
      if (d && typeof d.dispose === "function") {
        d.dispose();
      }
    }
    this._disposables = [];
  }
}

function restoreOrInitLayout() {
  const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (isValidSerializedLayout(parsed)) {
        isRestoringLayout = true;
        api.fromJSON(parsed);
        isRestoringLayout = false;
        syncToolbarState();
        return;
      }
    } catch (err) {
      console.warn("Saved dockview layout is invalid; restoring default layout.", err);
    } finally {
      isRestoringLayout = false;
    }
    localStorage.removeItem(LAYOUT_STORAGE_KEY);
  }
  restoreDefaultLayout({ silent: true });
}

api = createDockview(dockviewRoot, {
  theme: themeCatppuccinMochaSpaced,
  defaultRenderer: "always",
  floatingGroupBounds: "boundedWithinViewport",
  dockToEdgeGroups: { left: true, right: true, bottom: true },
  autoHideEdgeGroups: { left: true, right: true, bottom: true },
  createComponent(options) {
    switch (options.name) {
      case "commands":
        return new CommandsPanel(store);
      case "queue":
        return new QueuePanel(store);
      case "logs":
        return new LogsPanel(store);
      case "novnc":
        return new NoVncPanel(store);
      case "script":
        return new ScriptPanel(store);
      case "files":
        return new FileBrowserPanel(store);
      case "scheduler":
        return new SchedulerPanel(store);
      default:
        throw new Error(`Unknown panel component: ${options.name}`);
    }
  },
  createRightHeaderActionComponent() {
    return new GroupHeaderActions();
  },
  createWatermarkComponent() {
    return new WorkspaceWatermark({
      onAddPanel: (key) => addOrFocusPanel(key),
      onResetLayout: () => restoreDefaultLayout(),
    });
  },
});

// Track layout changes and toolbar active indicators
api.onDidLayoutChange(() => {
  syncToolbarState();
  schedulePersistLayout();
});
api.onDidAddPanel(syncToolbarState);
api.onDidRemovePanel(syncToolbarState);
api.onDidActivePanelChange(syncToolbarState);
api.onDidMaximizedGroupChange(syncToolbarState);

// Toolbar button handlers
otherTabsDropdownBtn.addEventListener("click", (event) => {
  event.stopPropagation();
  if (otherTabsMenuOpen) {
    closeOtherTabsMenu();
  } else {
    openOtherTabsMenu();
  }
});

otherTabsDropdownMenu.addEventListener("click", (event) => {
  if (event.target instanceof Element && event.target.closest("a")) {
    closeOtherTabsMenu();
  }
});

panelsDropdownBtn.addEventListener("click", (event) => {
  event.stopPropagation();
  if (panelsMenuOpen) {
    closePanelsMenu();
  } else {
    openPanelsMenu();
  }
});

for (const btn of panelToggleButtons) {
  btn.addEventListener("click", () => {
    closePanelsMenu();
    addOrFocusPanel(btn.dataset.panelKey);
  });
}

presetNameInput.addEventListener("input", () => {
  syncPresetSaveButton();
  if (presetMenuOpen) {
    renderPresetMenu({ filterText: presetNameInput.value });
  }
});

presetNameInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    saveOrCreateCurrentPreset();
  } else if (event.key === "ArrowDown" && !presetMenuOpen) {
    event.preventDefault();
    openPresetMenu();
  } else if (event.key === "Escape" && presetMenuOpen) {
    event.preventDefault();
    closePresetMenu();
  }
});

presetDropdownBtn.addEventListener("click", (event) => {
  event.stopPropagation();
  if (presetMenuOpen) {
    closePresetMenu();
  } else {
    openPresetMenu();
    presetNameInput.focus();
  }
});

document.addEventListener("pointerdown", (event) => {
  if (presetMenuOpen && event.target instanceof Node && !presetCombobox.contains(event.target)) {
    closePresetMenu();
  }
  if (panelsMenuOpen && event.target instanceof Node && !panelsDropdown.contains(event.target)) {
    closePanelsMenu();
  }
  if (
    otherTabsMenuOpen &&
    event.target instanceof Node &&
    !otherTabsDropdown.contains(event.target)
  ) {
    closeOtherTabsMenu();
  }
});

window.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (panelsMenuOpen) {
      event.preventDefault();
      closePanelsMenu();
    }
    if (otherTabsMenuOpen) {
      event.preventDefault();
      closeOtherTabsMenu();
    }
  }
});

window.addEventListener("blur", () => {
  closePanelsMenu();
  closeOtherTabsMenu();
  closePresetMenu();
});

savePresetBtn.addEventListener("click", () => {
  saveOrCreateCurrentPreset();
});

resetLayoutBtn.addEventListener("click", () => {
  const selectedName = presetNameInput.value.trim();
  if (selectedName && Object.prototype.hasOwnProperty.call(customPresets, selectedName)) {
    applyCustomPreset(selectedName);
    return;
  }
  api.clear();
  clearSelectedPreset();
  syncToolbarState();
  persistLayoutNow();
  showToast("Cleared all panels.");
});

// Shield iframes (noVNC) while dragging Dockview split sashes so pointer drag stays smooth
const clearSashShield = () => document.body.classList.remove("dv-resizing-sash");
dockviewRoot.addEventListener(
  "pointerdown",
  (event) => {
    if (event.target instanceof Element && event.target.closest(".dv-sash")) {
      document.body.classList.add("dv-resizing-sash");
    }
  },
  true
);
window.addEventListener("pointerup", clearSashShield);
window.addEventListener("pointercancel", clearSashShield);
window.addEventListener("blur", clearSashShield);

// Flush any debounced layout save before page unload
window.addEventListener("beforeunload", () => {
  if (saveTimer) {
    persistLayoutNow();
  }
});

async function bootstrapWorkspace() {
  await loadAndMergeEmbeddedPresets();

  const savedSelectedPreset = loadSelectedPresetName();
  if (savedSelectedPreset && Object.prototype.hasOwnProperty.call(customPresets, savedSelectedPreset)) {
    presetNameInput.value = savedSelectedPreset;
  } else if (savedSelectedPreset) {
    saveSelectedPresetName("");
  }
  syncPresetSaveButton();

  // Restore saved layout (or initialize default embedded preset) after container lays out, then start live store
  restoreOrInitLayout();
  store.start();
}

bootstrapWorkspace();
