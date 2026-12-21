import {
  buildDateRange,
  formatDuration,
  formatParams,
  formatTime,
} from "./store.js";

const LOG_FILTERS_STORAGE_KEY = "mex_puppet_log_filters_v1";
const ALL_LOG_LEVELS = ["debug", "info", "warn", "error", "fatal"];
const MAX_RENDERED_LOGS = 600;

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
};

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
 * Panel 1: Enqueue Commands (all command-producing actions including folder & retry commands)
 */
export class CommandsPanel {
  constructor(store) {
    this._store = store;
    this._unsubs = [];
    this._element = document.createElement("div");
    this._element.className = "dv-panel-scroll commands-panel";
  }

  get element() {
    return this._element;
  }

  init() {
    const now = new Date();
    const todayIso = now.toISOString().slice(0, 10);
    const currentYear = String(now.getFullYear());

    this._element.innerHTML = `
      <div class="panel-inner">
        <section class="panel-section">
          <div class="section-head">
            <h3>Session</h3>
            <span class="hint-text">Queued automatically when busy</span>
          </div>
          <div class="btn-row">
            <button class="btn btn-secondary" type="button" data-cmd="reopen_browser">Reopen Browser</button>
            <button class="btn btn-primary" type="button" data-cmd="open_login">Open</button>
            <button class="btn btn-success" type="button" data-cmd="login">Login</button>
            <button class="btn btn-danger" type="button" data-cmd="logout">Logout</button>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Folder &amp; Retry Settings</h3>
          </div>
          <form class="cmd-form subdir-form">
            <label class="inline-field grow-field">
              <span>Folder</span>
              <input
                class="subdir-input"
                type="text"
                placeholder="e.g. 2026-12-17 or batch/weekly"
                autocomplete="off"
                required
              >
            </label>
            <button class="btn btn-primary btn-sm" type="submit">Set Folder</button>
            <button class="btn btn-secondary btn-sm reset-dir-btn" type="button">Reset Today</button>
          </form>
          <form class="cmd-form cmd-subrow retry-form">
            <label class="inline-field">
              <span>Retry attempts</span>
              <input
                class="retry-attempts-input"
                type="number"
                min="1"
                step="1"
                value="1"
                required
              >
            </label>
            <button class="btn btn-primary btn-sm" type="submit">Set Retries</button>
          </form>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Company Year &amp; Inventory Export</h3>
          </div>
          <div class="btn-row">
            <label class="inline-field">
              <span>Anno</span>
              <input class="choose-year-input" type="number" min="1900" max="2100" step="1" value="${currentYear}">
            </label>
            <button class="btn btn-primary choose-year-btn" type="button">Scegli Anno</button>
          </div>
          <div class="btn-row cmd-subrow">
            <label class="inline-field">
              <span>Data rif.</span>
              <input class="inv-date-input" type="date" value="${todayIso}">
            </label>
            <button class="btn btn-primary export-inv-btn" type="button">Esporta Inventario</button>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Batch Inventory Export</h3>
            <span class="hint-text">Inclusive date range</span>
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
            <button class="btn btn-primary batch-enqueue-btn" type="submit">Enqueue Batch</button>
          </form>
          <div class="batch-preview"></div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Warehouse Journal Export</h3>
            <span class="hint-text">Single day or full month</span>
          </div>
          <form class="cmd-form journal-form">
            <label class="inline-field">
              <span>Data rif.</span>
              <input class="journal-date-input" type="date" value="${todayIso}">
            </label>
            <label class="inline-field checkbox-field">
              <input class="journal-all-month-input" type="checkbox">
              <span>Tutto il mese</span>
            </label>
            <button class="btn btn-primary export-journal-btn" type="submit">Esporta Giornale</button>
          </form>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>CSV Archives</h3>
          </div>
          <div class="btn-row">
            <button class="btn btn-secondary" type="button" data-cmd="export_archivi_articoli">Articoli</button>
            <button class="btn btn-secondary" type="button" data-cmd="export_archivi_alias">Alias</button>
            <button class="btn btn-secondary" type="button" data-cmd="export_archivi_fornitori">Fornitori</button>
            <button class="btn btn-secondary" type="button" data-cmd="export_articles_nature">Nature Art.</button>
            <button class="btn btn-secondary" type="button" data-cmd="export_articles_categories">Cat. Art.</button>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Reports &amp; Delivery</h3>
          </div>
          <div class="btn-row">
            <button class="btn btn-accent" type="button" data-cmd="generate_xlsx_files">Weekly XLSX</button>
            <button class="btn btn-accent" type="button" data-cmd="send_reports">Send Telegram</button>
          </div>
        </section>

        <section class="panel-section">
          <div class="section-head">
            <h3>Utility &amp; Flow Control</h3>
          </div>
          <form class="btn-row telegram-msg-form">
            <input
              class="telegram-msg-input"
              type="text"
              placeholder="Telegram message..."
              maxlength="4096"
              autocomplete="off"
              required
            >
            <button class="btn btn-accent" type="submit">Send Message</button>
          </form>
          <form class="btn-row cmd-subrow clear-on-err-form">
            <label class="inline-field">
              <span>Count</span>
              <input
                class="clear-on-err-count-input"
                type="number"
                step="1"
                value="0"
                required
              >
            </label>
            <button class="btn btn-secondary" type="submit">Clear Queue on Error</button>
            <span class="hint-text">&gt;0 remove N &middot; 0 all &middot; &lt;0 keep |N|</span>
          </form>
          <div class="btn-row cmd-subrow">
            <button class="btn btn-secondary" type="button" data-cmd="clear_tmp_dir">Clear Tmp</button>
            <span class="hint-text">Empty <code>/tmp/mex-puppet</code> (WebDAV tmp)</span>
          </div>
        </section>
      </div>
    `;

    const root = this._element;
    const subdirForm = root.querySelector(".subdir-form");
    const subdirInput = root.querySelector(".subdir-input");
    const resetDirBtn = root.querySelector(".reset-dir-btn");
    const retryForm = root.querySelector(".retry-form");
    const retryAttemptsInput = root.querySelector(".retry-attempts-input");
    const chooseYearInput = root.querySelector(".choose-year-input");
    const chooseYearBtn = root.querySelector(".choose-year-btn");
    const invDateInput = root.querySelector(".inv-date-input");
    const exportInvBtn = root.querySelector(".export-inv-btn");
    const batchForm = root.querySelector(".batch-form");
    const batchFromDate = root.querySelector(".batch-from-date");
    const batchToDate = root.querySelector(".batch-to-date");
    const batchStepDays = root.querySelector(".batch-step-days");
    const batchEnqueueBtn = root.querySelector(".batch-enqueue-btn");
    const batchPreview = root.querySelector(".batch-preview");
    const journalForm = root.querySelector(".journal-form");
    const journalDateInput = root.querySelector(".journal-date-input");
    const journalAllMonthInput = root.querySelector(".journal-all-month-input");
    const telegramMsgForm = root.querySelector(".telegram-msg-form");
    const telegramMsgInput = root.querySelector(".telegram-msg-input");
    const clearOnErrForm = root.querySelector(".clear-on-err-form");
    const clearOnErrCountInput = root.querySelector(".clear-on-err-count-input");

    const syncRuntimeDefaults = (state) => {
      if (!state) return;
      if (state.download_subdir && document.activeElement !== subdirInput) {
        subdirInput.value = state.download_subdir;
      }
      if (
        typeof state.retry_attempts === "number" &&
        document.activeElement !== retryAttemptsInput
      ) {
        retryAttemptsInput.value = String(state.retry_attempts);
      }
    };

    syncRuntimeDefaults(this._store.runtimeState);
    this._unsubs.push(this._store.subscribe("state", syncRuntimeDefaults));

    root.querySelectorAll("[data-cmd]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._store.sendCommand(btn.dataset.cmd, {});
      });
    });

    subdirForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const subdir = subdirInput.value.trim();
      if (!subdir) return;
      this._store.sendCommand("set_download_subdir", { subdir });
    });

    resetDirBtn.addEventListener("click", () => {
      this._store.sendCommand("reset_download_dir", {});
    });

    retryForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const raw = retryAttemptsInput.value.trim();
      const parsed = Number.parseInt(raw, 10);
      if (!Number.isInteger(parsed) || parsed < 1 || String(parsed) !== raw) {
        this._store.notify("Retry attempts must be a positive integer (>= 1).", true);
        return;
      }
      this._store.sendCommand("set_retry_attempts", { retry_attempts: parsed });
    });

    chooseYearBtn.addEventListener("click", () => {
      const raw = chooseYearInput.value.trim();
      if (!raw) {
        this._store.sendCommand("choose_year", {});
        return;
      }
      const parsed = Number.parseInt(raw, 10);
      if (!Number.isInteger(parsed) || parsed < 1900 || parsed > 2100 || String(parsed) !== raw) {
        this._store.notify("Anno must be a 4-digit integer between 1900 and 2100.", true);
        return;
      }
      this._store.sendCommand("choose_year", { year: parsed });
    });

    exportInvBtn.addEventListener("click", () => {
      const refDate = invDateInput.value.trim();
      this._store.sendCommand("export_inventario", refDate ? { ref_date: refDate } : {});
    });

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

    journalForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const refDate = journalDateInput.value.trim();
      const allMonth = Boolean(journalAllMonthInput.checked);
      const params = { all_month: allMonth };
      if (refDate) {
        params.ref_date = refDate;
      }
      this._store.sendCommand("export_warehouse_journal", params);
    });

    telegramMsgForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const message = telegramMsgInput.value;
      if (!message.trim()) {
        this._store.notify("Telegram message must not be empty.", true);
        return;
      }
      if (message.length > 4096) {
        this._store.notify("Telegram message must not exceed 4096 characters.", true);
        return;
      }
      if (this._store.sendCommand("send_telegram_message", { message })) {
        telegramMsgInput.value = "";
      }
    });

    clearOnErrForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const raw = clearOnErrCountInput.value.trim();
      if (!/^[+-]?\d+$/.test(raw)) {
        this._store.notify("Count must be an integer (>0 remove N, 0 all, <0 keep |N|).", true);
        return;
      }
      const count = Number.parseInt(raw, 10);
      this._store.sendCommand("clear_queue_on_error", { count });
    });
  }

  dispose() {
    for (const unsub of this._unsubs) {
      unsub();
    }
    this._unsubs = [];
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
              <span class="status-label">Base Folder</span>
              <code class="status-value base-dir-text">—</code>
            </div>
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
    this._baseDirEl = root.querySelector(".base-dir-text");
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
      this._baseDirEl.textContent = state.base_download_dir || "—";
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
