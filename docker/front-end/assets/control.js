const wsBadge = document.getElementById("ws-badge");
const healthBadge = document.getElementById("health-badge");
const baseDirText = document.getElementById("base-dir-text");
const activeSubdirText = document.getElementById("active-subdir-text");
const retryAttemptsText = document.getElementById("retry-attempts-text");
const subdirForm = document.getElementById("subdir-form");
const subdirInput = document.getElementById("subdir-input");
const resetDirBtn = document.getElementById("reset-dir-btn");
const retryForm = document.getElementById("retry-form");
const retryAttemptsInput = document.getElementById("retry-attempts-input");
const feedbackBanner = document.getElementById("feedback-banner");
const chooseYearInput = document.getElementById("choose-year-input");
const chooseYearBtn = document.getElementById("choose-year-btn");
const invDateInput = document.getElementById("inv-date-input");
const exportInvBtn = document.getElementById("export-inv-btn");
const telegramMsgForm = document.getElementById("telegram-msg-form");
const telegramMsgInput = document.getElementById("telegram-msg-input");
const clearOnErrForm = document.getElementById("clear-on-err-form");
const clearOnErrCountInput = document.getElementById("clear-on-err-count-input");
const batchInvForm = document.getElementById("batch-inv-form");
const batchFromDate = document.getElementById("batch-from-date");
const batchToDate = document.getElementById("batch-to-date");
const batchStepDays = document.getElementById("batch-step-days");
const batchEnqueueBtn = document.getElementById("batch-enqueue-btn");
const batchPreview = document.getElementById("batch-preview");
const runningJobEl = document.getElementById("running-job");
const pendingCountEl = document.getElementById("pending-count");
const pendingListEl = document.getElementById("pending-list");
const historyCountEl = document.getElementById("history-count");
const historyListEl = document.getElementById("history-list");
const refreshQueueBtn = document.getElementById("refresh-queue-btn");
const clearQueueBtn = document.getElementById("clear-queue-btn");
const logConsole = document.getElementById("log-console");
const autoscrollCheckbox = document.getElementById("autoscroll-checkbox");
const clearLogsBtn = document.getElementById("clear-logs-btn");
const toggleVncBtn = document.getElementById("toggle-vnc-btn");
const closeVncBtn = document.getElementById("close-vnc-btn");
const vncSection = document.getElementById("vnc-section");
const vncFrame = document.getElementById("vnc-frame");
const duckdbLink = document.getElementById("duckdb-link");
const dashLink = document.getElementById("dash-link");

const MAX_LOG_ENTRIES = 600;
let ws = null;
let reconnectDelayMs = 1000;
let requestCounter = 0;
let feedbackTimer = null;
let logEntries = [];
let currentRunningJob = null;

// Initialize date/year pickers to today & DuckDB UI / Dash links
const now = new Date();
const todayIso = now.toISOString().slice(0, 10);
chooseYearInput.value = String(now.getFullYear());
invDateInput.value = todayIso;
batchFromDate.value = todayIso;
batchToDate.value = todayIso;
const currentPort = window.location.port ? `:${window.location.port}` : "";
duckdbLink.href = `${window.location.protocol}//duckdb.localhost${currentPort}/`;
dashLink.href = `${window.location.protocol}//dash.localhost${currentPort}/?api=http`;

function buildDateRange(fromStr, toStr, stepDays) {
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

function updateBatchPreview() {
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
}

function showFeedback(message, isError = false) {
  feedbackBanner.textContent = message;
  feedbackBanner.className = `feedback ${isError ? "feedback-err" : "feedback-ok"}`;
  if (feedbackTimer) {
    clearTimeout(feedbackTimer);
  }
  feedbackTimer = setTimeout(() => {
    feedbackBanner.classList.add("hidden");
  }, 5000);
}

function setWsStatus(label, cssClass) {
  wsBadge.textContent = label;
  wsBadge.className = `pill ${cssClass}`;
}

function formatTime(isoStr) {
  if (!isoStr) return "";
  try {
    return new Date(isoStr).toLocaleTimeString("it-IT", { hour12: false });
  } catch {
    return isoStr;
  }
}

function formatDuration(startIso, endIso) {
  if (!startIso) return "";
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  const secs = Math.max(0, Math.floor((end - start) / 1000));
  const m = Math.floor(secs / 60);
  const s = secs % 60;
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

function formatParams(params) {
  if (!params || typeof params !== "object") return "";
  const entries = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== "");
  if (!entries.length) return "";
  return entries
    .map(([k, v]) => {
      const str = String(v);
      const display = str.length > 60 ? `${str.slice(0, 57)}...` : str;
      return `${k}=${display}`;
    })
    .join(", ");
}

function updateState(state) {
  if (!state) return;
  if (state.base_download_dir) {
    baseDirText.textContent = state.base_download_dir;
  }
  if (state.download_subdir) {
    activeSubdirText.textContent = state.download_subdir;
    if (document.activeElement !== subdirInput) {
      subdirInput.value = state.download_subdir;
    }
  }
  if (typeof state.retry_attempts === "number") {
    retryAttemptsText.textContent = String(state.retry_attempts);
    if (document.activeElement !== retryAttemptsInput) {
      retryAttemptsInput.value = String(state.retry_attempts);
    }
  }
}

function renderRunningJob() {
  const job = currentRunningJob;
  if (!job) {
    runningJobEl.className = "empty-state";
    runningJobEl.textContent = "Idle — no command running";
    return;
  }

  runningJobEl.className = "job-item job-item-running";
  runningJobEl.innerHTML = "";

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
  meta.textContent = [paramStr, attemptStr, elapsed ? `elapsed ${elapsed}` : ""].filter(Boolean).join(" · ");

  main.append(title, meta);
  runningJobEl.append(main);
}

function createJobListItem(job, cancellable) {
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

  if (cancellable) {
    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-danger btn-sm";
    cancelBtn.textContent = "Cancel";
    cancelBtn.addEventListener("click", () => cancelJob(job.job_id));
    li.append(cancelBtn);
  }

  return li;
}

function renderQueue(queue) {
  if (!queue) return;
  currentRunningJob = queue.current || null;
  renderRunningJob();

  const pending = Array.isArray(queue.pending) ? queue.pending : [];
  pendingCountEl.textContent = String(pending.length);
  pendingListEl.innerHTML = "";
  if (!pending.length) {
    const empty = document.createElement("li");
    empty.className = "empty-state";
    empty.textContent = "No pending commands";
    pendingListEl.append(empty);
  } else {
    for (const job of pending) {
      pendingListEl.append(createJobListItem(job, true));
    }
  }
  clearQueueBtn.disabled = pending.length === 0;

  const history = Array.isArray(queue.history) ? queue.history : [];
  historyCountEl.textContent = String(history.length);
  historyListEl.innerHTML = "";
  if (!history.length) {
    const empty = document.createElement("li");
    empty.className = "empty-state";
    empty.textContent = "No completed commands yet";
    historyListEl.append(empty);
  } else {
    for (const job of history.slice(0, 30)) {
      historyListEl.append(createJobListItem(job, false));
    }
  }
}

function activeLevels() {
  const selected = new Set();
  document.querySelectorAll(".lvl-filter:checked").forEach((el) => selected.add(el.value));
  return selected;
}

function createLogElement(entry) {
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

function appendLog(entry) {
  logEntries.push(entry);
  if (logEntries.length > MAX_LOG_ENTRIES) {
    logEntries = logEntries.slice(-MAX_LOG_ENTRIES);
  }
  const level = (entry.level || "info").toLowerCase();
  if (!activeLevels().has(level)) return;

  logConsole.append(createLogElement(entry));
  while (logConsole.children.length > MAX_LOG_ENTRIES) {
    logConsole.removeChild(logConsole.firstChild);
  }
  if (autoscrollCheckbox.checked) {
    logConsole.scrollTop = logConsole.scrollHeight;
  }
}

function rerenderLogs() {
  const allowed = activeLevels();
  logConsole.innerHTML = "";
  for (const entry of logEntries) {
    const level = (entry.level || "info").toLowerCase();
    if (allowed.has(level)) {
      logConsole.append(createLogElement(entry));
    }
  }
  if (autoscrollCheckbox.checked) {
    logConsole.scrollTop = logConsole.scrollHeight;
  }
}

function sendCommand(cmd, params = {}, requestPrefix = "ui") {
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    showFeedback("WebSocket is not connected yet.", true);
    return false;
  }
  requestCounter += 1;
  const payload = {
    type: "command",
    request_id: `${requestPrefix}-${requestCounter}`,
    cmd,
    params,
  };
  ws.send(JSON.stringify(payload));
  return true;
}

function handleServerMessage(msg) {
  switch (msg.type) {
    case "snapshot":
      updateState(msg.state);
      renderQueue(msg.queue);
      logEntries = Array.isArray(msg.logs) ? msg.logs.slice(-MAX_LOG_ENTRIES) : [];
      rerenderLogs();
      break;
    case "queue_updated":
      renderQueue(msg);
      break;
    case "state_updated":
      updateState(msg);
      break;
    case "log":
      appendLog(msg);
      break;
    case "ack":
      if (msg.job && (!msg.request_id || !String(msg.request_id).startsWith("batch-"))) {
        showFeedback(`Queued '${msg.job.cmd}' (${msg.job.job_id})`);
      }
      break;
    case "error":
      showFeedback(msg.message || "Command error", true);
      break;
    case "job_event":
      if (msg.event === "failed" && msg.job) {
        showFeedback(`Command '${msg.job.cmd}' failed: ${msg.job.error || "unknown error"}`, true);
      } else if (msg.event === "completed" && msg.job && msg.job.cmd === "reopen_browser") {
        const reopened = Boolean(msg.job.result && msg.job.result.reopened);
        showFeedback(reopened ? "Firefox browser reopened." : "Firefox browser was already open.");
        pollHealth();
      } else if (msg.event === "completed" && msg.job && msg.job.cmd === "set_retry_attempts") {
        const n = msg.job.result && msg.job.result.retry_attempts;
        showFeedback(`Retry attempts set to ${n}`);
      } else if (msg.event === "completed" && msg.job && msg.job.cmd === "send_telegram_message") {
        showFeedback("Telegram message sent.");
      } else if (msg.event === "completed" && msg.job && msg.job.cmd === "clear_queue_on_error") {
        const res = msg.job.result || {};
        if (res.triggered) {
          showFeedback(
            `Error guard triggered: removed ${res.removed_count ?? 0} pending command(s), ${res.remaining_count ?? 0} remaining.`
          );
        } else {
          showFeedback("Error guard skipped: last executed command did not fail.");
        }
      } else if (msg.event === "completed" && msg.job && msg.job.cmd === "clear_tmp_dir") {
        const res = msg.job.result || {};
        const files = res.deleted_files ?? 0;
        const dirs = res.deleted_dirs ?? 0;
        const mb = ((res.deleted_bytes ?? 0) / (1024 * 1024)).toFixed(2);
        showFeedback(`Cleared tmp folder: removed ${files} file(s), ${dirs} dir(s) (${mb} MB).`);
      }
      break;
    default:
      break;
  }
}

function connectWebSocket() {
  const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${wsProto}//${window.location.host}/ws`;
  setWsStatus("WS: Connecting...", "pill-warn");

  ws = new WebSocket(wsUrl);

  ws.addEventListener("open", () => {
    reconnectDelayMs = 1000;
    setWsStatus("WS: Connected", "pill-ok");
  });

  ws.addEventListener("message", (event) => {
    try {
      const msg = JSON.parse(event.data);
      handleServerMessage(msg);
    } catch (err) {
      console.error("Invalid WebSocket message:", err);
    }
  });

  ws.addEventListener("close", () => {
    setWsStatus("WS: Reconnecting...", "pill-err");
    setTimeout(connectWebSocket, reconnectDelayMs);
    reconnectDelayMs = Math.min(reconnectDelayMs * 2, 10000);
  });

  ws.addEventListener("error", () => {
    ws.close();
  });
}

async function pollHealth() {
  try {
    const res = await fetch("/api/health", { cache: "no-store" });
    const data = await res.json();
    const browserTxt = data.browser_alive ? "Firefox OK" : "Firefox Down";
    const ok = res.ok && data.status === "ok";
    healthBadge.textContent = `Health: ${data.status.toUpperCase()} (${browserTxt})`;
    healthBadge.className = `pill ${ok ? "pill-ok" : "pill-warn"}`;
    updateState(data);
  } catch {
    healthBadge.textContent = "Health: Unreachable";
    healthBadge.className = "pill pill-err";
  }
}

async function refreshQueueViaRest() {
  try {
    const res = await fetch("/api/queue", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderQueue(data);
  } catch (err) {
    showFeedback(`Failed to refresh queue: ${err.message}`, true);
  }
}

async function cancelJob(jobId) {
  try {
    const res = await fetch(`/api/queue/${encodeURIComponent(jobId)}`, { method: "DELETE" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    showFeedback(`Cancelled queued job ${jobId}`);
  } catch (err) {
    showFeedback(`Cancel failed: ${err.message}`, true);
  }
}

async function clearPendingQueue() {
  try {
    const res = await fetch("/api/queue", { method: "DELETE" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    showFeedback(`Cleared ${data.cancelled_count ?? 0} pending job(s)`);
  } catch (err) {
    showFeedback(`Clear queue failed: ${err.message}`, true);
  }
}

// Event listeners
document.querySelectorAll("[data-cmd]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendCommand(btn.dataset.cmd, {});
  });
});

chooseYearBtn.addEventListener("click", () => {
  const raw = chooseYearInput.value.trim();
  if (!raw) {
    sendCommand("choose_year", {});
    return;
  }
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isInteger(parsed) || parsed < 1900 || parsed > 2100 || String(parsed) !== raw) {
    showFeedback("Anno must be a 4-digit integer between 1900 and 2100.", true);
    return;
  }
  sendCommand("choose_year", { year: parsed });
});

exportInvBtn.addEventListener("click", () => {
  const refDate = invDateInput.value.trim();
  sendCommand("export_inventario", refDate ? { ref_date: refDate } : {});
});

telegramMsgForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const message = telegramMsgInput.value;
  if (!message.trim()) {
    showFeedback("Telegram message must not be empty.", true);
    return;
  }
  if (message.length > 4096) {
    showFeedback("Telegram message must not exceed 4096 characters.", true);
    return;
  }
  if (sendCommand("send_telegram_message", { message })) {
    telegramMsgInput.value = "";
  }
});

clearOnErrForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const raw = clearOnErrCountInput.value.trim();
  if (!/^[+-]?\d+$/.test(raw)) {
    showFeedback("Count must be an integer (>0 remove N, 0 all, <0 keep |N|).", true);
    return;
  }
  const count = Number.parseInt(raw, 10);
  sendCommand("clear_queue_on_error", { count });
});

[batchFromDate, batchToDate, batchStepDays].forEach((el) => {
  el.addEventListener("input", updateBatchPreview);
  el.addEventListener("change", updateBatchPreview);
});

batchInvForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const res = updateBatchPreview();
  if (res.error || !res.dates || !res.dates.length) {
    showFeedback(res.error || "Invalid date range.", true);
    return;
  }
  if (!ws || ws.readyState !== WebSocket.OPEN) {
    showFeedback("WebSocket is not connected yet.", true);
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
    if (sendCommand("export_inventario", { ref_date: refDate }, "batch")) {
      sent += 1;
    }
  }
  showFeedback(
    `Enqueued ${sent} export_inventario command(s): ${res.dates[0]} -> ${res.dates[res.dates.length - 1]}`
  );
});

updateBatchPreview();

subdirForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const subdir = subdirInput.value.trim();
  if (!subdir) return;
  sendCommand("set_download_subdir", { subdir });
});

resetDirBtn.addEventListener("click", () => {
  sendCommand("reset_download_dir", {});
});

retryForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const raw = retryAttemptsInput.value.trim();
  const parsed = Number.parseInt(raw, 10);
  if (!Number.isInteger(parsed) || parsed < 1 || String(parsed) !== raw) {
    showFeedback("Retry attempts must be a positive integer (>= 1).", true);
    return;
  }
  sendCommand("set_retry_attempts", { retry_attempts: parsed });
});

refreshQueueBtn.addEventListener("click", refreshQueueViaRest);
clearQueueBtn.addEventListener("click", clearPendingQueue);

clearLogsBtn.addEventListener("click", () => {
  logEntries = [];
  logConsole.innerHTML = "";
});

document.querySelectorAll(".lvl-filter").forEach((el) => {
  el.addEventListener("change", rerenderLogs);
});

function setVncVisible(visible) {
  if (visible) {
    vncSection.classList.remove("hidden");
    if (!vncFrame.src) {
      vncFrame.src = "/vnc.html?autoconnect=true&resize=scale";
    }
    toggleVncBtn.textContent = "Hide Embedded noVNC";
  } else {
    vncSection.classList.add("hidden");
    toggleVncBtn.textContent = "Show Embedded noVNC";
  }
}

toggleVncBtn.addEventListener("click", () => {
  setVncVisible(vncSection.classList.contains("hidden"));
});

closeVncBtn.addEventListener("click", () => setVncVisible(false));

// Keep elapsed timer ticking for active job
setInterval(() => {
  if (currentRunningJob) {
    renderRunningJob();
  }
}, 1000);

// Periodic heartbeat & health check
setInterval(() => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "ping" }));
  }
}, 25000);

setInterval(pollHealth, 10000);

connectWebSocket();
pollHealth();
