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
const dockEdgeButtons = [...document.querySelectorAll(".dock-edge-btn")];
const floatActiveBtn = document.getElementById("float-active-btn");
const maximizeActiveBtn = document.getElementById("maximize-active-btn");
const presetSelect = document.getElementById("preset-select");
const resetLayoutBtn = document.getElementById("reset-layout-btn");
const clearLayoutBtn = document.getElementById("clear-layout-btn");
const toastContainer = document.getElementById("toast-container");
const panelToggleButtons = [...document.querySelectorAll(".panel-toggle-btn")];

// Dynamic port-aware DuckDB & Dash URLs
const currentPort = window.location.port ? `:${window.location.port}` : "";
duckdbLink.href = `${window.location.protocol}//duckdb.localhost${currentPort}/`;
dashLink.href = `${window.location.protocol}//dash.localhost${currentPort}/?api=http`;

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

function applyPresetLayout(presetName, persist = true) {
  if (!api) return;
  isRestoringLayout = true;
  try {
    api.clear();
    const { commands, queue, logs, novnc } = PANEL_DEFINITIONS;

    if (presetName === "grid") {
      const cmdPanel = api.addPanel({
        id: commands.id,
        component: commands.component,
        title: commands.title,
      });
      const vncPanel = api.addPanel({
        id: novnc.id,
        component: novnc.component,
        title: novnc.title,
        position: { referencePanel: cmdPanel, direction: "right" },
      });
      api.addPanel({
        id: queue.id,
        component: queue.component,
        title: queue.title,
        position: { referencePanel: cmdPanel, direction: "below" },
      });
      api.addPanel({
        id: logs.id,
        component: logs.component,
        title: logs.title,
        position: { referencePanel: vncPanel, direction: "below" },
      });
      cmdPanel.api.setActive();
    } else if (presetName === "tabs-novnc") {
      const cmdPanel = api.addPanel({
        id: commands.id,
        component: commands.component,
        title: commands.title,
      });
      api.addPanel({
        id: queue.id,
        component: queue.component,
        title: queue.title,
        inactive: true,
        position: { referencePanel: cmdPanel, direction: "within" },
      });
      api.addPanel({
        id: logs.id,
        component: logs.component,
        title: logs.title,
        inactive: true,
        position: { referencePanel: cmdPanel, direction: "within" },
      });
      const vncPanel = api.addPanel({
        id: novnc.id,
        component: novnc.component,
        title: novnc.title,
        position: { referencePanel: cmdPanel, direction: "right" },
      });
      if (api.width > 0) {
        cmdPanel.group.api.setSize({ width: Math.round(api.width * 0.42) });
        vncPanel.group.api.setSize({ width: Math.round(api.width * 0.58) });
      }
      cmdPanel.api.setActive();
    } else if (presetName === "edge-left-novnc") {
      const vncPanel = api.addPanel({
        id: novnc.id,
        component: novnc.component,
        title: novnc.title,
      });
      const leftEdge = ensureEdgeGroup("left", { collapsed: true });
      api.addPanel({
        id: commands.id,
        component: commands.component,
        title: commands.title,
        position: { referenceGroup: leftEdge.id, direction: "within" },
      });
      api.addPanel({
        id: queue.id,
        component: queue.component,
        title: queue.title,
        inactive: true,
        position: { referenceGroup: leftEdge.id, direction: "within" },
      });
      leftEdge.collapse();

      const bottomEdge = ensureEdgeGroup("bottom", { collapsed: true });
      api.addPanel({
        id: logs.id,
        component: logs.component,
        title: logs.title,
        position: { referenceGroup: bottomEdge.id, direction: "within" },
      });
      bottomEdge.collapse();

      vncPanel.api.setActive();
    } else if (presetName === "all-tabs") {
      const cmdPanel = api.addPanel({
        id: commands.id,
        component: commands.component,
        title: commands.title,
      });
      for (const def of [queue, logs, novnc]) {
        api.addPanel({
          id: def.id,
          component: def.component,
          title: def.title,
          inactive: true,
          position: { referencePanel: cmdPanel, direction: "within" },
        });
      }
      cmdPanel.api.setActive();
    } else {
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
    }
  } finally {
    isRestoringLayout = false;
  }

  syncToolbarState();
  if (persist) {
    persistLayoutNow();
  }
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

  const hasActive = Boolean(api.activePanel);
  for (const btn of dockEdgeButtons) {
    btn.disabled = !hasActive;
  }
  floatActiveBtn.disabled = !hasActive;
  const isMax = api.hasMaximizedGroup();
  maximizeActiveBtn.disabled = !hasActive && !isMax;

  maximizeActiveBtn.classList.toggle("is-active", isMax);
  const maxTooltip = isMax ? "Restore maximized panel group" : "Maximize active panel group";
  maximizeActiveBtn.title = maxTooltip;
  maximizeActiveBtn.setAttribute("aria-label", maxTooltip);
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
  applyPresetLayout("default", true);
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
  createWatermarkComponent() {
    return new WorkspaceWatermark({
      onAddPanel: (key) => addOrFocusPanel(key),
      onResetLayout: () => applyPresetLayout("default", true),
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
for (const btn of panelToggleButtons) {
  btn.addEventListener("click", () => {
    addOrFocusPanel(btn.dataset.panelKey);
  });
}

for (const btn of dockEdgeButtons) {
  btn.addEventListener("click", () => {
    const pos = btn.dataset.dockEdge;
    if (!pos || !api.activePanel) return;
    dockPanelToEdge(api.activePanel, pos, { collapse: true });
  });
}

floatActiveBtn.addEventListener("click", () => {
  const active = api.activePanel;
  if (!active) return;
  const width = Math.max(420, Math.min(720, Math.round(api.width * 0.5)));
  const height = Math.max(320, Math.min(540, Math.round(api.height * 0.6)));
  api.addFloatingGroup(active, {
    width,
    height,
    x: Math.max(24, Math.round((api.width - width) / 2)),
    y: Math.max(24, Math.round((api.height - height) / 2)),
  });
});

maximizeActiveBtn.addEventListener("click", () => {
  if (api.hasMaximizedGroup()) {
    api.exitMaximizedGroup();
    return;
  }
  if (api.activePanel) {
    api.maximizeGroup(api.activePanel);
  }
});

presetSelect.addEventListener("change", () => {
  const preset = presetSelect.value;
  if (!preset) return;
  applyPresetLayout(preset, true);
  presetSelect.value = "";
});

resetLayoutBtn.addEventListener("click", () => {
  applyPresetLayout("default", true);
  showToast("Layout reset to default.");
});

clearLayoutBtn.addEventListener("click", () => {
  api.clear();
  syncToolbarState();
  persistLayoutNow();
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

// Restore saved layout (or initialize default) after container lays out, then start live store
restoreOrInitLayout();
store.start();
