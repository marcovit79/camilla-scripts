import {
  buildDateRange,
  formatDuration,
  formatParams,
  formatTime,
} from "./store.js";
import {
  applyScriptDiagnostics,
  createCommandScriptEditor,
  getDateTemplateVars,
  getInlineHelpContext,
  renderScriptErrors,
  renderScriptInlineHelp,
} from "./script-editor.js";
import {
  createCsvTabulator,
  decodeCsvBuffer,
  listWebdavDirectory,
  parseCsvText,
  parseFileBrowserCsvUrl,
} from "./csv-viewer.js";

const LOG_FILTERS_STORAGE_KEY = "mex_puppet_log_filters_v1";
const SHOW_ADVANCED_STORAGE_KEY = "mex_puppet_show_advanced_cmds_v1";
const SCRIPT_DRAFT_STORAGE_KEY = "mex_puppet_script_draft_v1";
const ALL_LOG_LEVELS = ["debug", "info", "warn", "error", "fatal"];
const MAX_RENDERED_LOGS = 600;
const ALLOWED_UI_VARIANTS = new Set(["primary", "secondary", "success", "danger", "accent"]);

export const PANEL_DEFINITIONS = {
  commands: {
    id: "panel-commands",
    component: "commands",
    title: "Enqueue Commands",
    shortLabel: "Commands",
  },
  queue: {
    id: "panel-queue",
    component: "queue",
    title: "Queue & Status",
    shortLabel: "Queue",
  },
  logs: {
    id: "panel-logs",
    component: "logs",
    title: "Live Logs",
    shortLabel: "Logs",
  },
  novnc: {
    id: "panel-novnc",
    component: "novnc",
    title: "noVNC",
    shortLabel: "noVNC",
  },
  script: {
    id: "panel-script",
    component: "script",
    title: "Command Script",
    shortLabel: "Script",
  },
  files: {
    id: "panel-files",
    component: "files",
    title: "Files",
    shortLabel: "Files",
  },
  csv: {
    id: "panel-csv",
    component: "csv",
    title: "CSV Viewer",
    shortLabel: "CSV",
  },
  scheduler: {
    id: "panel-scheduler",
    component: "scheduler",
    title: "Scheduler",
    shortLabel: "Scheduler",
  },
};

function loadShowAdvanced() {
  try {
    return localStorage.getItem(SHOW_ADVANCED_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function saveShowAdvanced(enabled) {
  try {
    localStorage.setItem(SHOW_ADVANCED_STORAGE_KEY, enabled ? "true" : "false");
  } catch {
    // ignore storage errors
  }
}

function resolveVariantClass(variant) {
  return ALLOWED_UI_VARIANTS.has(variant) ? `btn-${variant}` : "btn-secondary";
}

function loadLogFilters() {
  try {
    const raw = localStorage.getItem(LOG_FILTERS_STORAGE_KEY);
    if (!raw) return new Set(ALL_LOG_LEVELS);
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return new Set(ALL_LOG_LEVELS);
    return new Set(parsed.filter((lvl) => ALL_LOG_LEVELS.includes(lvl)));
  } catch {
    return new Set(ALL_LOG_LEVELS);
  }
}

function saveLogFilters(levelSet) {
  try {
    localStorage.setItem(LOG_FILTERS_STORAGE_KEY, JSON.stringify([...levelSet]));
  } catch {
    // ignore storage errors
  }
}

/**
 * Panel 1: Enqueue Commands (dynamically generated from GET /api/commands ->
 * CommandRegistry.list_command_definitions()).
 */
export class CommandsPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._showAdvanced = loadShowAdvanced();
    this._boundInputs = new Map();
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill commands-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    this._element.innerHTML = `
      <div class="panel-toolbar commands-toolbar">
        <span class="hint-text">Queued automatically when busy</span>
        <div class="panel-toolbar-right">
          <label class="inline-field checkbox-field advanced-toggle" title="Show low-level / API-oriented commands">
            <input class="show-advanced-checkbox" type="checkbox" ${this._showAdvanced ? "checked" : ""}>
            <span class="show-advanced-label">Advanced</span>
          </label>
          <button class="btn btn-secondary btn-sm reload-commands-btn" type="button" title="Reload command definitions from /api/commands">Refresh</button>
        </div>
      </div>
      <div class="dv-panel-scroll">
        <div class="panel-inner commands-container"></div>
      </div>
    `;

    const root = this._element;
    this._container = root.querySelector(".commands-container");
    this._advancedToggleWrap = root.querySelector(".advanced-toggle");
    this._advancedCheckbox = root.querySelector(".show-advanced-checkbox");
    this._advancedLabel = root.querySelector(".show-advanced-label");
    this._reloadBtn = root.querySelector(".reload-commands-btn");

    this._advancedCheckbox.addEventListener("change", () => {
      this._showAdvanced = Boolean(this._advancedCheckbox.checked);
      saveShowAdvanced(this._showAdvanced);
      this._renderCatalog(this._store.commandCatalog);
    });

    this._reloadBtn.addEventListener("click", () => {
      this._store.fetchCommandCatalog();
    });

    const onCommands = (catalog) => this._renderCatalog(catalog);
    const onState = (state) => this._syncRuntimeDefaults(state);

    this._renderCatalog(this._store.commandCatalog);
    this._unsubs.push(this._store.subscribe("commands", onCommands));
    this._unsubs.push(this._store.subscribe("state", onState));
  }

  _syncRuntimeDefaults(state) {
    if (!state) return;
    const subdirInput = this._boundInputs.get("set_download_subdir.subdir");
    if (subdirInput && state.download_subdir && document.activeElement !== subdirInput) {
      subdirInput.value = state.download_subdir;
    }
    const retryInput = this._boundInputs.get("set_retry_attempts.retry_attempts");
    if (
      retryInput &&
      typeof state.retry_attempts === "number" &&
      document.activeElement !== retryInput
    ) {
      retryInput.value = String(state.retry_attempts);
    }
  }

  _renderCatalog(catalog) {
    this._boundInputs.clear();
    this._container.innerHTML = "";

    const commands = Array.isArray(catalog?.commands) ? catalog.commands : [];
    const categories = Array.isArray(catalog?.categories) ? catalog.categories : [];
    const advancedCount = commands.filter((cmd) => cmd.advanced).length;

    this._reloadBtn.disabled = Boolean(catalog?.loading);
    this._advancedToggleWrap.classList.toggle("hidden", advancedCount === 0);
    this._advancedLabel.textContent =
      advancedCount > 0 ? `Advanced (${advancedCount})` : "Advanced";

    if (catalog?.loading && commands.length === 0) {
      const loading = document.createElement("div");
      loading.className = "empty-state";
      loading.textContent = "Loading command definitions from /api/commands...";
      this._container.append(loading);
      return;
    }

    if (catalog?.error && commands.length === 0) {
      const errBox = document.createElement("section");
      errBox.className = "panel-section cmd-error-box";
      const msg = document.createElement("div");
      msg.className = "job-error";
      msg.textContent = `Failed to load commands: ${catalog.error}`;
      const retryBtn = document.createElement("button");
      retryBtn.type = "button";
      retryBtn.className = "btn btn-primary btn-sm";
      retryBtn.textContent = "Retry";
      retryBtn.addEventListener("click", () => this._store.fetchCommandCatalog());
      errBox.append(msg, retryBtn);
      this._container.append(errBox);
      return;
    }

    const visibleCommands = commands.filter((cmd) => this._showAdvanced || !cmd.advanced);
    if (visibleCommands.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No commands available.";
      this._container.append(empty);
      return;
    }

    const byCategory = new Map();
    for (const cmd of visibleCommands) {
      if (!byCategory.has(cmd.category)) {
        byCategory.set(cmd.category, []);
      }
      byCategory.get(cmd.category).push(cmd);
    }

    const orderedCategories = [...categories].sort(
      (a, b) => (a.order ?? 999) - (b.order ?? 999) || String(a.id).localeCompare(String(b.id))
    );
    const knownCategoryIds = new Set(orderedCategories.map((c) => c.id));
    for (const catId of byCategory.keys()) {
      if (!knownCategoryIds.has(catId)) {
        orderedCategories.push({ id: catId, label: catId, description: "", order: 999 });
      }
    }

    const now = new Date();
    const todayIso = now.toISOString().slice(0, 10);
    const currentYear = String(now.getFullYear());
    const hasExportInventario = commands.some((cmd) => cmd.name === "export_inventario");

    for (const category of orderedCategories) {
      const catCommands = byCategory.get(category.id);
      if (!catCommands || catCommands.length === 0) continue;

      this._container.append(
        this._buildCategorySection(category, catCommands, todayIso, currentYear)
      );

      if (category.id === "exports" && hasExportInventario) {
        this._container.append(this._buildBatchInventorySection(todayIso));
      }
    }

    this._syncRuntimeDefaults(this._store.runtimeState);
  }

  _buildCategorySection(category, commands, todayIso, currentYear) {
    const section = document.createElement("section");
    section.className = "panel-section cmd-category-section";
    section.dataset.category = category.id;

    const head = document.createElement("div");
    head.className = "section-head";
    const title = document.createElement("h3");
    title.textContent = category.label || category.id;
    head.append(title);
    if (category.description) {
      const hint = document.createElement("span");
      hint.className = "hint-text";
      hint.textContent = category.description;
      head.append(hint);
    }
    section.append(head);

    const body = document.createElement("div");
    body.className = "cmd-category-body";

    let currentBtnRow = null;
    for (const cmd of commands) {
      const params = Array.isArray(cmd.params) ? cmd.params : [];
      if (params.length === 0) {
        if (!currentBtnRow) {
          currentBtnRow = document.createElement("div");
          currentBtnRow.className = "btn-row";
          body.append(currentBtnRow);
        }
        currentBtnRow.append(this._buildSimpleCommandButton(cmd));
      } else {
        currentBtnRow = null;
        body.append(this._buildParameterizedCommandForm(cmd, todayIso, currentYear));
      }
    }

    section.append(body);
    return section;
  }

  _buildSimpleCommandButton(cmd) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `btn ${resolveVariantClass(cmd.ui_variant)}${cmd.advanced ? " btn-advanced" : ""}`;
    btn.dataset.cmd = cmd.name;
    btn.textContent = cmd.label || cmd.name;
    const descParts = [cmd.description, cmd.advanced ? "[Advanced]" : ""].filter(Boolean);
    if (descParts.length) {
      btn.title = descParts.join(" ");
    }
    btn.addEventListener("click", () => {
      this._store.sendCommand(cmd.name, {});
    });
    return btn;
  }

  _buildParameterizedCommandForm(cmd, todayIso, currentYear) {
    const form = document.createElement("form");
    form.className = `cmd-card${cmd.advanced ? " cmd-card-advanced" : ""}`;
    form.dataset.cmd = cmd.name;

    const header = document.createElement("div");
    header.className = "cmd-card-head";

    const titleWrap = document.createElement("div");
    titleWrap.className = "cmd-card-title-wrap";
    const titleEl = document.createElement("span");
    titleEl.className = "cmd-card-title";
    titleEl.textContent = cmd.label || cmd.name;
    titleWrap.append(titleEl);

    if (cmd.advanced) {
      const badge = document.createElement("span");
      badge.className = "cmd-badge cmd-badge-advanced";
      badge.textContent = "Advanced";
      titleWrap.append(badge);
    }

    const nameCode = document.createElement("code");
    nameCode.className = "cmd-card-name";
    nameCode.textContent = cmd.name;
    nameCode.title = "WebSocket command name";

    header.append(titleWrap, nameCode);
    form.append(header);

    if (cmd.description) {
      const desc = document.createElement("div");
      desc.className = "cmd-card-desc";
      desc.textContent = cmd.description;
      form.append(desc);
    }

    const controls = document.createElement("div");
    controls.className = "cmd-form cmd-card-controls";

    const fieldBindings = [];
    for (const param of cmd.params) {
      const binding = this._buildParamControl(cmd, param, todayIso, currentYear);
      fieldBindings.push(binding);
      this._boundInputs.set(`${cmd.name}.${param.name}`, binding.input);
      controls.append(binding.el);
    }

    const submitBtn = document.createElement("button");
    submitBtn.type = "submit";
    submitBtn.className = `btn ${resolveVariantClass(cmd.ui_variant)} btn-sm`;
    submitBtn.textContent = cmd.label || cmd.name;
    if (cmd.description) {
      submitBtn.title = cmd.description;
    }
    controls.append(submitBtn);
    form.append(controls);

    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const result = this._collectAndValidateParams(fieldBindings);
      if (result.error) {
        this._store.notify(result.error, true);
        return;
      }
      const sent = this._store.sendCommand(cmd.name, result.params);
      if (sent && cmd.name === "send_telegram_message") {
        const msgInput = this._boundInputs.get("send_telegram_message.message");
        if (msgInput) {
          msgInput.value = "";
        }
      }
    });

    return form;
  }

  _buildParamControl(cmd, param, todayIso, currentYear) {
    const labelEl = document.createElement("label");
    const constraints = param.constraints || {};
    const input = document.createElement("input");
    input.name = param.name;
    input.dataset.param = param.name;

    if (param.description) {
      labelEl.title = param.description;
      input.title = param.description;
    }

    if (param.type === "boolean") {
      labelEl.className = "inline-field checkbox-field cmd-param-label";
      input.type = "checkbox";
      input.checked = Boolean(param.default);
      const span = document.createElement("span");
      span.textContent = param.label || param.name;
      labelEl.append(input, span);
      return { el: labelEl, input, param };
    }

    const span = document.createElement("span");
    span.textContent = param.label || param.name;

    if (param.type === "string" && param.format === "date") {
      labelEl.className = "inline-field cmd-param-label";
      input.type = "date";
      input.value =
        typeof param.default === "string" && param.default ? param.default : todayIso;
      if (param.required) input.required = true;
    } else if (param.type === "integer" || param.type === "number") {
      labelEl.className = "inline-field cmd-param-label";
      input.type = "number";
      input.step = param.type === "integer" ? "1" : "any";
      input.className = param.format === "year" ? "cmd-input-year" : "cmd-input-num";
      if (constraints.min !== null && constraints.min !== undefined) {
        input.min = String(constraints.min);
      }
      if (constraints.max !== null && constraints.max !== undefined) {
        input.max = String(constraints.max);
      }
      if (param.placeholder) input.placeholder = param.placeholder;
      if (param.required) input.required = true;

      if (param.default !== null && param.default !== undefined) {
        input.value = String(param.default);
      } else if (param.format === "year") {
        input.value = currentYear;
      } else if (constraints.min !== null && constraints.min !== undefined) {
        input.value = String(constraints.min);
      }
    } else {
      labelEl.className = "inline-field grow-field cmd-param-label";
      input.type = "text";
      input.autocomplete = "off";
      if (param.placeholder) input.placeholder = param.placeholder;
      if (constraints.min_length !== null && constraints.min_length !== undefined) {
        input.minLength = constraints.min_length;
      }
      if (constraints.max_length !== null && constraints.max_length !== undefined) {
        input.maxLength = constraints.max_length;
      }
      if (constraints.pattern) input.pattern = constraints.pattern;
      if (param.required) input.required = true;
      if (param.default !== null && param.default !== undefined) {
        input.value = String(param.default);
      }
    }

    labelEl.append(span, input);
    return { el: labelEl, input, param };
  }

  _collectAndValidateParams(fieldBindings) {
    const params = {};
    for (const { input, param } of fieldBindings) {
      const label = param.label || param.name;
      const constraints = param.constraints || {};

      if (param.type === "boolean") {
        params[param.name] = Boolean(input.checked);
        continue;
      }

      if (param.type === "integer") {
        const raw = input.value.trim();
        if (!raw) {
          if (param.required) {
            return { error: `${label} is required.` };
          }
          continue;
        }
        if (!/^[+-]?\d+$/.test(raw)) {
          return { error: `${label} must be an integer.` };
        }
        const parsed = Number.parseInt(raw, 10);
        if (constraints.min !== null && constraints.min !== undefined && parsed < constraints.min) {
          return { error: `${label} must be >= ${constraints.min}.` };
        }
        if (constraints.max !== null && constraints.max !== undefined && parsed > constraints.max) {
          return { error: `${label} must be <= ${constraints.max}.` };
        }
        params[param.name] = parsed;
        continue;
      }

      if (param.type === "number") {
        const raw = input.value.trim();
        if (!raw) {
          if (param.required) {
            return { error: `${label} is required.` };
          }
          continue;
        }
        const parsed = Number(raw);
        if (!Number.isFinite(parsed)) {
          return { error: `${label} must be a valid number.` };
        }
        if (constraints.min !== null && constraints.min !== undefined && parsed < constraints.min) {
          return { error: `${label} must be >= ${constraints.min}.` };
        }
        if (constraints.max !== null && constraints.max !== undefined && parsed > constraints.max) {
          return { error: `${label} must be <= ${constraints.max}.` };
        }
        params[param.name] = parsed;
        continue;
      }

      // String parameter
      const raw = param.format === "text" ? input.value : input.value.trim();
      if (!raw.trim()) {
        if (param.required) {
          return { error: `${label} must not be empty.` };
        }
        continue;
      }
      if (
        constraints.min_length !== null &&
        constraints.min_length !== undefined &&
        raw.length < constraints.min_length
      ) {
        return { error: `${label} must be at least ${constraints.min_length} character(s).` };
      }
      if (
        constraints.max_length !== null &&
        constraints.max_length !== undefined &&
        raw.length > constraints.max_length
      ) {
        return { error: `${label} must not exceed ${constraints.max_length} characters.` };
      }
      if (constraints.pattern) {
        try {
          const re = new RegExp(constraints.pattern);
          if (!re.test(raw)) {
            return { error: `${label} does not match expected format.` };
          }
        } catch {
          // ignore invalid server regex
        }
      }
      params[param.name] = raw;
    }
    return { params };
  }

  _buildBatchInventorySection(todayIso) {
    const section = document.createElement("section");
    section.className = "panel-section";
    section.innerHTML = `
      <div class="section-head">
        <h3>Batch Inventory Export</h3>
        <span class="hint-text">Inclusive date range (enqueues multiple export_inventario commands)</span>
      </div>
      <form class="batch-form">
        <label class="inline-field">
          <span>From</span>
          <input class="batch-from-date" type="date" value="${todayIso}" required>
        </label>
        <label class="inline-field">
          <span>To</span>
          <input class="batch-to-date" type="date" value="${todayIso}" required>
        </label>
        <label class="inline-field">
          <span>Step (days)</span>
          <input class="batch-step-days" type="number" min="1" step="1" value="1" required>
        </label>
        <button class="btn btn-primary btn-sm batch-enqueue-btn" type="submit">Enqueue Batch</button>
      </form>
      <div class="batch-preview"></div>
    `;

    const batchForm = section.querySelector(".batch-form");
    const batchFromDate = section.querySelector(".batch-from-date");
    const batchToDate = section.querySelector(".batch-to-date");
    const batchStepDays = section.querySelector(".batch-step-days");
    const batchEnqueueBtn = section.querySelector(".batch-enqueue-btn");
    const batchPreview = section.querySelector(".batch-preview");

    const updateBatchPreview = () => {
      const rawStep = batchStepDays.value.trim();
      const step = Number.parseInt(rawStep, 10);
      const validStep = Number.isInteger(step) && String(step) === rawStep ? step : NaN;
      const res = buildDateRange(batchFromDate.value.trim(), batchToDate.value.trim(), validStep);
      if (res.error) {
        batchPreview.textContent = res.error;
        batchPreview.className = "batch-preview batch-preview-err";
        batchEnqueueBtn.disabled = true;
        return res;
      }
      const list = res.dates;
      const previewDates =
        list.length <= 6
          ? list.join(", ")
          : `${list.slice(0, 3).join(", ")}, ..., ${list.slice(-2).join(", ")}`;
      batchPreview.textContent = `Will enqueue ${list.length} export_inventario command(s): ${previewDates}`;
      batchPreview.className = "batch-preview";
      batchEnqueueBtn.disabled = false;
      return res;
    };

    [batchFromDate, batchToDate, batchStepDays].forEach((el) => {
      el.addEventListener("input", updateBatchPreview);
      el.addEventListener("change", updateBatchPreview);
    });

    batchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const res = updateBatchPreview();
      if (res.error || !res.dates || !res.dates.length) {
        this._store.notify(res.error || "Invalid date range.", true);
        return;
      }
      if (!this._store.isWsOpen()) {
        this._store.notify("WebSocket is not connected yet.", true);
        return;
      }
      if (
        res.dates.length > 366 &&
        !window.confirm(`Enqueue ${res.dates.length} export_inventario commands?`)
      ) {
        return;
      }
      let sent = 0;
      for (const refDate of res.dates) {
        if (this._store.sendCommand("export_inventario", { ref_date: refDate }, "batch")) {
          sent += 1;
        }
      }
      this._store.notify(
        `Enqueued ${sent} export_inventario command(s): ${res.dates[0]} -> ${res.dates[res.dates.length - 1]}`
      );
    });

    updateBatchPreview();
    return section;
  }

  dispose() {
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
    this._boundInputs.clear();
  }
}

/**
 * Panel 2: Queue & Status (read-only folder + retry count + queue viewer;
 * ONLY permitted actions: removing individual queued commands and clearing the pending queue).
 */
export class QueuePanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._tickTimer = null;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-scroll queue-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    this._element.innerHTML = `
      <div class="panel-inner">
        <section class="panel-section status-overview">
          <div class="status-grid">
            <div class="status-tile">
              <span class="status-label">Active Folder</span>
              <code class="status-value active-subdir-text">—</code>
            </div>
            <div class="status-tile status-tile-compact">
              <span class="status-label">Retry Count</span>
              <code class="status-value retry-attempts-text">1</code>
            </div>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Running</h3>
          </div>
          <div class="running-job empty-state">Idle — no command running</div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Pending (<span class="pending-count">0</span>)</h3>
            <button class="btn btn-danger btn-sm clear-queue-btn" type="button" disabled>Clear Queue</button>
          </div>
          <ul class="job-list pending-list"></ul>
        </section>

        <details class="panel-section history-details" open>
          <summary class="section-head">
            <h3>History (<span class="history-count">0</span>)</h3>
          </summary>
          <ul class="job-list history-list"></ul>
        </details>
      </div>
    `;

    const root = this._element;
    this._activeSubdirEl = root.querySelector(".active-subdir-text");
    this._retryAttemptsEl = root.querySelector(".retry-attempts-text");
    this._runningJobEl = root.querySelector(".running-job");
    this._pendingCountEl = root.querySelector(".pending-count");
    this._pendingListEl = root.querySelector(".pending-list");
    this._clearQueueBtn = root.querySelector(".clear-queue-btn");
    this._historyCountEl = root.querySelector(".history-count");
    this._historyListEl = root.querySelector(".history-list");

    this._clearQueueBtn.addEventListener("click", () => {
      this._store.clearPendingQueue();
    });

    const renderState = (state) => {
      if (!state) return;
      this._activeSubdirEl.textContent = state.download_subdir || "—";
      this._retryAttemptsEl.textContent =
        typeof state.retry_attempts === "number" ? String(state.retry_attempts) : "1";
    };

    const renderQueue = (queue) => {
      if (!queue) return;
      this._renderRunningJob(queue.current || null);

      const pending = Array.isArray(queue.pending) ? queue.pending : [];
      this._pendingCountEl.textContent = String(pending.length);
      this._pendingListEl.innerHTML = "";
      if (!pending.length) {
        const empty = document.createElement("li");
        empty.className = "empty-state";
        empty.textContent = "No queued commands";
        this._pendingListEl.append(empty);
      } else {
        for (const job of pending) {
          this._pendingListEl.append(this._createJobListItem(job, true));
        }
      }
      this._clearQueueBtn.disabled = pending.length === 0;

      const history = Array.isArray(queue.history) ? queue.history : [];
      this._historyCountEl.textContent = String(history.length);
      this._historyListEl.innerHTML = "";
      if (!history.length) {
        const empty = document.createElement("li");
        empty.className = "empty-state";
        empty.textContent = "No completed commands yet";
        this._historyListEl.append(empty);
      } else {
        for (const job of history.slice(0, 30)) {
          this._historyListEl.append(this._createJobListItem(job, false));
        }
      }
    };

    renderState(this._store.runtimeState);
    renderQueue(this._store.queue);

    this._unsubs.push(this._store.subscribe("state", renderState));
    this._unsubs.push(this._store.subscribe("queue", renderQueue));

    this._tickTimer = setInterval(() => {
      if (this._store.queue.current) {
        this._renderRunningJob(this._store.queue.current);
      }
    }, 1000);
  }

  _renderRunningJob(job) {
    const el = this._runningJobEl;
    if (!job) {
      el.className = "running-job empty-state";
      el.textContent = "Idle — no command running";
      return;
    }

    el.className = "running-job job-item job-item-running";
    el.innerHTML = "";

    const main = document.createElement("div");
    main.className = "job-main";

    const title = document.createElement("div");
    title.className = "job-title";
    const badge = document.createElement("span");
    badge.className = "status-badge status-running";
    badge.textContent = "running";
    const name = document.createElement("span");
    name.textContent = job.cmd;
    const idCode = document.createElement("code");
    idCode.textContent = job.job_id;
    title.append(badge, name, idCode);

    const meta = document.createElement("div");
    meta.className = "job-meta";
    const paramStr = formatParams(job.params);
    const attemptStr =
      job.max_attempts && job.max_attempts > 1
        ? `attempt ${job.attempts || 1}/${job.max_attempts}`
        : "";
    const elapsed = formatDuration(job.started_at, null);
    meta.textContent = [paramStr, attemptStr, elapsed ? `elapsed ${elapsed}` : ""]
      .filter(Boolean)
      .join(" · ");

    main.append(title, meta);
    el.append(main);
  }

  _createJobListItem(job, removable) {
    const li = document.createElement("li");
    li.className = "job-item";

    const main = document.createElement("div");
    main.className = "job-main";

    const title = document.createElement("div");
    title.className = "job-title";

    const badge = document.createElement("span");
    badge.className = `status-badge status-${job.status}`;
    badge.textContent = job.status;

    const name = document.createElement("span");
    name.textContent = job.cmd;

    const idCode = document.createElement("code");
    idCode.textContent = job.job_id;

    title.append(badge, name, idCode);
    main.append(title);

    const metaParts = [];
    const paramStr = formatParams(job.params);
    if (paramStr) metaParts.push(paramStr);
    if (job.max_attempts && job.max_attempts > 1 && job.attempts) {
      metaParts.push(`attempts ${job.attempts}/${job.max_attempts}`);
    }
    if (job.started_at && job.finished_at) {
      metaParts.push(`duration ${formatDuration(job.started_at, job.finished_at)}`);
    } else if (job.created_at) {
      metaParts.push(`queued ${formatTime(job.created_at)}`);
    }
    if (metaParts.length) {
      const meta = document.createElement("div");
      meta.className = "job-meta";
      meta.textContent = metaParts.join(" · ");
      main.append(meta);
    }

    if (job.error) {
      const errEl = document.createElement("div");
      errEl.className = "job-error";
      errEl.textContent = job.error;
      main.append(errEl);
    }

    li.append(main);

    if (removable) {
      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-danger btn-sm";
      removeBtn.textContent = "Remove";
      removeBtn.addEventListener("click", () => this._store.cancelJob(job.job_id));
      li.append(removeBtn);
    }

    return li;
  }

  dispose() {
    if (this._tickTimer) {
      clearInterval(this._tickTimer);
      this._tickTimer = null;
    }
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
  }
}

/**
 * Panel 3: Live Logs
 */
export class LogsPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._allowedLevels = loadLogFilters();
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill logs-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    const checkboxesHtml = ALL_LOG_LEVELS.map(
      (lvl) => `
        <label class="lvl-pill lvl-pill-${lvl}">
          <input type="checkbox" class="lvl-filter" value="${lvl}" ${this._allowedLevels.has(lvl) ? "checked" : ""}>
          <span>${lvl.toUpperCase()}</span>
        </label>
      `
    ).join("");

    this._element.innerHTML = `
      <div class="panel-toolbar">
        <div class="level-filters">${checkboxesHtml}</div>
        <div class="panel-toolbar-right">
          <label class="autoscroll-toggle">
            <input class="autoscroll-checkbox" type="checkbox" checked> Auto-scroll
          </label>
          <button class="btn btn-secondary btn-sm clear-logs-btn" type="button">Clear View</button>
        </div>
      </div>
      <div class="log-console" role="log" aria-live="polite"></div>
    `;

    const root = this._element;
    this._logConsole = root.querySelector(".log-console");
    this._autoscrollCheckbox = root.querySelector(".autoscroll-checkbox");
    const clearLogsBtn = root.querySelector(".clear-logs-btn");

    root.querySelectorAll(".lvl-filter").forEach((checkbox) => {
      checkbox.addEventListener("change", () => {
        if (checkbox.checked) {
          this._allowedLevels.add(checkbox.value);
        } else {
          this._allowedLevels.delete(checkbox.value);
        }
        saveLogFilters(this._allowedLevels);
        this._rerenderLogs();
      });
    });

    clearLogsBtn.addEventListener("click", () => {
      this._store.clearLogs();
    });

    this._rerenderLogs();

    this._unsubs.push(
      this._store.subscribe("log", (entry) => this._appendLog(entry))
    );
    this._unsubs.push(
      this._store.subscribe("logs_reset", () => this._rerenderLogs())
    );
  }

  _createLogElement(entry) {
    const row = document.createElement("div");
    const level = (entry.level || "info").toLowerCase();
    row.className = `log-line lvl-${level}`;

    const ts = document.createElement("span");
    ts.className = "log-ts";
    ts.textContent = formatTime(entry.ts);

    const lvl = document.createElement("span");
    lvl.className = "log-lvl";
    lvl.textContent = level.toUpperCase();

    row.append(ts, lvl);

    if (entry.job_id) {
      const jobTag = document.createElement("span");
      jobTag.className = "log-job";
      jobTag.textContent = `[${entry.job_id.slice(0, 8)}]`;
      row.append(jobTag);
    }

    const msg = document.createElement("span");
    msg.className = "log-msg";
    msg.textContent = entry.message || "";
    row.append(msg);

    return row;
  }

  _appendLog(entry) {
    const level = (entry.level || "info").toLowerCase();
    if (!this._allowedLevels.has(level)) return;

    this._logConsole.append(this._createLogElement(entry));
    while (this._logConsole.children.length > MAX_RENDERED_LOGS) {
      this._logConsole.removeChild(this._logConsole.firstChild);
    }
    if (this._autoscrollCheckbox.checked) {
      this._logConsole.scrollTop = this._logConsole.scrollHeight;
    }
  }

  _rerenderLogs() {
    this._logConsole.innerHTML = "";
    const frag = document.createDocumentFragment();
    for (const entry of this._store.logs) {
      const level = (entry.level || "info").toLowerCase();
      if (this._allowedLevels.has(level)) {
        frag.append(this._createLogElement(entry));
      }
    }
    this._logConsole.append(frag);
    if (this._autoscrollCheckbox.checked) {
      this._logConsole.scrollTop = this._logConsole.scrollHeight;
    }
  }

  dispose() {
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
  }
}

const RECORDING_MIME_CANDIDATES = [
  { mimeType: "video/webm;codecs=vp9", ext: "webm" },
  { mimeType: "video/webm;codecs=vp8", ext: "webm" },
  { mimeType: "video/webm", ext: "webm" },
  { mimeType: "video/mp4;codecs=avc1", ext: "mp4" },
  { mimeType: "video/mp4", ext: "mp4" },
];

function selectRecordingFormat() {
  if (typeof MediaRecorder === "undefined") return null;
  if (typeof MediaRecorder.isTypeSupported === "function") {
    for (const candidate of RECORDING_MIME_CANDIDATES) {
      if (MediaRecorder.isTypeSupported(candidate.mimeType)) {
        return candidate;
      }
    }
  }
  return { mimeType: "", ext: "webm" };
}

function formatRecordingClock(ms) {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const h = Math.floor(totalSec / 3600);
  const m = Math.floor((totalSec % 3600) / 60);
  const s = totalSec % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${pad(h)}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
}

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function buildRecordingFilename(ext) {
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const stamp = [
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`,
    `${pad(d.getHours())}-${pad(d.getMinutes())}-${pad(d.getSeconds())}`,
  ].join("_");
  return `mex-puppet-novnc-${stamp}.${ext}`;
}

/**
 * Panel 4: Embedded noVNC with client-side canvas video recording
 */
export class NoVncPanel {
  constructor(store) {
    this._store = store;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill novnc-panel";
    this._recorder = null;
    this._stream = null;
    this._canvas = null;
    this._chunks = [];
    this._recordedBytes = 0;
    this._format = null;
    this._timerId = null;
    this._accumulatedMs = 0;
    this._segmentStartMs = null;
  }

  get element() {
    return this._element;
  }

  init() {
    const baseSrc = "/vnc.html?autoconnect=true&resize=scale";
    this._element.innerHTML = `
      <div class="panel-toolbar novnc-toolbar">
        <div class="novnc-status-wrap">
          <span class="rec-indicator hidden" aria-live="polite">
            <span class="rec-dot" aria-hidden="true"></span>
            <span class="rec-label">REC</span>
            <span class="rec-clock">00:00</span>
            <span class="rec-size"></span>
          </span>
          <span class="hint-text novnc-idle-label">Live Desktop (noVNC &middot; scale)</span>
        </div>
        <div class="panel-toolbar-right">
          <label class="inline-field novnc-fps-wrap" title="Recording frame rate">
            <span>FPS</span>
            <select class="toolbar-select novnc-fps-select">
              <option value="10">10</option>
              <option value="15" selected>15</option>
              <option value="24">24</option>
              <option value="30">30</option>
            </select>
          </label>
          <button class="btn btn-record btn-sm novnc-rec-btn" type="button" title="Start or stop recording the noVNC desktop">
            &#9679; Record
          </button>
          <button class="btn btn-secondary btn-sm novnc-pause-btn hidden" type="button" title="Pause or resume recording">
            Pause
          </button>
          <button class="btn btn-secondary btn-sm novnc-reconnect-btn" type="button">Reconnect</button>
          <a class="btn btn-secondary btn-sm" href="/vnc.html?autoconnect=true" target="_blank" rel="noopener">Open Tab &#8599;</a>
        </div>
      </div>
      <div class="novnc-frame-wrap">
        <iframe
          class="novnc-frame"
          title="mex-puppet noVNC"
          src="${baseSrc}"
          allow="clipboard-read; clipboard-write"
        ></iframe>
      </div>
    `;

    const root = this._element;
    this._frame = root.querySelector(".novnc-frame");
    this._recIndicator = root.querySelector(".rec-indicator");
    this._recLabel = root.querySelector(".rec-label");
    this._recClock = root.querySelector(".rec-clock");
    this._recSize = root.querySelector(".rec-size");
    this._idleLabel = root.querySelector(".novnc-idle-label");
    this._fpsSelect = root.querySelector(".novnc-fps-select");
    this._recBtn = root.querySelector(".novnc-rec-btn");
    this._pauseBtn = root.querySelector(".novnc-pause-btn");
    const reconnectBtn = root.querySelector(".novnc-reconnect-btn");

    this._recBtn.addEventListener("click", () => {
      if (this._isRecording()) {
        this._stopRecording();
      } else {
        this._startRecording();
      }
    });

    this._pauseBtn.addEventListener("click", () => {
      this._togglePause();
    });

    reconnectBtn.addEventListener("click", () => {
      if (this._isRecording()) {
        this._stopRecording();
      }
      this._frame.src = `${baseSrc}&t=${Date.now()}`;
    });
  }

  _isRecording() {
    return Boolean(this._recorder && this._recorder.state !== "inactive");
  }

  _findVncCanvas() {
    try {
      const doc = this._frame && this._frame.contentDocument;
      if (!doc) return null;
      const canvases = [...doc.querySelectorAll("canvas")];
      return canvases.find((c) => c.width > 0 && c.height > 0) || canvases[0] || null;
    } catch {
      return null;
    }
  }

  _notify(message, isError = false) {
    if (this._store && typeof this._store.notify === "function") {
      this._store.notify(message, isError);
    }
  }

  _updateRecordingUi() {
    const active = this._isRecording();
    const paused = Boolean(this._recorder && this._recorder.state === "paused");

    this._recIndicator.classList.toggle("hidden", !active);
    this._recIndicator.classList.toggle("is-paused", paused);
    this._idleLabel.classList.toggle("hidden", active);
    this._pauseBtn.classList.toggle("hidden", !active);
    this._fpsSelect.disabled = active;

    if (active) {
      this._recBtn.className = "btn btn-danger btn-sm novnc-rec-btn";
      this._recBtn.innerHTML = "&#9632; Stop &amp; Save";
      this._recLabel.textContent = paused ? "PAUSED" : "REC";
      this._pauseBtn.textContent = paused ? "Resume" : "Pause";
      const elapsed =
        this._accumulatedMs + (this._segmentStartMs ? Date.now() - this._segmentStartMs : 0);
      this._recClock.textContent = formatRecordingClock(elapsed);
      this._recSize.textContent =
        this._recordedBytes > 0 ? `(${formatBytes(this._recordedBytes)})` : "";
    } else {
      this._recBtn.className = "btn btn-record btn-sm novnc-rec-btn";
      this._recBtn.innerHTML = "&#9679; Record";
      this._recClock.textContent = "00:00";
      this._recSize.textContent = "";
    }
  }

  _startRecording() {
    const format = selectRecordingFormat();
    if (!format) {
      this._notify("Video recording (MediaRecorder) is not supported in this browser.", true);
      return;
    }

    const canvas = this._findVncCanvas();
    if (!canvas || canvas.width === 0 || canvas.height === 0) {
      this._notify("noVNC screen is not ready yet — wait for the connection to finish.", true);
      return;
    }
    if (typeof canvas.captureStream !== "function") {
      this._notify("Canvas video capture (captureStream) is not supported in this browser.", true);
      return;
    }

    const fps = Number.parseInt(this._fpsSelect.value, 10) || 15;
    let stream;
    let recorder;
    try {
      stream = canvas.captureStream(fps);
      const options = { videoBitsPerSecond: 2_500_000 };
      if (format.mimeType) {
        options.mimeType = format.mimeType;
      }
      recorder = new MediaRecorder(stream, options);
    } catch (err) {
      if (stream) {
        stream.getTracks().forEach((t) => t.stop());
      }
      this._notify(`Failed to start recording: ${err.message}`, true);
      return;
    }

    this._canvas = canvas;
    this._stream = stream;
    this._recorder = recorder;
    this._format = format;
    this._chunks = [];
    this._recordedBytes = 0;
    this._accumulatedMs = 0;
    this._segmentStartMs = Date.now();

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        this._chunks.push(event.data);
        this._recordedBytes += event.data.size;
        this._updateRecordingUi();
      }
    };

    recorder.onerror = (event) => {
      const msg = event?.error?.message || "Unknown MediaRecorder error";
      this._notify(`Recording error: ${msg}`, true);
      this._stopRecording();
    };

    recorder.onstop = () => {
      this._cleanupStreamAndTimer();
      const chunks = this._chunks;
      const fmt = this._format || { mimeType: "video/webm", ext: "webm" };
      this._chunks = [];
      this._recorder = null;
      this._canvas = null;
      this._updateRecordingUi();

      if (!chunks.length) {
        this._notify("Recording stopped with no video frames captured.", true);
        return;
      }

      const blob = new Blob(chunks, { type: fmt.mimeType || "video/webm" });
      const filename = buildRecordingFilename(fmt.ext);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);

      this._notify(`Saved recording ${filename} (${formatBytes(blob.size)})`);
    };

    recorder.start(1000);
    this._timerId = setInterval(() => {
      if (this._canvas && !this._canvas.isConnected && this._isRecording()) {
        this._notify("noVNC disconnected — stopping and saving recording.");
        this._stopRecording();
        return;
      }
      this._updateRecordingUi();
    }, 500);

    this._updateRecordingUi();
    this._notify(`Started noVNC recording (${canvas.width}x${canvas.height} @ ${fps} fps)`);
  }

  _togglePause() {
    if (!this._recorder) return;
    if (this._recorder.state === "recording" && typeof this._recorder.pause === "function") {
      this._recorder.pause();
      if (this._segmentStartMs) {
        this._accumulatedMs += Date.now() - this._segmentStartMs;
        this._segmentStartMs = null;
      }
    } else if (this._recorder.state === "paused" && typeof this._recorder.resume === "function") {
      this._recorder.resume();
      this._segmentStartMs = Date.now();
    }
    this._updateRecordingUi();
  }

  _stopRecording() {
    if (this._recorder && this._recorder.state !== "inactive") {
      try {
        this._recorder.stop();
      } catch {
        this._cleanupStreamAndTimer();
        this._recorder = null;
        this._updateRecordingUi();
      }
    } else {
      this._cleanupStreamAndTimer();
      this._recorder = null;
      this._updateRecordingUi();
    }
  }

  _cleanupStreamAndTimer() {
    if (this._timerId) {
      clearInterval(this._timerId);
      this._timerId = null;
    }
    if (this._stream) {
      this._stream.getTracks().forEach((t) => t.stop());
      this._stream = null;
    }
  }

  dispose() {
    if (this._isRecording()) {
      this._stopRecording();
    } else {
      this._cleanupStreamAndTimer();
    }
  }
}

/**
 * Panel 5: Command Script Editor (CodeMirror 6 with autocomplete, inline help,
 * validation via POST /api/script/validate, and batch enqueue via POST /api/script/enqueue).
 */
export class ScriptPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._view = null;
    this._busy = false;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill script-panel";
  }

  get element() {
    return this._element;
  }

  _loadDraft() {
    try {
      return localStorage.getItem(SCRIPT_DRAFT_STORAGE_KEY) || "";
    } catch {
      return "";
    }
  }

  _saveDraft(text) {
    try {
      localStorage.setItem(SCRIPT_DRAFT_STORAGE_KEY, text);
    } catch {
      // ignore storage errors
    }
  }

  init() {
    const vars = getDateTemplateVars();
    this._element.innerHTML = `
      <div class="panel-toolbar script-toolbar">
        <div class="script-toolbar-left">
          <button class="btn btn-secondary btn-sm script-validate-btn" type="button" title="Validate script (Ctrl/Cmd+Enter)">Validate</button>
          <button class="btn btn-primary btn-sm script-enqueue-btn" type="button" title="Validate and enqueue all commands (Ctrl/Cmd+Shift+Enter)">Enqueue</button>
          <button class="btn btn-secondary btn-sm script-clear-btn" type="button" title="Clear editor content">Clear</button>
        </div>
        <div class="panel-toolbar-right">
          <span class="script-status-badge pill pill-muted">Ready</span>
        </div>
      </div>
      <div class="script-help-bar" aria-live="polite"></div>
      <div class="script-editor-host"></div>
      <div class="script-errors-panel hidden" role="status" aria-live="polite"></div>
      <div class="script-footer-bar">
        <span class="hint-text">
          Variables: <code>\${YYYY}</code>=${vars.YYYY} &middot; <code>\${MM}</code>=${vars.MM} &middot; <code>\${DD}</code>=${vars.DD} &middot; <code>#</code> comments ignored &middot; <kbd>Ctrl+Space</kbd> autocomplete
        </span>
      </div>
    `;

    const root = this._element;
    this._validateBtn = root.querySelector(".script-validate-btn");
    this._enqueueBtn = root.querySelector(".script-enqueue-btn");
    this._clearBtn = root.querySelector(".script-clear-btn");
    this._statusBadge = root.querySelector(".script-status-badge");
    this._helpBar = root.querySelector(".script-help-bar");
    this._editorHost = root.querySelector(".script-editor-host");
    this._errorsPanel = root.querySelector(".script-errors-panel");

    this._view = createCommandScriptEditor({
      parent: this._editorHost,
      initialDoc: this._loadDraft(),
      getCatalog: () => this._store.commandCatalog,
      onDocChange: (text) => {
        this._saveDraft(text);
        if (this._view) {
          applyScriptDiagnostics(this._view, []);
        }
        this._setStatus("Modified", "pill-muted");
        this._renderErrors([]);
      },
      onCursorContextChange: (ctx) => this._renderInlineHelp(ctx),
      onValidateShortcut: () => this._handleValidate(),
      onEnqueueShortcut: () => this._handleEnqueue(),
    });

    this._validateBtn.addEventListener("click", () => this._handleValidate());
    this._enqueueBtn.addEventListener("click", () => this._handleEnqueue());
    this._clearBtn.addEventListener("click", () => {
      if (!this._view) return;
      this._view.dispatch({
        changes: { from: 0, to: this._view.state.doc.length, insert: "" },
      });
      this._saveDraft("");
      applyScriptDiagnostics(this._view, []);
      this._renderErrors([]);
      this._setStatus("Ready", "pill-muted");
      this._view.focus();
    });

    const refreshHelp = () => {
      if (!this._view) return;
      this._renderInlineHelp(getInlineHelpContext(this._view, this._store.commandCatalog));
    };

    refreshHelp();
    this._unsubs.push(this._store.subscribe("commands", refreshHelp));
  }

  _setBusy(busy) {
    this._busy = busy;
    this._validateBtn.disabled = busy;
    this._enqueueBtn.disabled = busy;
  }

  _setStatus(text, cssClass) {
    this._statusBadge.textContent = text;
    this._statusBadge.className = `script-status-badge pill ${cssClass}`;
  }

  _getScriptText() {
    return this._view ? this._view.state.doc.toString() : "";
  }

  async _handleValidate() {
    if (this._busy || !this._view) return;
    this._setBusy(true);
    this._setStatus("Validating...", "pill-warn");
    try {
      const res = await this._store.validateScript(this._getScriptText());
      applyScriptDiagnostics(this._view, res.errors);
      this._renderErrors(res.errors);
      if (res.valid) {
        const label =
          res.command_count === 0
            ? "Valid (0 commands)"
            : `Valid (${res.command_count} command${res.command_count === 1 ? "" : "s"})`;
        this._setStatus(label, "pill-ok");
        this._store.notify(`Script is valid: ${res.command_count} command(s).`);
      } else {
        this._setStatus(
          `${res.errors.length} error${res.errors.length === 1 ? "" : "s"}`,
          "pill-err"
        );
        this._store.notify(
          `Script validation failed with ${res.errors.length} error(s).`,
          true
        );
      }
    } catch (err) {
      this._setStatus("Error", "pill-err");
      this._store.notify(`Validation request failed: ${err.message}`, true);
    } finally {
      this._setBusy(false);
    }
  }

  async _handleEnqueue() {
    if (this._busy || !this._view) return;
    this._setBusy(true);
    this._setStatus("Enqueueing...", "pill-warn");
    try {
      const res = await this._store.enqueueScript(this._getScriptText());
      if (!res.ok) {
        applyScriptDiagnostics(this._view, res.errors);
        this._renderErrors(res.errors);
        this._setStatus(
          `${res.errors.length} error${res.errors.length === 1 ? "" : "s"}`,
          "pill-err"
        );
        this._store.notify(
          `Cannot enqueue script: ${res.errors.length} validation error(s).`,
          true
        );
        return;
      }

      applyScriptDiagnostics(this._view, []);
      this._renderErrors([]);
      const count = res.enqueued_count;
      if (count === 0) {
        this._setStatus("0 commands", "pill-muted");
        this._store.notify("Script contains no commands to enqueue.");
      } else {
        this._setStatus(`Enqueued ${count}`, "pill-ok");
        this._store.notify(`Enqueued ${count} command(s) from script.`);
      }
    } catch (err) {
      this._setStatus("Error", "pill-err");
      this._store.notify(`Enqueue request failed: ${err.message}`, true);
    } finally {
      this._setBusy(false);
    }
  }

  _renderErrors(errors) {
    renderScriptErrors(this._errorsPanel, errors, this._view);
  }

  _renderInlineHelp(ctx) {
    renderScriptInlineHelp(this._helpBar, ctx);
  }

  dispose() {
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
    if (this._view) {
      this._view.destroy();
      this._view = null;
    }
  }
}

/**
 * Panel 6: Embedded FileBrowser Quantum (Downloads & Tmp sources served at /files/)
 * Integrates with CsvViewerPanel so opening a .csv file in FileBrowser Quantum can
 * automatically or on-click open it in the Tabulator spreadsheet viewer.
 */
export class FileBrowserPanel {
  constructor(store) {
    this._store = store;
    this._pollTimer = null;
    this._lastSeenPath = "";
    this._currentCsv = null;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill files-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    const baseSrc = "/files/";
    this._element.innerHTML = `
      <div class="panel-toolbar files-toolbar">
        <span class="hint-text">FileBrowser Quantum &middot; Downloads, Tmp &amp; Scripts</span>
        <div class="panel-toolbar-right">
          <button class="btn btn-primary btn-sm files-open-csv-btn hidden" type="button" title="Open the currently viewed CSV file in the CSV Viewer panel">View as Table</button>
          <button class="btn btn-secondary btn-sm files-reload-btn" type="button">Reload</button>
          <a class="btn btn-secondary btn-sm" href="${baseSrc}" target="_blank" rel="noopener">Open Tab &#8599;</a>
        </div>
      </div>
      <div class="files-frame-wrap">
        <iframe
          class="files-frame"
          title="mex-puppet FileBrowser"
          src="${baseSrc}"
        ></iframe>
      </div>
    `;

    const frame = this._element.querySelector(".files-frame");
    const openCsvBtn = this._element.querySelector(".files-open-csv-btn");
    const reloadBtn = this._element.querySelector(".files-reload-btn");

    this._frame = frame;
    this._openCsvBtn = openCsvBtn;

    openCsvBtn.addEventListener("click", () => {
      if (this._currentCsv) {
        this._store.openCsvFile(this._currentCsv);
      }
    });

    reloadBtn.addEventListener("click", () => {
      try {
        if (frame.contentWindow) {
          frame.contentWindow.location.reload();
          return;
        }
      } catch {
        // fallback to reassigning src
      }
      frame.src = baseSrc;
    });

    const checkIframeRoute = () => {
      let pathname = "";
      try {
        pathname = frame.contentWindow?.location?.pathname || "";
      } catch {
        return;
      }
      if (!pathname || pathname === this._lastSeenPath) return;
      this._lastSeenPath = pathname;

      const csvDescriptor = parseFileBrowserCsvUrl(pathname);
      this._currentCsv = csvDescriptor;
      openCsvBtn.classList.toggle("hidden", !csvDescriptor);
    };

    frame.addEventListener("load", checkIframeRoute);
    this._pollTimer = setInterval(checkIframeRoute, 300);
  }

  dispose() {
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
  }
}

/**
 * Panel 7: Lightweight CSV Spreadsheet Viewer (powered by PapaParse + Tabulator)
 * Integrates with FileBrowser Quantum and includes a WebDAV / local file picker.
 */
export class CsvViewerPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._table = null;
    this._rawText = "";
    this._encoding = "";
    this._delimiterMode = "auto";
    this._detectedDelimiter = ";";
    this._showHeaderFilters = false;
    this._currentFile = null;
    this._totalRows = 0;
    this._filteredRows = 0;
    this._totalCols = 0;
    this._browserSource = "/webdav/download/";
    this._browserDir = "/webdav/download/";
    this._browserOpen = false;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill csv-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    this._element.innerHTML = `
      <div class="panel-toolbar csv-toolbar">
        <div class="csv-toolbar-group">
          <button class="btn btn-secondary btn-sm csv-browse-btn" type="button" title="Browse CSV files in Downloads or Tmp">Browse</button>
          <label class="btn btn-secondary btn-sm csv-local-label" title="Open a local CSV file from disk">
            Open Local
            <input class="csv-local-input hidden" type="file" accept=".csv,.tsv,text/csv,text/plain">
          </label>
          <button class="btn btn-secondary btn-sm csv-reload-btn" type="button" disabled title="Reload current CSV from server">Reload</button>
        </div>
        <div class="csv-toolbar-group">
          <label class="inline-field csv-delim-wrap" title="CSV column separator">
            <span>Delim</span>
            <select class="toolbar-select csv-delim-select">
              <option value="auto" selected>Auto</option>
              <option value=";">;</option>
              <option value=",">,</option>
              <option value="tab">Tab</option>
              <option value="|">|</option>
            </select>
          </label>
          <input class="csv-search-input" type="text" placeholder="Search all columns..." autocomplete="off">
          <label class="inline-field checkbox-field" title="Toggle per-column filter inputs in table header">
            <input class="csv-col-filters-checkbox" type="checkbox">
            <span>Col Filters</span>
          </label>
          <button class="btn btn-primary btn-sm csv-export-btn" type="button" disabled title="Download currently filtered rows as CSV">Export CSV</button>
        </div>
      </div>

      <div class="csv-formula-bar">
        <span class="csv-file-label">No CSV loaded — open one from <strong>Files</strong> or click <strong>Browse</strong>.</span>
        <span class="csv-cell-preview hidden">
          <code class="csv-cell-ref"></code>
          <span class="csv-cell-val"></span>
          <button class="btn btn-secondary btn-sm csv-copy-cell-btn" type="button">Copy</button>
        </span>
      </div>

      <div class="csv-workspace">
        <aside class="csv-browser-drawer hidden" aria-label="CSV File Browser">
          <div class="csv-browser-head">
            <div class="csv-source-tabs">
              <button class="btn btn-secondary btn-sm csv-src-btn is-active" type="button" data-root="/webdav/download/">Downloads</button>
              <button class="btn btn-secondary btn-sm csv-src-btn" type="button" data-root="/webdav/tmp/">Tmp</button>
            </div>
            <button class="btn btn-secondary btn-sm csv-browser-up-btn" type="button" title="Go to parent folder">&uarr; Up</button>
          </div>
          <div class="csv-browser-path"></div>
          <div class="csv-browser-list"></div>
        </aside>
        <div class="csv-table-host">
          <div class="csv-empty-placeholder">
            Click any <code>.csv</code> file inside the <strong>Files</strong> (FileBrowser Quantum) panel, or click <strong>Browse</strong> / <strong>Open Local</strong> above to view it as a spreadsheet.
          </div>
        </div>
      </div>

      <div class="csv-status-bar">
        <span class="hint-text csv-status-text">Idle</span>
      </div>
    `;

    const root = this._element;
    this._browseBtn = root.querySelector(".csv-browse-btn");
    this._localInput = root.querySelector(".csv-local-input");
    this._reloadBtn = root.querySelector(".csv-reload-btn");
    this._delimSelect = root.querySelector(".csv-delim-select");
    this._searchInput = root.querySelector(".csv-search-input");
    this._colFiltersCheckbox = root.querySelector(".csv-col-filters-checkbox");
    this._exportBtn = root.querySelector(".csv-export-btn");
    this._fileLabel = root.querySelector(".csv-file-label");
    this._cellPreview = root.querySelector(".csv-cell-preview");
    this._cellRef = root.querySelector(".csv-cell-ref");
    this._cellVal = root.querySelector(".csv-cell-val");
    this._copyCellBtn = root.querySelector(".csv-copy-cell-btn");
    this._drawer = root.querySelector(".csv-browser-drawer");
    this._browserPathEl = root.querySelector(".csv-browser-path");
    this._browserListEl = root.querySelector(".csv-browser-list");
    this._browserUpBtn = root.querySelector(".csv-browser-up-btn");
    this._srcButtons = [...root.querySelectorAll(".csv-src-btn")];
    this._tableHost = root.querySelector(".csv-table-host");
    this._statusText = root.querySelector(".csv-status-text");

    this._selectedCellValue = "";

    this._browseBtn.addEventListener("click", () => {
      this._toggleBrowser(!this._browserOpen);
    });

    this._srcButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        const rootUrl = btn.dataset.root;
        this._browserSource = rootUrl;
        this._browserDir = rootUrl;
        this._syncSourceButtons();
        this._loadBrowserDirectory(rootUrl);
      });
    });

    this._browserUpBtn.addEventListener("click", () => {
      if (this._browserDir === this._browserSource) return;
      const trimmed = this._browserDir.replace(/\/+$/, "");
      const parent = `${trimmed.slice(0, trimmed.lastIndexOf("/") + 1)}`;
      if (parent.startsWith(this._browserSource)) {
        this._loadBrowserDirectory(parent);
      } else {
        this._loadBrowserDirectory(this._browserSource);
      }
    });

    this._localInput.addEventListener("change", async () => {
      const file = this._localInput.files && this._localInput.files[0];
      this._localInput.value = "";
      if (!file) return;
      try {
        const buf = await file.arrayBuffer();
        this._loadFromBuffer(buf, {
          name: file.name,
          displayPath: `Local/${file.name}`,
          url: null,
          size: file.size,
        });
      } catch (err) {
        this._store.notify(`Failed to read local file: ${err.message}`, true);
      }
    });

    this._reloadBtn.addEventListener("click", () => {
      if (this._currentFile && this._currentFile.url) {
        this._loadRemoteFile(this._currentFile);
      }
    });

    this._delimSelect.addEventListener("change", () => {
      this._delimiterMode = this._delimSelect.value;
      if (this._rawText) {
        this._rebuildTable();
      }
    });

    this._colFiltersCheckbox.addEventListener("change", () => {
      this._showHeaderFilters = Boolean(this._colFiltersCheckbox.checked);
      if (this._rawText) {
        this._rebuildTable();
      }
    });

    let searchTimer = null;
    this._searchInput.addEventListener("input", () => {
      if (searchTimer) clearTimeout(searchTimer);
      searchTimer = setTimeout(() => this._applyGlobalSearch(), 140);
    });

    this._exportBtn.addEventListener("click", () => {
      if (!this._table) return;
      const baseName = (this._currentFile?.name || "export.csv").replace(/\.csv$/i, "");
      const delim = this._detectedDelimiter || ";";
      this._table.download("csv", `${baseName}_view.csv`, { delimiter: delim });
    });

    this._copyCellBtn.addEventListener("click", async () => {
      if (!this._selectedCellValue) return;
      try {
        await navigator.clipboard.writeText(this._selectedCellValue);
        this._store.notify("Copied cell value to clipboard.");
      } catch {
        this._store.notify("Clipboard copy unavailable in this browser context.", true);
      }
    });

    this._unsubs.push(
      this._store.subscribe("open_csv", (fileDesc) => {
        if (fileDesc && fileDesc.url) {
          this._loadRemoteFile(fileDesc);
        }
      })
    );

    if (this._store.activeCsvFile && this._store.activeCsvFile.url) {
      this._loadRemoteFile(this._store.activeCsvFile);
    } else {
      this._toggleBrowser(true);
    }
  }

  _syncSourceButtons() {
    for (const btn of this._srcButtons) {
      btn.classList.toggle("is-active", btn.dataset.root === this._browserSource);
    }
  }

  _toggleBrowser(open) {
    this._browserOpen = open;
    this._drawer.classList.toggle("hidden", !open);
    this._browseBtn.classList.toggle("is-active", open);
    if (open) {
      this._syncSourceButtons();
      this._loadBrowserDirectory(this._browserDir);
    }
  }

  async _loadBrowserDirectory(dirUrl) {
    this._browserDir = dirUrl.endsWith("/") ? dirUrl : `${dirUrl}/`;
    const rel = this._browserDir.slice(this._browserSource.length) || "/";
    const rootLabel = this._browserSource.includes("/tmp/") ? "Tmp" : "Downloads";
    this._browserPathEl.textContent = `${rootLabel}/${rel.replace(/^\/+/, "")}`;
    this._browserUpBtn.disabled = this._browserDir === this._browserSource;
    this._browserListEl.innerHTML = '<div class="empty-state">Loading...</div>';

    try {
      const { dirs, files } = await listWebdavDirectory(this._browserDir);
      this._browserListEl.innerHTML = "";

      if (!dirs.length && !files.length) {
        this._browserListEl.innerHTML = '<div class="empty-state">No folders or CSV files here</div>';
        return;
      }

      for (const d of dirs) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "csv-browser-item csv-browser-dir";
        btn.textContent = `📁 ${d.name}/`;
        btn.addEventListener("click", () => this._loadBrowserDirectory(d.href));
        this._browserListEl.append(btn);
      }

      for (const f of files) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "csv-browser-item csv-browser-file";
        const sizeKb = f.size > 0 ? ` (${(f.size / 1024).toFixed(1)} KB)` : "";
        btn.textContent = `📄 ${f.name}${sizeKb}`;
        btn.title = f.name;
        btn.addEventListener("click", () => {
          const relPath = f.href.startsWith(this._browserSource)
            ? decodeURIComponent(f.href.slice(this._browserSource.length))
            : f.name;
          this._loadRemoteFile({
            url: f.href,
            name: f.name,
            source: rootLabel,
            relPath,
            displayPath: `${rootLabel}/${relPath}`,
            size: f.size,
          });
        });
        this._browserListEl.append(btn);
      }
    } catch (err) {
      this._browserListEl.innerHTML = `<div class="job-error">${err.message}</div>`;
    }
  }

  async _loadRemoteFile(fileDesc) {
    this._statusText.textContent = `Loading ${fileDesc.displayPath || fileDesc.name}...`;
    this._reloadBtn.disabled = true;
    try {
      const res = await fetch(fileDesc.url, { cache: "no-store" });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status} loading ${fileDesc.name}`);
      }
      const buf = await res.arrayBuffer();
      this._loadFromBuffer(buf, {
        ...fileDesc,
        size: buf.byteLength,
      });
      if (this._browserOpen) {
        this._toggleBrowser(false);
      }
    } catch (err) {
      this._statusText.textContent = `Error: ${err.message}`;
      this._store.notify(`Failed to load CSV: ${err.message}`, true);
      this._reloadBtn.disabled = !this._currentFile?.url;
    }
  }

  _loadFromBuffer(buffer, fileDesc) {
    const { text, encoding } = decodeCsvBuffer(buffer);
    this._currentFile = fileDesc;
    this._rawText = text;
    this._encoding = encoding;
    this._reloadBtn.disabled = !fileDesc.url;
    this._fileLabel.textContent = fileDesc.displayPath || fileDesc.name;
    this._fileLabel.title = fileDesc.displayPath || fileDesc.name;
    this._cellPreview.classList.add("hidden");
    this._selectedCellValue = "";
    this._searchInput.value = "";
    this._rebuildTable();
  }

  _destroyTable() {
    if (this._table) {
      try {
        this._table.destroy();
      } catch {
        // ignore destroy errors
      }
      this._table = null;
    }
  }

  _rebuildTable() {
    this._destroyTable();
    const { columns, rows, delimiter } = parseCsvText(this._rawText, this._delimiterMode);
    this._detectedDelimiter = delimiter;
    this._totalRows = rows.length;
    this._filteredRows = rows.length;
    this._totalCols = columns.length;

    this._tableHost.innerHTML = "";
    if (!columns.length) {
      this._tableHost.innerHTML = '<div class="csv-empty-placeholder">CSV file is empty.</div>';
      this._exportBtn.disabled = true;
      this._updateStatusBar();
      return;
    }

    const mount = document.createElement("div");
    mount.className = "csv-tabulator-mount";
    this._tableHost.append(mount);

    this._table = createCsvTabulator(mount, {
      columns,
      rows,
      showHeaderFilters: this._showHeaderFilters,
      onCellClick: ({ columnTitle, rowNum, value }) => {
        const strVal = value !== undefined && value !== null ? String(value) : "";
        this._selectedCellValue = strVal;
        this._cellRef.textContent = `R${rowNum} · ${columnTitle}`;
        this._cellVal.textContent = strVal || "(empty)";
        this._cellVal.title = strVal;
        this._cellPreview.classList.remove("hidden");
      },
      onDataFiltered: (count) => {
        this._filteredRows = count;
        this._updateStatusBar();
      },
    });

    this._exportBtn.disabled = false;
    if (this._searchInput.value.trim()) {
      this._applyGlobalSearch();
    }
    this._updateStatusBar();
  }

  _applyGlobalSearch() {
    if (!this._table) return;
    const query = this._searchInput.value.trim().toLowerCase();
    if (!query) {
      this._table.clearFilter(false);
      return;
    }
    this._table.setFilter((rowData) => {
      for (const [k, v] of Object.entries(rowData)) {
        if (k === "_rowNum") continue;
        if (String(v ?? "").toLowerCase().includes(query)) {
          return true;
        }
      }
      return false;
    });
  }

  _updateStatusBar() {
    if (!this._currentFile) {
      this._statusText.textContent = "Idle";
      return;
    }
    const delimLabel = this._detectedDelimiter === "\t" ? "TAB" : JSON.stringify(this._detectedDelimiter);
    const sizeKb =
      typeof this._currentFile.size === "number"
        ? `${(this._currentFile.size / 1024).toFixed(1)} KB`
        : "";
    const rowPart =
      this._filteredRows !== this._totalRows
        ? `${this._filteredRows.toLocaleString()} / ${this._totalRows.toLocaleString()} rows`
        : `${this._totalRows.toLocaleString()} rows`;
    this._statusText.textContent = [
      rowPart,
      `${this._totalCols} cols`,
      `Encoding: ${this._encoding}`,
      `Delimiter: ${delimLabel}`,
      sizeKb,
    ]
      .filter(Boolean)
      .join(" · ");
  }

  dispose() {
    this._destroyTable();
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
  }
}

const COMMON_TIMEZONES = [
  "Europe/Rome",
  "UTC",
  "Europe/London",
  "Europe/Berlin",
  "Europe/Paris",
  "Europe/Madrid",
  "Europe/Zurich",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Asia/Tokyo",
];

function formatScheduleDateTime(isoStr, timeZone) {
  if (!isoStr) return "—";
  try {
    return new Date(isoStr).toLocaleString("sv-SE", {
      timeZone: timeZone || undefined,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
  } catch {
    return isoStr;
  }
}

/**
 * Panel 8: APScheduler Configuration Manager (/app/files/scripts/schedule.yaml)
 * Supports timezone editing, creating/editing/deleting cron & at entries,
 * activating/deactivating entries, and reloading YAML from disk.
 */
export class SchedulerPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._editingId = null;
    this._busy = false;
    this._element = document.createElement("div");
    this._element.className = "dv-panel-fill scheduler-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    const now = new Date();
    const todayIso = now.toISOString().slice(0, 10);
    const pad = (n) => String(n).padStart(2, "0");
    const defaultTime = `${pad(now.getHours())}:${pad((now.getMinutes() + 5) % 60)}`;
    const tzDatalistId = `tz-list-${Math.random().toString(36).slice(2, 8)}`;
    const tzOptionsHtml = COMMON_TIMEZONES.map((tz) => `<option value="${tz}"></option>`).join("");

    this._element.innerHTML = `
      <div class="panel-toolbar scheduler-toolbar">
        <form class="sched-tz-form">
          <label class="inline-field" title="IANA timezone used for cron and at schedules">
            <span>Timezone</span>
            <input class="sched-tz-input" type="text" list="${tzDatalistId}" value="Europe/Rome" autocomplete="off" required>
            <datalist id="${tzDatalistId}">${tzOptionsHtml}</datalist>
          </label>
          <button class="btn btn-secondary btn-sm sched-tz-save-btn" type="submit">Save TZ</button>
        </form>
        <div class="panel-toolbar-right">
          <button class="btn btn-secondary btn-sm sched-reload-btn" type="button" title="Reload /app/files/scripts/schedule.yaml from disk">Reload YAML</button>
          <button class="btn btn-secondary btn-sm sched-refresh-btn" type="button" title="Refresh schedule list">Refresh</button>
        </div>
      </div>

      <div class="dv-panel-scroll">
        <div class="panel-inner scheduler-body">
          <section class="panel-section sched-form-section">
            <div class="section-head">
              <h3 class="sched-form-title">New Schedule</h3>
              <button class="btn btn-secondary btn-sm sched-cancel-edit-btn hidden" type="button">Cancel Edit</button>
            </div>
            <form class="sched-entry-form">
              <div class="sched-form-row">
                <label class="inline-field">
                  <span>Type</span>
                  <select class="toolbar-select sched-type-select">
                    <option value="cron" selected>Cron (recurring)</option>
                    <option value="at">At (one-shot)</option>
                  </select>
                </label>

                <label class="inline-field grow-field sched-cron-wrap" title="5-field crontab: minute hour day month day_of_week">
                  <span>Cron Expr</span>
                  <input class="sched-cron-input" type="text" placeholder="e.g. */10 * * * * or 0 7 * * 1-5" autocomplete="off">
                </label>

                <div class="sched-at-wrap hidden">
                  <label class="inline-field">
                    <span>Date</span>
                    <input class="sched-at-date" type="date" value="${todayIso}">
                  </label>
                  <label class="inline-field">
                    <span>Time</span>
                    <input class="sched-at-time" type="time" value="${defaultTime}">
                  </label>
                </div>
              </div>

              <div class="sched-form-row">
                <label class="inline-field grow-field" title="Select a *.cmds file from /app/files/scripts">
                  <span>Script (.cmds)</span>
                  <select class="toolbar-select sched-file-select"></select>
                </label>
                <label class="inline-field checkbox-field" title="Whether this schedule is enabled">
                  <input class="sched-active-checkbox" type="checkbox" checked>
                  <span>Active</span>
                </label>
                <label class="inline-field checkbox-field" title="Validate the .cmds file syntax before saving">
                  <input class="sched-validate-checkbox" type="checkbox" checked>
                  <span>Validate script</span>
                </label>
                <button class="btn btn-primary btn-sm sched-submit-btn" type="submit">Add Schedule</button>
              </div>
              <div class="hint-text sched-form-hint">Cron fields: <code>minute hour day month day_of_week</code> (e.g. <code>*/10 * * * *</code> = every 10 min, <code>0 7 * * 1-5</code> = Mon-Fri 07:00).</div>
            </form>
          </section>

          <section class="panel-section sched-load-errors hidden">
            <div class="section-head">
              <h3>Config Load Warnings</h3>
            </div>
            <ul class="sched-errors-list"></ul>
          </section>

          <section class="panel-section">
            <div class="section-head">
              <h3>Schedules (<span class="sched-count">0</span>)</h3>
              <code class="sched-config-path">/app/files/scripts/schedule.yaml</code>
            </div>
            <ul class="sched-list"></ul>
          </section>
        </div>
      </div>
    `;

    const root = this._element;
    this._tzForm = root.querySelector(".sched-tz-form");
    this._tzInput = root.querySelector(".sched-tz-input");
    this._tzSaveBtn = root.querySelector(".sched-tz-save-btn");
    this._reloadBtn = root.querySelector(".sched-reload-btn");
    this._refreshBtn = root.querySelector(".sched-refresh-btn");
    this._formSection = root.querySelector(".sched-form-section");
    this._formTitle = root.querySelector(".sched-form-title");
    this._cancelEditBtn = root.querySelector(".sched-cancel-edit-btn");
    this._entryForm = root.querySelector(".sched-entry-form");
    this._typeSelect = root.querySelector(".sched-type-select");
    this._cronWrap = root.querySelector(".sched-cron-wrap");
    this._cronInput = root.querySelector(".sched-cron-input");
    this._atWrap = root.querySelector(".sched-at-wrap");
    this._atDate = root.querySelector(".sched-at-date");
    this._atTime = root.querySelector(".sched-at-time");
    this._fileSelect = root.querySelector(".sched-file-select");
    this._activeCheckbox = root.querySelector(".sched-active-checkbox");
    this._validateCheckbox = root.querySelector(".sched-validate-checkbox");
    this._submitBtn = root.querySelector(".sched-submit-btn");
    this._loadErrorsSection = root.querySelector(".sched-load-errors");
    this._loadErrorsList = root.querySelector(".sched-errors-list");
    this._countEl = root.querySelector(".sched-count");
    this._configPathEl = root.querySelector(".sched-config-path");
    this._listEl = root.querySelector(".sched-list");

    this._syncTypeInputs();

    this._typeSelect.addEventListener("change", () => this._syncTypeInputs());

    this._cancelEditBtn.addEventListener("click", () => this._exitEditMode());

    this._tzForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const tz = this._tzInput.value.trim();
      if (!tz || this._busy) return;
      this._setBusy(true);
      try {
        await this._store.updateScheduleTimezone(tz);
      } catch (err) {
        this._store.notify(`Timezone update failed: ${err.message}`, true);
      } finally {
        this._setBusy(false);
      }
    });

    this._reloadBtn.addEventListener("click", async () => {
      if (this._busy) return;
      this._setBusy(true);
      try {
        await this._store.reloadSchedules();
      } finally {
        this._setBusy(false);
      }
    });

    this._refreshBtn.addEventListener("click", async () => {
      if (this._busy) return;
      this._setBusy(true);
      try {
        await this._store.fetchSchedules();
      } finally {
        this._setBusy(false);
      }
    });

    this._entryForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (this._busy) return;

      const type = this._typeSelect.value;
      const file = this._fileSelect.value.trim();
      const active = Boolean(this._activeCheckbox.checked);
      const validateScript = Boolean(this._validateCheckbox.checked);

      if (!file) {
        this._store.notify("Select a *.cmds script file from /app/files/scripts first.", true);
        return;
      }

      const payload = { type, file, active };
      if (type === "cron") {
        const expr = this._cronInput.value.trim();
        if (!expr) {
          this._store.notify("Cron expression is required (5 fields, e.g. */10 * * * *).", true);
          return;
        }
        payload["cron-expr"] = expr;
      } else {
        const d = this._atDate.value.trim();
        const t = this._atTime.value.trim().slice(0, 5);
        if (!d || !t) {
          this._store.notify("Both Date and Time are required for 'at' schedules.", true);
          return;
        }
        payload.datetime = `${d} ${t}`;
      }

      this._setBusy(true);
      try {
        if (this._editingId) {
          await this._store.updateSchedule(this._editingId, payload, validateScript);
          this._exitEditMode();
        } else {
          await this._store.addSchedule(payload, validateScript);
          if (type === "cron") {
            this._cronInput.value = "";
          }
        }
      } catch (err) {
        this._store.notify(`Save schedule failed: ${err.message}`, true);
      } finally {
        this._setBusy(false);
      }
    });

    const onSchedules = (state) => this._render(state);
    this._unsubs.push(this._store.subscribe("schedules", onSchedules));
    this._render(this._store.schedulesState);
    this._store.fetchSchedules();
  }

  _setBusy(busy) {
    this._busy = busy;
    this._tzSaveBtn.disabled = busy;
    this._reloadBtn.disabled = busy;
    this._refreshBtn.disabled = busy;
    this._submitBtn.disabled = busy;
  }

  _syncTypeInputs() {
    const isCron = this._typeSelect.value === "cron";
    this._cronWrap.classList.toggle("hidden", !isCron);
    this._atWrap.classList.toggle("hidden", isCron);
  }

  _enterEditMode(entry) {
    this._editingId = entry.id;
    this._formSection.classList.add("is-editing");
    this._formTitle.textContent = `Edit Schedule (${entry.id})`;
    this._submitBtn.textContent = "Save Changes";
    this._cancelEditBtn.classList.remove("hidden");

    this._typeSelect.value = entry.type;
    this._syncTypeInputs();

    if (entry.type === "cron") {
      this._cronInput.value = entry["cron-expr"] || "";
    } else if (entry.datetime) {
      const [d, t] = String(entry.datetime).split(" ");
      if (d) this._atDate.value = d;
      if (t) this._atTime.value = t.slice(0, 5);
    }

    // Ensure the entry's file is selectable even if temporarily missing
    if (entry.file && ![...this._fileSelect.options].some((o) => o.value === entry.file)) {
      const opt = document.createElement("option");
      opt.value = entry.file;
      opt.textContent = `${entry.file} (missing)`;
      this._fileSelect.append(opt);
    }
    this._fileSelect.value = entry.file || "";
    this._activeCheckbox.checked = Boolean(entry.active);

    this._formSection.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  _exitEditMode() {
    this._editingId = null;
    this._formSection.classList.remove("is-editing");
    this._formTitle.textContent = "New Schedule";
    this._submitBtn.textContent = "Add Schedule";
    this._cancelEditBtn.classList.add("hidden");
    this._activeCheckbox.checked = true;
  }

  _populateScriptSelect(scripts) {
    const prevValue = this._fileSelect.value;
    this._fileSelect.innerHTML = "";
    if (!scripts.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No *.cmds files found in /app/files/scripts";
      this._fileSelect.append(opt);
      return;
    }
    for (const fname of scripts) {
      const opt = document.createElement("option");
      opt.value = fname;
      opt.textContent = fname;
      this._fileSelect.append(opt);
    }
    if (prevValue && scripts.includes(prevValue)) {
      this._fileSelect.value = prevValue;
    }
  }

  _render(state) {
    if (!state) return;

    if (state.timezone && document.activeElement !== this._tzInput) {
      this._tzInput.value = state.timezone;
    }
    if (state.config_path) {
      this._configPathEl.textContent = state.config_path;
    }

    this._populateScriptSelect(state.available_scripts || []);

    const loadErrors = Array.isArray(state.load_errors) ? state.load_errors : [];
    this._loadErrorsList.innerHTML = "";
    this._loadErrorsSection.classList.toggle("hidden", loadErrors.length === 0);
    for (const msg of loadErrors) {
      const li = document.createElement("li");
      li.className = "job-error";
      li.textContent = msg;
      this._loadErrorsList.append(li);
    }

    const schedules = Array.isArray(state.schedules) ? state.schedules : [];
    this._countEl.textContent = String(schedules.length);
    this._listEl.innerHTML = "";

    if (state.error && schedules.length === 0) {
      const li = document.createElement("li");
      li.className = "job-error";
      li.textContent = `Error loading schedules: ${state.error}`;
      this._listEl.append(li);
      return;
    }

    if (!schedules.length) {
      const empty = document.createElement("li");
      empty.className = "empty-state";
      empty.textContent = "No schedules configured yet. Add one above to get started.";
      this._listEl.append(empty);
      return;
    }

    for (const entry of schedules) {
      this._listEl.append(this._createScheduleRow(entry, state.timezone));
    }
  }

  _createScheduleRow(entry, timeZone) {
    const li = document.createElement("li");
    li.className = `sched-item${entry.active ? "" : " is-inactive"}${this._editingId === entry.id ? " is-editing" : ""}`;
    li.dataset.scheduleId = entry.id;

    const main = document.createElement("div");
    main.className = "sched-item-main";

    const topRow = document.createElement("div");
    topRow.className = "sched-item-head";

    const toggleLabel = document.createElement("label");
    toggleLabel.className = "sched-toggle-wrap";
    toggleLabel.title = entry.active ? "Deactivate schedule" : "Activate schedule";
    const toggleCb = document.createElement("input");
    toggleCb.type = "checkbox";
    toggleCb.className = "sched-active-toggle";
    toggleCb.checked = Boolean(entry.active);
    toggleCb.addEventListener("change", async () => {
      const desired = Boolean(toggleCb.checked);
      toggleCb.disabled = true;
      try {
        await this._store.setScheduleActive(entry.id, desired);
      } catch (err) {
        toggleCb.checked = !desired;
        this._store.notify(`Toggle failed: ${err.message}`, true);
      } finally {
        toggleCb.disabled = false;
      }
    });
    toggleLabel.append(toggleCb);

    const typeBadge = document.createElement("span");
    typeBadge.className = `status-badge sched-type-${entry.type}`;
    typeBadge.textContent = entry.type;

    const specCode = document.createElement("code");
    specCode.className = "sched-spec-code";
    specCode.textContent = entry.type === "cron" ? entry["cron-expr"] : entry.datetime;

    const fileSpan = document.createElement("span");
    fileSpan.className = "sched-file-name";
    fileSpan.textContent = entry.file;

    const stateBadge = document.createElement("span");
    if (entry.scheduled) {
      stateBadge.className = "status-badge status-completed";
      stateBadge.textContent = "scheduled";
    } else if (!entry.active) {
      stateBadge.className = "status-badge status-cancelled";
      stateBadge.textContent = "paused";
    } else {
      stateBadge.className = "status-badge status-queued";
      stateBadge.textContent = "expired";
    }

    topRow.append(toggleLabel, typeBadge, specCode, fileSpan, stateBadge);
    main.append(topRow);

    const meta = document.createElement("div");
    meta.className = "job-meta";
    const nextRunText = entry.next_run_time
      ? `Next run: ${formatScheduleDateTime(entry.next_run_time, timeZone)} (${timeZone})`
      : entry.active
        ? "Not scheduled (past datetime)"
        : "Inactive";
    meta.textContent = `id=${entry.id} · ${nextRunText}`;
    main.append(meta);

    const actions = document.createElement("div");
    actions.className = "sched-item-actions";

    const editBtn = document.createElement("button");
    editBtn.type = "button";
    editBtn.className = "btn btn-secondary btn-sm sched-edit-btn";
    editBtn.textContent = "Edit";
    editBtn.addEventListener("click", () => this._enterEditMode(entry));

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-danger btn-sm sched-delete-btn";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      delBtn.disabled = true;
      try {
        if (this._editingId === entry.id) {
          this._exitEditMode();
        }
        await this._store.deleteSchedule(entry.id);
      } catch (err) {
        delBtn.disabled = false;
        this._store.notify(`Delete failed: ${err.message}`, true);
      }
    });

    actions.append(editBtn, delBtn);
    li.append(main, actions);
    return li;
  }

  dispose() {
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
  }
}

/**
 * Watermark shown when the workspace has no open panels.
 */
export class WorkspaceWatermark {
  constructor({ onAddPanel, onResetLayout }) {
    this._onAddPanel = onAddPanel;
    this._onResetLayout = onResetLayout;
    this._element = document.createElement("div");
    this._element.className = "workspace-watermark";
  }

  get element() {
    return this._element;
  }

  init() {
    this._element.innerHTML = `
      <div class="watermark-card">
        <h2>Workspace Empty</h2>
        <p class="hint-text">Add panels from the top layout toolbar or quick-add below to build your tab &amp; split layout.</p>
        <div class="btn-row watermark-actions">
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="commands">+ Commands</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="queue">+ Queue &amp; Status</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="logs">+ Live Logs</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="novnc">+ noVNC</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="script">+ Command Script</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="files">+ Files</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="csv">+ CSV Viewer</button>
          <button class="btn btn-secondary btn-sm" type="button" data-open-panel="scheduler">+ Scheduler</button>
        </div>
        <div class="watermark-footer">
          <button class="btn btn-primary btn-sm watermark-reset-btn" type="button">Restore Default Layout</button>
        </div>
      </div>
    `;

    this._element.querySelectorAll("[data-open-panel]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._onAddPanel(btn.dataset.openPanel);
      });
    });

    this._element.querySelector(".watermark-reset-btn").addEventListener("click", () => {
      this._onResetLayout();
    });
  }
}
