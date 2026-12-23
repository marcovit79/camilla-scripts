import {
  applyScriptDiagnostics,
  createCommandScriptEditor,
  createFloatingInlineHelp,
  getDateTemplateVars,
  getInlineHelpContext,
  renderScriptErrors,
} from "./script-editor.js";

const SHELL_ID = "fb-cmds-shell";
const HEADER_BTN_ID = "fb-cmds-switch-btn";
const TOAST_HOST_ID = "fb-cmds-toasts";
const RAW_ONCE_STORAGE_KEY = "fb_cmds_raw_once_v1";
const EMPTY_FILE_SENTINEL = "empty-file-x6OlSil";

let cachedCatalog = {
  categories: [],
  commands: [],
  loaded: false,
  loading: false,
};
let catalogPromise = null;

let activeSession = null;
let rawModeKey = null;
let toastHost = null;

function consumeRawOnceKey() {
  try {
    const val = sessionStorage.getItem(RAW_ONCE_STORAGE_KEY);
    if (val) {
      sessionStorage.removeItem(RAW_ONCE_STORAGE_KEY);
      return val;
    }
  } catch {
    // ignore storage errors
  }
  return null;
}

function setRawOnceKey(key) {
  try {
    sessionStorage.setItem(RAW_ONCE_STORAGE_KEY, key);
  } catch {
    // ignore storage errors
  }
}

rawModeKey = consumeRawOnceKey();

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
 * Parses FileBrowser Quantum's file view pathname (e.g. /files/files/Scripts/hello_telegram.cmds)
 * into a resource descriptor for *.cmds files, or null otherwise.
 */
function parseCmdsRoute(pathname) {
  if (!pathname || typeof pathname !== "string") return null;
  const match = /^\/files\/files\/([^/]+)\/(.+\.cmds)$/i.exec(pathname);
  if (!match) return null;

  const source = decodePathSegments(match[1]);
  const relPath = decodePathSegments(match[2]).replace(/^\/+/, "");
  if (!source || !relPath) return null;

  const apiPath = `/${relPath}`;
  const segments = relPath.split("/").filter(Boolean);
  const name = segments[segments.length - 1] || relPath;

  return {
    key: `${source}::${apiPath}`,
    source,
    relPath,
    apiPath,
    name,
    displayPath: `${source}/${relPath}`,
  };
}

function ensureToastHost() {
  if (toastHost && toastHost.isConnected) return toastHost;
  toastHost = document.getElementById(TOAST_HOST_ID);
  if (!toastHost) {
    toastHost = document.createElement("div");
    toastHost.id = TOAST_HOST_ID;
    toastHost.className = "fb-cmds-toasts";
    document.body.append(toastHost);
  }
  return toastHost;
}

function showToast(message, isError = false) {
  const host = ensureToastHost();
  const el = document.createElement("div");
  el.className = `fb-cmds-toast ${isError ? "fb-cmds-toast-err" : "fb-cmds-toast-ok"}`;
  el.textContent = message;
  host.append(el);
  while (host.children.length > 4) {
    host.removeChild(host.firstChild);
  }
  setTimeout(() => {
    el.classList.add("fb-cmds-toast-fade");
    setTimeout(() => el.remove(), 220);
  }, 4200);
}

async function ensureCommandCatalog(force = false) {
  if (cachedCatalog.loaded && !force) return cachedCatalog;
  if (catalogPromise && !force) return catalogPromise;

  cachedCatalog.loading = true;
  catalogPromise = (async () => {
    try {
      const res = await fetch("/api/commands", { cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      cachedCatalog = {
        categories: Array.isArray(data.categories) ? data.categories : [],
        commands: Array.isArray(data.commands) ? data.commands : [],
        loaded: true,
        loading: false,
      };
    } catch (err) {
      cachedCatalog.loading = false;
      console.warn("[fb-cmds] Failed to fetch /api/commands:", err);
    } finally {
      catalogPromise = null;
    }
    return cachedCatalog;
  })();

  return catalogPromise;
}

async function fetchResourceContent(desc) {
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
  if (data.type === "directory") {
    throw new Error("Target path is a directory.");
  }
  const raw = typeof data.content === "string" ? data.content : "";
  return raw === EMPTY_FILE_SENTINEL ? "" : raw;
}

async function saveResourceContent(desc, content) {
  const params = new URLSearchParams({
    source: desc.source,
    path: desc.apiPath,
  });
  const res = await fetch(`/files/api/resources?${params.toString()}`, {
    method: "PUT",
    credentials: "same-origin",
    headers: { "Content-Type": "text/plain; charset=utf-8" },
    body: content,
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(data.message || data.detail || `HTTP ${res.status}`);
  }
}

async function apiValidateScript(script) {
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

async function apiEnqueueScript(script) {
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
    btn.className = "fb-cmds-header-btn";
    btn.textContent = "Script Editor";
    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      rawModeKey = null;
      removeHeaderSwitchButton();
      syncCmdsEditor();
    });
  }
  btn.title = `Open ${desc.name} in Command Script Editor`;

  if (!header.contains(btn)) {
    const overflowBtn = header.querySelector(".overflow-menu-button");
    if (overflowBtn) {
      header.insertBefore(btn, overflowBtn);
    } else {
      header.append(btn);
    }
  }
}

class FileBrowserCmdsSession {
  constructor(editorRoot, desc) {
    this.editorRoot = editorRoot;
    this.desc = desc;
    this.view = null;
    this.busy = false;
    this.disposed = false;
    this.lastSavedContent = "";
    this.isDirty = false;
    this.savedSinceMount = false;
    this.suppressDocChange = false;

    this.shell = document.createElement("div");
    this.shell.id = SHELL_ID;
    this.shell.className = "fb-cmds-shell";
  }

  async mount() {
    const vars = getDateTemplateVars();
    this.shell.innerHTML = `
      <div class="fb-cmds-toolbar">
        <div class="fb-cmds-toolbar-left">
          <button class="fb-cmds-btn fb-cmds-btn-save" type="button" title="Save file to disk (Ctrl/Cmd+S)" disabled>Save</button>
          <button class="fb-cmds-btn fb-cmds-btn-validate" type="button" title="Validate script (Ctrl/Cmd+Enter)" disabled>Validate</button>
          <button class="fb-cmds-btn fb-cmds-btn-primary fb-cmds-btn-enqueue" type="button" title="Validate and enqueue all commands (Ctrl/Cmd+Shift+Enter)" disabled>Enqueue</button>
          <button class="fb-cmds-btn fb-cmds-btn-reload" type="button" title="Reload file content from disk">Reload</button>
          <button class="fb-cmds-btn fb-cmds-btn-raw" type="button" title="Switch to FileBrowser Quantum built-in Raw Editor">Raw Editor</button>
          <button class="fb-cmds-btn fb-cmds-btn-help" type="button" aria-pressed="true" title="Toggle floating command help overlay">Help</button>
        </div>
        <div class="fb-cmds-toolbar-right">
          <span class="fb-cmds-filepath"></span>
          <span class="fb-cmds-dirty-dot hidden" title="Unsaved changes">&bull;</span>
          <span class="fb-cmds-pill fb-cmds-pill-warn fb-cmds-status">Loading...</span>
        </div>
      </div>
      <div class="script-editor-host fb-cmds-editor-host"></div>
      <div class="script-errors-panel fb-cmds-errors-panel hidden" role="status" aria-live="polite"></div>
      <div class="script-footer-bar fb-cmds-footer-bar">
        <span class="fb-cmds-hint">
          Variables: <code>\${YYYY}</code>=${vars.YYYY} &middot; <code>\${MM}</code>=${vars.MM} &middot; <code>\${DD}</code>=${vars.DD} &middot; <code>#</code> comments ignored &middot; <kbd>Ctrl+S</kbd> save &middot; <kbd>Ctrl+Enter</kbd> validate &middot; <kbd>Ctrl+Shift+Enter</kbd> enqueue &middot; <kbd>Ctrl+Space</kbd> autocomplete
        </span>
      </div>
    `;

    this.saveBtn = this.shell.querySelector(".fb-cmds-btn-save");
    this.validateBtn = this.shell.querySelector(".fb-cmds-btn-validate");
    this.enqueueBtn = this.shell.querySelector(".fb-cmds-btn-enqueue");
    this.reloadBtn = this.shell.querySelector(".fb-cmds-btn-reload");
    this.rawBtn = this.shell.querySelector(".fb-cmds-btn-raw");
    this.helpToggleBtn = this.shell.querySelector(".fb-cmds-btn-help");
    this.filePathEl = this.shell.querySelector(".fb-cmds-filepath");
    this.dirtyDot = this.shell.querySelector(".fb-cmds-dirty-dot");
    this.statusBadge = this.shell.querySelector(".fb-cmds-status");
    this.editorHost = this.shell.querySelector(".fb-cmds-editor-host");
    this.errorsPanel = this.shell.querySelector(".fb-cmds-errors-panel");

    this.filePathEl.textContent = this.desc.displayPath;
    this.filePathEl.title = this.desc.displayPath;

    this.editorRoot.classList.add("fb-cmds-active");
    this.editorRoot.append(this.shell);

    this.view = createCommandScriptEditor({
      parent: this.editorHost,
      initialDoc: "",
      getCatalog: () => cachedCatalog,
      onDocChange: (text) => {
        if (this.suppressDocChange) return;
        this._updateDirty(text !== this.lastSavedContent);
        if (this.view) {
          applyScriptDiagnostics(this.view, []);
        }
        renderScriptErrors(this.errorsPanel, [], this.view);
        if (this.isDirty) {
          this._setStatus("Unsaved", "fb-cmds-pill-warn");
        } else {
          this._setStatus("Saved", "fb-cmds-pill-ok");
        }
      },
      onCursorContextChange: (ctx) => this.floatingHelp?.update(ctx),
      onEscape: () => (this.floatingHelp ? this.floatingHelp.dismiss() : false),
      onSaveShortcut: () => this.save(),
      onValidateShortcut: () => this.validate(),
      onEnqueueShortcut: () => this.enqueue(),
    });

    this.floatingHelp = createFloatingInlineHelp(this.editorHost, {
      toggleBtn: this.helpToggleBtn,
    });

    this.saveBtn.addEventListener("click", () => this.save());
    this.validateBtn.addEventListener("click", () => this.validate());
    this.enqueueBtn.addEventListener("click", () => this.enqueue());
    this.reloadBtn.addEventListener("click", () => this.reloadFromDisk());
    this.rawBtn.addEventListener("click", () => this._switchToRawEditor());

    this.floatingHelp.update(getInlineHelpContext(this.view, cachedCatalog));

    // Fetch catalog and file content concurrently
    const catalogTask = ensureCommandCatalog().then(() => {
      if (!this.disposed && this.view) {
        this.floatingHelp.update(getInlineHelpContext(this.view, cachedCatalog));
      }
    });
    const loadTask = this._loadContent(false);
    await Promise.all([catalogTask, loadTask]);
  }

  _getText() {
    return this.view ? this.view.state.doc.toString() : "";
  }

  _setStatus(text, cssClass) {
    this.statusBadge.textContent = text;
    this.statusBadge.className = `fb-cmds-pill ${cssClass} fb-cmds-status`;
  }

  _updateDirty(dirty) {
    this.isDirty = Boolean(dirty);
    this.dirtyDot.classList.toggle("hidden", !this.isDirty);
    this.saveBtn.classList.toggle("fb-cmds-btn-dirty", this.isDirty);
  }

  _setBusy(busy) {
    this.busy = busy;
    this.saveBtn.disabled = busy;
    this.validateBtn.disabled = busy;
    this.enqueueBtn.disabled = busy;
    this.reloadBtn.disabled = busy;
  }

  async _loadContent(showSuccessToast = false) {
    if (this.disposed) return;
    this._setBusy(true);
    this._setStatus("Loading...", "fb-cmds-pill-warn");
    try {
      const content = await fetchResourceContent(this.desc);
      if (this.disposed || !this.view) return;

      this.suppressDocChange = true;
      try {
        this.view.dispatch({
          changes: { from: 0, to: this.view.state.doc.length, insert: content },
        });
      } finally {
        this.suppressDocChange = false;
      }

      this.lastSavedContent = content;
      this._updateDirty(false);
      applyScriptDiagnostics(this.view, []);
      renderScriptErrors(this.errorsPanel, [], this.view);
      this.floatingHelp?.update(getInlineHelpContext(this.view, cachedCatalog));
      this._setStatus("Loaded", "fb-cmds-pill-muted");
      if (showSuccessToast) {
        showToast(`Reloaded ${this.desc.name} from disk.`);
      }
    } catch (err) {
      if (this.disposed) return;
      this._setStatus("Load Error", "fb-cmds-pill-err");
      showToast(`Failed to load ${this.desc.name}: ${err.message}`, true);
    } finally {
      if (!this.disposed) {
        this._setBusy(false);
      }
    }
  }

  async reloadFromDisk() {
    if (this.busy || this.disposed) return;
    if (
      this.isDirty &&
      !window.confirm(`Discard unsaved changes to ${this.desc.name} and reload from disk?`)
    ) {
      return;
    }
    await this._loadContent(true);
  }

  async save() {
    if (this.busy || this.disposed || !this.view) return;
    const text = this._getText();
    this._setBusy(true);
    this._setStatus("Saving...", "fb-cmds-pill-warn");
    try {
      await saveResourceContent(this.desc, text);
      if (this.disposed) return;
      this.lastSavedContent = text;
      this.savedSinceMount = true;
      this._updateDirty(false);
      this._setStatus("Saved", "fb-cmds-pill-ok");
      showToast(`Saved ${this.desc.name}`);
    } catch (err) {
      if (this.disposed) return;
      this._setStatus("Save Error", "fb-cmds-pill-err");
      showToast(`Save failed: ${err.message}`, true);
    } finally {
      if (!this.disposed) {
        this._setBusy(false);
      }
    }
  }

  async validate() {
    if (this.busy || this.disposed || !this.view) return;
    this._setBusy(true);
    this._setStatus("Validating...", "fb-cmds-pill-warn");
    try {
      const res = await apiValidateScript(this._getText());
      if (this.disposed || !this.view) return;
      applyScriptDiagnostics(this.view, res.errors);
      renderScriptErrors(this.errorsPanel, res.errors, this.view);
      if (res.valid) {
        const label =
          res.command_count === 0
            ? "Valid (0 commands)"
            : `Valid (${res.command_count} command${res.command_count === 1 ? "" : "s"})`;
        this._setStatus(label, "fb-cmds-pill-ok");
        showToast(`Script is valid: ${res.command_count} command(s).`);
      } else {
        this._setStatus(
          `${res.errors.length} error${res.errors.length === 1 ? "" : "s"}`,
          "fb-cmds-pill-err"
        );
        showToast(`Script validation failed with ${res.errors.length} error(s).`, true);
      }
    } catch (err) {
      if (this.disposed) return;
      this._setStatus("Error", "fb-cmds-pill-err");
      showToast(`Validation request failed: ${err.message}`, true);
    } finally {
      if (!this.disposed) {
        this._setBusy(false);
      }
    }
  }

  async enqueue() {
    if (this.busy || this.disposed || !this.view) return;
    this._setBusy(true);
    this._setStatus("Enqueueing...", "fb-cmds-pill-warn");
    try {
      const res = await apiEnqueueScript(this._getText());
      if (this.disposed || !this.view) return;
      if (!res.ok) {
        applyScriptDiagnostics(this.view, res.errors);
        renderScriptErrors(this.errorsPanel, res.errors, this.view);
        this._setStatus(
          `${res.errors.length} error${res.errors.length === 1 ? "" : "s"}`,
          "fb-cmds-pill-err"
        );
        showToast(`Cannot enqueue script: ${res.errors.length} validation error(s).`, true);
        return;
      }

      applyScriptDiagnostics(this.view, []);
      renderScriptErrors(this.errorsPanel, [], this.view);
      const count = res.enqueued_count;
      if (count === 0) {
        this._setStatus("0 commands", "fb-cmds-pill-muted");
        showToast("Script contains no commands to enqueue.");
      } else {
        this._setStatus(`Enqueued ${count}`, "fb-cmds-pill-ok");
        showToast(`Enqueued ${count} command(s) from ${this.desc.name}.`);
      }
    } catch (err) {
      if (this.disposed) return;
      this._setStatus("Error", "fb-cmds-pill-err");
      showToast(`Enqueue request failed: ${err.message}`, true);
    } finally {
      if (!this.disposed) {
        this._setBusy(false);
      }
    }
  }

  _switchToRawEditor() {
    if (this.isDirty) {
      const ok = window.confirm(
        `Discard unsaved changes to ${this.desc.name} and switch to Raw Editor?`
      );
      if (!ok) return;
    }

    const key = this.desc.key;
    const needsReload = this.savedSinceMount;
    this.isDirty = false;
    unmountActiveSession();
    rawModeKey = key;

    if (needsReload) {
      // Ensure FileBrowser Quantum's ACE editor reloads the freshly saved content from disk
      setRawOnceKey(key);
      window.location.reload();
      return;
    }
    ensureHeaderSwitchButton(this.desc);
  }

  dispose() {
    this.disposed = true;
    if (this.floatingHelp) {
      this.floatingHelp.dispose();
      this.floatingHelp = null;
    }
    if (this.view) {
      try {
        this.view.destroy();
      } catch {
        // ignore
      }
      this.view = null;
    }
    if (this.shell.isConnected) {
      this.shell.remove();
    }
    if (this.editorRoot) {
      this.editorRoot.classList.remove("fb-cmds-active");
    }
  }
}

function unmountActiveSession() {
  if (activeSession) {
    activeSession.dispose();
    activeSession = null;
  }
}

function syncCmdsEditor() {
  const desc = parseCmdsRoute(window.location.pathname);

  if (!desc) {
    unmountActiveSession();
    rawModeKey = null;
    removeHeaderSwitchButton();
    return;
  }

  const editorRoot = document.getElementById("editor-root");
  if (!editorRoot) {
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
    activeSession.editorRoot === editorRoot &&
    activeSession.shell.isConnected
  ) {
    return;
  }

  unmountActiveSession();
  const session = new FileBrowserCmdsSession(editorRoot, desc);
  activeSession = session;
  session.mount();
}

// Intercept Ctrl/Cmd+S in capture phase BEFORE FileBrowser Quantum's ACE listener runs
window.addEventListener(
  "keydown",
  (e) => {
    if (!activeSession || activeSession.disposed) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!e.repeat) {
        activeSession.save();
      }
    }
  },
  true
);

// Guard FileBrowser's Close button against discarding unsaved edits
document.addEventListener(
  "click",
  (e) => {
    if (!activeSession || activeSession.disposed || !activeSession.isDirty) return;
    const target = e.target instanceof Element ? e.target : null;
    const closeBtn = target?.closest('header button[aria-label="Close"], header .nav-toggle-button');
    if (!closeBtn) return;
    const ok = window.confirm(
      `Discard unsaved changes to ${activeSession.desc.name}?`
    );
    if (!ok) {
      e.preventDefault();
      e.stopImmediatePropagation();
    } else {
      activeSession.isDirty = false;
    }
  },
  true
);

// Guard browser tab close / reload when dirty
window.addEventListener("beforeunload", (e) => {
  if (activeSession && !activeSession.disposed && activeSession.isDirty) {
    e.preventDefault();
    e.returnValue = "";
  }
});

// Watch FileBrowser Quantum SPA route & DOM transitions
const observer = new MutationObserver(() => syncCmdsEditor());
observer.observe(document.body, {
  childList: true,
  subtree: true,
});

window.addEventListener("popstate", syncCmdsEditor);
setInterval(syncCmdsEditor, 350);
syncCmdsEditor();
