const MAX_LOG_ENTRIES = 600;

export function formatTime(isoStr) {
  if (!isoStr) return "";
  try {
    return new Date(isoStr).toLocaleTimeString("it-IT", { hour12: false });
  } catch {
    return isoStr;
  }
}

export function formatDuration(startIso, endIso) {
  if (!startIso) return "";
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  const secs = Math.max(0, Math.floor((end - start) / 1000));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

export function formatParams(params) {
  if (!params || typeof params !== "object") return "";
  const entries = Object.entries(params).filter(
    ([, v]) => v !== null && v !== undefined && v !== ""
  );
  if (!entries.length) return "";
  return entries
    .map(([k, v]) => {
      const str = String(v);
      const display = str.length > 60 ? `${str.slice(0, 57)}...` : str;
      return `${k}=${display}`;
    })
    .join(", ");
}

export function buildDateRange(fromStr, toStr, stepDays) {
  const isoPattern = /^(\d{4})-(\d{2})-(\d{2})$/;
  const mFrom = isoPattern.exec(fromStr);
  const mTo = isoPattern.exec(toStr);
  if (!mFrom || !mTo) {
    return { error: "Select valid From and To dates." };
  }
  if (!Number.isInteger(stepDays) || stepDays < 1) {
    return { error: "Step (days) must be a positive integer (>= 1)." };
  }
  const startMs = Date.UTC(Number(mFrom[1]), Number(mFrom[2]) - 1, Number(mFrom[3]));
  const endMs = Date.UTC(Number(mTo[1]), Number(mTo[2]) - 1, Number(mTo[3]));
  if (startMs > endMs) {
    return { error: `From date (${fromStr}) must be on or before To date (${toStr}).` };
  }
  const dayMs = 24 * 60 * 60 * 1000;
  const dates = [];
  for (let ms = startMs; ms <= endMs; ms += stepDays * dayMs) {
    dates.push(new Date(ms).toISOString().slice(0, 10));
  }
  return { dates };
}

export class ControlStore {
  constructor() {
    this._listeners = new Map();
    this._ws = null;
    this._reconnectDelayMs = 1000;
    this._requestCounter = 0;
    this._started = false;

    this.wsStatus = {
      label: "WS: Connecting...",
      cssClass: "pill-warn",
      connected: false,
    };
    this.health = {
      label: "Health: Checking...",
      cssClass: "pill-muted",
      data: null,
    };
    this.runtimeState = {
      base_download_dir: "",
      download_dir: "",
      download_subdir: "",
      retry_attempts: 1,
    };
    this.queue = {
      current: null,
      pending: [],
      history: [],
    };
    this.logs = [];
    this.commandCatalog = {
      categories: [],
      commands: [],
      loading: true,
      error: null,
    };
    this.schedulesState = {
      timezone: "Europe/Rome",
      config_path: "",
      schedules: [],
      available_scripts: [],
      load_errors: [],
      loading: false,
      error: null,
    };
  }

  subscribe(eventName, handler) {
    if (!this._listeners.has(eventName)) {
      this._listeners.set(eventName, new Set());
    }
    const set = this._listeners.get(eventName);
    set.add(handler);
    return () => set.delete(handler);
  }

  _emit(eventName, payload) {
    const set = this._listeners.get(eventName);
    if (!set) return;
    for (const handler of set) {
      try {
        handler(payload);
      } catch (err) {
        console.error(`Store listener error (${eventName}):`, err);
      }
    }
  }

  notify(message, isError = false) {
    this._emit("feedback", { message, isError });
  }

  isWsOpen() {
    return Boolean(this._ws && this._ws.readyState === WebSocket.OPEN);
  }

  sendCommand(cmd, params = {}, requestPrefix = "ui") {
    if (!this.isWsOpen()) {
      this.notify("WebSocket is not connected yet.", true);
      return false;
    }
    this._requestCounter += 1;
    const payload = {
      type: "command",
      request_id: `${requestPrefix}-${this._requestCounter}`,
      cmd,
      params,
    };
    this._ws.send(JSON.stringify(payload));
    return true;
  }

  async cancelJob(jobId) {
    try {
      const res = await fetch(`/api/queue/${encodeURIComponent(jobId)}`, {
        method: "DELETE",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      this.notify(`Removed queued command ${jobId}`);
    } catch (err) {
      this.notify(`Remove failed: ${err.message}`, true);
    }
  }

  async clearPendingQueue() {
    try {
      const res = await fetch("/api/queue", { method: "DELETE" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      this.notify(`Cleared ${data.cancelled_count ?? 0} queued command(s)`);
    } catch (err) {
      this.notify(`Clear queue failed: ${err.message}`, true);
    }
  }

  async clearHistory() {
    try {
      const res = await fetch("/api/queue/history", { method: "DELETE" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      this.notify(`Cleared ${data.cleared_count ?? 0} history item(s)`);
    } catch (err) {
      this.notify(`Clear history failed: ${err.message}`, true);
    }
  }

  async validateScript(script) {
    const res = await fetch("/api/script/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ script }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return {
      valid: Boolean(data.valid),
      command_count: data.command_count ?? 0,
      resolved_variables: data.resolved_variables || {},
      errors: Array.isArray(data.errors) ? data.errors : [],
    };
  }

  _extractApiError(data, status) {
    if (!data || typeof data !== "object") return `HTTP ${status}`;
    const detail = data.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          const loc = Array.isArray(item.loc) ? item.loc.slice(1).join(".") : "";
          return loc ? `${loc}: ${item.msg}` : item.msg;
        })
        .filter(Boolean)
        .join("; ");
    }
    if (detail && typeof detail === "object") {
      if (Array.isArray(detail.errors) && detail.errors.length) {
        const errs = detail.errors
          .map((e) => (e.line ? `line ${e.line}: ${e.message}` : e.message))
          .join("; ");
        return detail.message ? `${detail.message} (${errs})` : errs;
      }
      if (detail.message) return String(detail.message);
    }
    return `HTTP ${status}`;
  }

  _setSchedulesState(partial) {
    this.schedulesState = {
      ...this.schedulesState,
      ...partial,
    };
    this._emit("schedules", this.schedulesState);
    return this.schedulesState;
  }

  async fetchSchedules() {
    this._setSchedulesState({ loading: true, error: null });
    try {
      const res = await fetch("/api/schedules", { cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(this._extractApiError(data, res.status));
      }
      return this._setSchedulesState({
        timezone: data.timezone || "Europe/Rome",
        config_path: data.config_path || "",
        schedules: Array.isArray(data.schedules) ? data.schedules : [],
        available_scripts: Array.isArray(data.available_scripts) ? data.available_scripts : [],
        load_errors: Array.isArray(data.load_errors) ? data.load_errors : [],
        loading: false,
        error: null,
      });
    } catch (err) {
      return this._setSchedulesState({
        loading: false,
        error: err.message || "Failed to load schedules",
      });
    }
  }

  async reloadSchedules() {
    this._setSchedulesState({ loading: true, error: null });
    try {
      const res = await fetch("/api/schedules/reload", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(this._extractApiError(data, res.status));
      }
      this._setSchedulesState({
        timezone: data.timezone || "Europe/Rome",
        config_path: data.config_path || "",
        schedules: Array.isArray(data.schedules) ? data.schedules : [],
        available_scripts: Array.isArray(data.available_scripts) ? data.available_scripts : [],
        load_errors: Array.isArray(data.load_errors) ? data.load_errors : [],
        loading: false,
        error: null,
      });
      this.notify(`Reloaded ${this.schedulesState.schedules.length} schedule(s) from disk.`);
      return true;
    } catch (err) {
      this._setSchedulesState({ loading: false, error: err.message });
      this.notify(`Reload schedules failed: ${err.message}`, true);
      return false;
    }
  }

  async addSchedule(payload, validateScript = true) {
    const url = `/api/schedules?validate_script=${validateScript ? "true" : "false"}`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(this._extractApiError(data, res.status));
    }
    await this.fetchSchedules();
    this.notify(`Added schedule '${data.id}' (${data.file}).`);
    return data;
  }

  async updateSchedule(scheduleId, payload, validateScript = true) {
    const url = `/api/schedules/${encodeURIComponent(scheduleId)}?validate_script=${validateScript ? "true" : "false"}`;
    const res = await fetch(url, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(this._extractApiError(data, res.status));
    }
    await this.fetchSchedules();
    this.notify(`Updated schedule (${data.file}).`);
    return data;
  }

  async setScheduleActive(scheduleId, active) {
    const res = await fetch(`/api/schedules/${encodeURIComponent(scheduleId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active: Boolean(active) }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(this._extractApiError(data, res.status));
    }
    await this.fetchSchedules();
    this.notify(`Schedule '${data.id}' ${data.active ? "activated" : "deactivated"}.`);
    return data;
  }

  async deleteSchedule(scheduleId) {
    const res = await fetch(`/api/schedules/${encodeURIComponent(scheduleId)}`, {
      method: "DELETE",
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(this._extractApiError(data, res.status));
    }
    await this.fetchSchedules();
    this.notify(`Deleted schedule '${scheduleId}'.`);
    return data;
  }

  async updateScheduleTimezone(timezone) {
    const res = await fetch("/api/schedules/timezone", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ timezone }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(this._extractApiError(data, res.status));
    }
    this._setSchedulesState({
      timezone: data.timezone || timezone,
      config_path: data.config_path || "",
      schedules: Array.isArray(data.schedules) ? data.schedules : [],
      available_scripts: Array.isArray(data.available_scripts) ? data.available_scripts : [],
      load_errors: Array.isArray(data.load_errors) ? data.load_errors : [],
      loading: false,
      error: null,
    });
    this.notify(`Scheduler timezone updated to '${this.schedulesState.timezone}'.`);
    return data;
  }

  async enqueueScript(script) {
    const res = await fetch("/api/script/enqueue", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ script }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.status === 422) {
      return {
        ok: false,
        enqueued_count: 0,
        errors: Array.isArray(data.errors) ? data.errors : [],
      };
    }
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return {
      ok: true,
      enqueued_count: data.enqueued_count ?? 0,
      errors: [],
    };
  }

  clearLogs() {
    this.logs = [];
    this._emit("logs_reset", this.logs);
  }

  _setWsStatus(label, cssClass, connected) {
    this.wsStatus = { label, cssClass, connected };
    this._emit("ws", this.wsStatus);
  }

  _updateRuntimeState(partial) {
    if (!partial || typeof partial !== "object") return;
    let changed = false;
    if (partial.base_download_dir && partial.base_download_dir !== this.runtimeState.base_download_dir) {
      this.runtimeState.base_download_dir = partial.base_download_dir;
      changed = true;
    }
    if (partial.download_dir && partial.download_dir !== this.runtimeState.download_dir) {
      this.runtimeState.download_dir = partial.download_dir;
      changed = true;
    }
    if (partial.download_subdir && partial.download_subdir !== this.runtimeState.download_subdir) {
      this.runtimeState.download_subdir = partial.download_subdir;
      changed = true;
    }
    if (
      typeof partial.retry_attempts === "number" &&
      partial.retry_attempts !== this.runtimeState.retry_attempts
    ) {
      this.runtimeState.retry_attempts = partial.retry_attempts;
      changed = true;
    }
    if (changed) {
      this._emit("state", { ...this.runtimeState });
    }
  }

  _updateQueue(queue) {
    if (!queue) return;
    this.queue = {
      current: queue.current || null,
      pending: Array.isArray(queue.pending) ? queue.pending : [],
      history: Array.isArray(queue.history) ? queue.history : [],
    };
    this._emit("queue", this.queue);
  }

  _appendLog(entry) {
    this.logs.push(entry);
    if (this.logs.length > MAX_LOG_ENTRIES) {
      this.logs = this.logs.slice(-MAX_LOG_ENTRIES);
    }
    this._emit("log", entry);
  }

  _handleServerMessage(msg) {
    switch (msg.type) {
      case "snapshot":
        this._updateRuntimeState(msg.state);
        this._updateQueue(msg.queue);
        this.logs = Array.isArray(msg.logs) ? msg.logs.slice(-MAX_LOG_ENTRIES) : [];
        this._emit("logs_reset", this.logs);
        break;
      case "queue_updated":
        this._updateQueue(msg);
        break;
      case "state_updated":
        this._updateRuntimeState(msg);
        break;
      case "log":
        this._appendLog(msg);
        break;
      case "ack":
        if (msg.job && (!msg.request_id || !String(msg.request_id).startsWith("batch-"))) {
          this.notify(`Queued '${msg.job.cmd}' (${msg.job.job_id})`);
        }
        break;
      case "error":
        this.notify(msg.message || "Command error", true);
        break;
      case "job_event":
        if (msg.event === "failed" && msg.job) {
          this.notify(
            `Command '${msg.job.cmd}' failed: ${msg.job.error || "unknown error"}`,
            true
          );
        } else if (msg.event === "completed" && msg.job && msg.job.cmd === "reopen_browser") {
          const reopened = Boolean(msg.job.result && msg.job.result.reopened);
          this.notify(
            reopened ? "Firefox browser reopened." : "Firefox browser was already open."
          );
          this.pollHealth();
        } else if (msg.event === "completed" && msg.job && msg.job.cmd === "set_retry_attempts") {
          const n = msg.job.result && msg.job.result.retry_attempts;
          this.notify(`Retry attempts set to ${n}`);
        } else if (msg.event === "completed" && msg.job && msg.job.cmd === "send_telegram_message") {
          this.notify("Telegram message sent.");
        } else if (msg.event === "completed" && msg.job && msg.job.cmd === "clear_queue_on_error") {
          const res = msg.job.result || {};
          if (res.triggered) {
            this.notify(
              `Error guard triggered: removed ${res.removed_count ?? 0} pending command(s), ${res.remaining_count ?? 0} remaining.`
            );
          } else {
            this.notify("Error guard skipped: last executed command did not fail.");
          }
        } else if (msg.event === "completed" && msg.job && msg.job.cmd === "clear_tmp_dir") {
          const res = msg.job.result || {};
          const files = res.deleted_files ?? 0;
          const dirs = res.deleted_dirs ?? 0;
          const mb = ((res.deleted_bytes ?? 0) / (1024 * 1024)).toFixed(2);
          this.notify(
            `Cleared tmp folder: removed ${files} file(s), ${dirs} dir(s) (${mb} MB).`
          );
        }
        break;
      default:
        break;
    }
  }

  _connectWebSocket() {
    const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${wsProto}//${window.location.host}/ws`;
    this._setWsStatus("WS: Connecting...", "pill-warn", false);

    const ws = new WebSocket(wsUrl);
    this._ws = ws;

    ws.addEventListener("open", () => {
      this._reconnectDelayMs = 1000;
      this._setWsStatus("WS: Connected", "pill-ok", true);
      if (!this.commandCatalog.loading && this.commandCatalog.commands.length === 0) {
        this.fetchCommandCatalog();
      }
    });

    ws.addEventListener("message", (event) => {
      try {
        const msg = JSON.parse(event.data);
        this._handleServerMessage(msg);
      } catch (err) {
        console.error("Invalid WebSocket message:", err);
      }
    });

    ws.addEventListener("close", () => {
      if (this._ws === ws) {
        this._ws = null;
      }
      this._setWsStatus("WS: Reconnecting...", "pill-err", false);
      setTimeout(() => this._connectWebSocket(), this._reconnectDelayMs);
      this._reconnectDelayMs = Math.min(this._reconnectDelayMs * 2, 10000);
    });

    ws.addEventListener("error", () => {
      ws.close();
    });
  }

  async fetchCommandCatalog() {
    this.commandCatalog = {
      ...this.commandCatalog,
      loading: true,
      error: null,
    };
    this._emit("commands", this.commandCatalog);
    try {
      const res = await fetch("/api/commands", { cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      this.commandCatalog = {
        categories: Array.isArray(data.categories) ? data.categories : [],
        commands: Array.isArray(data.commands) ? data.commands : [],
        loading: false,
        error: null,
      };
    } catch (err) {
      this.commandCatalog = {
        ...this.commandCatalog,
        loading: false,
        error: err.message || "Failed to load commands",
      };
    }
    this._emit("commands", this.commandCatalog);
    return this.commandCatalog;
  }

  async pollHealth() {
    try {
      const res = await fetch("/api/health", { cache: "no-store" });
      const data = await res.json();
      const browserTxt = data.browser_alive ? "Firefox OK" : "Firefox Down";
      const ok = res.ok && data.status === "ok";
      this.health = {
        label: `Health: ${String(data.status || "unknown").toUpperCase()} (${browserTxt})`,
        cssClass: ok ? "pill-ok" : "pill-warn",
        data,
      };
      this._emit("health", this.health);
      this._updateRuntimeState(data);
    } catch {
      this.health = {
        label: "Health: Unreachable",
        cssClass: "pill-err",
        data: null,
      };
      this._emit("health", this.health);
    }
  }

  start() {
    if (this._started) return;
    this._started = true;

    this._connectWebSocket();
    this.fetchCommandCatalog();
    this.pollHealth();

    setInterval(() => {
      if (this.isWsOpen()) {
        this._ws.send(JSON.stringify({ type: "ping" }));
      }
    }, 25000);

    setInterval(() => this.pollHealth(), 10000);
  }
}
