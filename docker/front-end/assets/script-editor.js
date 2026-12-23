import {
  EditorState,
  EditorView,
  HighlightStyle,
  StreamLanguage,
  autocompletion,
  bracketMatching,
  completionKeymap,
  defaultKeymap,
  drawSelection,
  dropCursor,
  highlightActiveLine,
  highlightActiveLineGutter,
  history,
  historyKeymap,
  hoverTooltip,
  keymap,
  lineNumbers,
  lintGutter,
  placeholder,
  setDiagnostics,
  startCompletion,
  syntaxHighlighting,
  tags,
} from "./vendor/codemirror-bundle.min.js";

export function getDateTemplateVars() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const YYYY = String(now.getFullYear());
  const MM = pad(now.getMonth() + 1);
  const DD = pad(now.getDate());
  return { YYYY, MM, DD, iso: `${YYYY}-${MM}-${DD}` };
}

function formatConstraintSummary(param) {
  const c = param.constraints || {};
  const parts = [];
  if (c.min !== null && c.min !== undefined) parts.push(`>= ${c.min}`);
  if (c.max !== null && c.max !== undefined) parts.push(`<= ${c.max}`);
  if (c.min_length !== null && c.min_length !== undefined) parts.push(`minLen ${c.min_length}`);
  if (c.max_length !== null && c.max_length !== undefined) parts.push(`maxLen ${c.max_length}`);
  return parts.join(", ");
}

export function formatParamTypeTag(param) {
  const base = param.format ? `${param.type}:${param.format}` : param.type;
  const c = formatConstraintSummary(param);
  return c ? `${base} (${c})` : base;
}

/**
 * Tokenizes a single script line while preserving exact character ranges.
 */
export function analyzeScriptLine(lineText) {
  const trimmed = lineText.trim();
  if (!trimmed) {
    return { kind: "empty", cmdToken: null, params: [], usedParamNames: new Set() };
  }
  if (trimmed.startsWith("#")) {
    return { kind: "comment", cmdToken: null, params: [], usedParamNames: new Set() };
  }

  const tokens = [];
  const len = lineText.length;
  let i = 0;
  while (i < len) {
    while (i < len && /\s/.test(lineText[i])) i += 1;
    if (i >= len) break;
    const from = i;
    let quote = null;
    while (i < len) {
      const ch = lineText[i];
      if (quote) {
        if (ch === "\\" && quote === '"' && i + 1 < len) {
          i += 2;
          continue;
        }
        if (ch === quote) {
          quote = null;
        }
        i += 1;
      } else if (ch === '"' || ch === "'") {
        quote = ch;
        i += 1;
      } else if (/\s/.test(ch)) {
        break;
      } else {
        i += 1;
      }
    }
    const to = i;
    tokens.push({ text: lineText.slice(from, to), from, to });
  }

  if (!tokens.length) {
    return { kind: "empty", cmdToken: null, params: [], usedParamNames: new Set() };
  }

  const cmdToken = tokens[0];
  const params = [];
  const usedParamNames = new Set();

  for (const tok of tokens.slice(1)) {
    const eqIdx = tok.text.indexOf("=");
    if (eqIdx === -1) {
      params.push({
        name: tok.text,
        nameFrom: tok.from,
        nameTo: tok.to,
        hasEq: false,
        eqPos: null,
        value: "",
        valueFrom: tok.to,
        valueTo: tok.to,
        from: tok.from,
        to: tok.to,
      });
    } else {
      const name = tok.text.slice(0, eqIdx);
      const value = tok.text.slice(eqIdx + 1);
      if (name) usedParamNames.add(name);
      params.push({
        name,
        nameFrom: tok.from,
        nameTo: tok.from + eqIdx,
        hasEq: true,
        eqPos: tok.from + eqIdx,
        value,
        valueFrom: tok.from + eqIdx + 1,
        valueTo: tok.to,
        from: tok.from,
        to: tok.to,
      });
    }
  }

  return { kind: "command", cmdToken, params, usedParamNames };
}

function getCursorContext(lineText, cursorCol) {
  const analysis = analyzeScriptLine(lineText);
  if (analysis.kind === "comment") {
    return { ...analysis, role: "comment", activeParam: null };
  }
  if (analysis.kind === "empty") {
    return { ...analysis, role: "command", activeParam: null };
  }
  if (cursorCol <= analysis.cmdToken.to) {
    return { ...analysis, role: "command", activeParam: null };
  }
  for (const param of analysis.params) {
    if (cursorCol >= param.from && cursorCol <= param.to) {
      if (param.hasEq && cursorCol > param.eqPos) {
        return { ...analysis, role: "param_value", activeParam: param };
      }
      return { ...analysis, role: "param_name", activeParam: param };
    }
  }
  return { ...analysis, role: "param_name", activeParam: null };
}

/**
 * Custom CodeMirror StreamLanguage for the mex-puppet multiline command script DSL.
 */
const commandScriptLanguage = StreamLanguage.define({
  startState() {
    return { seenCmd: false, inValue: false, quote: null };
  },
  token(stream, state) {
    if (stream.sol()) {
      state.seenCmd = false;
      state.inValue = false;
      state.quote = null;
      if (stream.eatSpace()) return null;
      if (stream.peek() === "#") {
        stream.skipToEnd();
        return "comment";
      }
      if (stream.match(/^[^\s#]+/)) {
        state.seenCmd = true;
        return "keyword";
      }
    }

    if (state.inValue) {
      if (stream.match(/^\$\{(?:YYYY|MM|DD)\}/)) {
        return "variableName.special";
      }
      if (state.quote) {
        while (!stream.eol()) {
          if (stream.match(/^\$\{(?:YYYY|MM|DD)\}/, false)) {
            break;
          }
          const ch = stream.next();
          if (ch === "\\" && state.quote === '"' && !stream.eol()) {
            stream.next();
            continue;
          }
          if (ch === state.quote) {
            state.quote = null;
            state.inValue = false;
            break;
          }
        }
        return "string";
      }
      if (stream.peek() === '"' || stream.peek() === "'") {
        state.quote = stream.next();
        return "string";
      }
      if (stream.eatSpace()) {
        state.inValue = false;
        return null;
      }
      while (!stream.eol()) {
        if (stream.match(/^\$\{(?:YYYY|MM|DD)\}/, false)) {
          break;
        }
        if (/\s/.test(stream.peek())) {
          state.inValue = false;
          break;
        }
        stream.next();
      }
      return "string";
    }

    if (stream.eatSpace()) return null;

    if (stream.match(/^\$\{(?:YYYY|MM|DD)\}/)) {
      return "variableName.special";
    }
    if (stream.match(/^[A-Za-z_][A-Za-z0-9_]*(?==)/)) {
      return "attributeName";
    }
    if (stream.eat("=")) {
      state.inValue = true;
      return "operator";
    }
    stream.match(/^[^\s=]+/);
    return "atom";
  },
});

const catppuccinHighlightStyle = HighlightStyle.define([
  { tag: tags.comment, color: "#6c7086", fontStyle: "italic" },
  { tag: tags.keyword, color: "#cba6f7", fontWeight: "600" },
  { tag: tags.attributeName, color: "#f9e2af" },
  { tag: tags.operator, color: "#9399b2" },
  { tag: tags.string, color: "#a6e3a1" },
  { tag: tags.special(tags.variableName), color: "#89dceb", fontWeight: "600" },
  { tag: tags.atom, color: "#89b4fa" },
]);

const catppuccinTheme = EditorView.theme(
  {
    "&": {
      color: "#cdd6f4",
      backgroundColor: "#11111b",
      fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
      fontSize: "0.84rem",
      height: "100%",
    },
    ".cm-scroller": {
      overflow: "auto",
      fontFamily: "inherit",
      lineHeight: "1.55",
    },
    ".cm-content": {
      caretColor: "#cba6f7",
      padding: "8px 0",
    },
    ".cm-cursor, .cm-dropCursor": {
      borderLeftColor: "#cba6f7",
      borderLeftWidth: "2px",
    },
    "&.cm-focused .cm-selectionBackground, .cm-selectionBackground, .cm-content ::selection": {
      backgroundColor: "rgba(137, 180, 250, 0.24)",
    },
    ".cm-gutters": {
      backgroundColor: "#181825",
      color: "#6c7086",
      borderRight: "1px solid #313244",
    },
    ".cm-activeLine": {
      backgroundColor: "rgba(49, 50, 68, 0.45)",
    },
    ".cm-activeLineGutter": {
      backgroundColor: "#313244",
      color: "#cdd6f4",
    },
    ".cm-placeholder": {
      color: "#6c7086",
    },
    ".cm-tooltip": {
      backgroundColor: "#1e1e2e",
      border: "1px solid #45475a",
      borderRadius: "6px",
      color: "#cdd6f4",
      boxShadow: "0 8px 24px rgba(0, 0, 0, 0.48)",
    },
    ".cm-tooltip-autocomplete": {
      "& > ul": {
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
        fontSize: "0.78rem",
      },
      "& > ul > li[aria-selected]": {
        backgroundColor: "#313244",
        color: "#cdd6f4",
      },
    },
    ".cm-completionLabel": {
      color: "#cdd6f4",
      fontWeight: "600",
    },
    ".cm-completionDetail": {
      color: "#a6adc8",
      fontStyle: "normal",
      marginLeft: "8px",
    },
    ".cm-completionInfo": {
      backgroundColor: "#181825",
      borderLeft: "1px solid #45475a",
      padding: "8px 10px",
      maxWidth: "340px",
      fontSize: "0.77rem",
      lineHeight: "1.45",
      color: "#cdd6f4",
    },
    ".cm-diagnostic-error": {
      borderLeft: "3px solid #f38ba8",
      paddingLeft: "6px",
      color: "#f38ba8",
      fontSize: "0.78rem",
    },
    ".cm-lintRange-error": {
      backgroundImage: "none",
      textDecoration: "underline wavy #f38ba8",
      textUnderlineOffset: "2px",
    },
  },
  { dark: true }
);

function buildCommandInfoNode(cmd, categoryMap) {
  const wrap = document.createElement("div");
  wrap.className = "cm-help-popup";

  const head = document.createElement("div");
  head.className = "cm-help-head";
  const title = document.createElement("strong");
  title.textContent = cmd.label || cmd.name;
  head.append(title);

  const cat = categoryMap.get(cmd.category);
  const catBadge = document.createElement("span");
  catBadge.className = "cm-help-badge";
  catBadge.textContent = cat ? cat.label : cmd.category;
  head.append(catBadge);

  if (cmd.advanced) {
    const adv = document.createElement("span");
    adv.className = "cm-help-badge cm-help-badge-adv";
    adv.textContent = "Advanced";
    head.append(adv);
  }
  wrap.append(head);

  if (cmd.description) {
    const desc = document.createElement("div");
    desc.className = "cm-help-desc";
    desc.textContent = cmd.description;
    wrap.append(desc);
  }

  const params = Array.isArray(cmd.params) ? cmd.params : [];
  const paramsEl = document.createElement("div");
  paramsEl.className = "cm-help-params";
  if (!params.length) {
    paramsEl.textContent = "Parameters: none";
  } else {
    for (const p of params) {
      const row = document.createElement("div");
      row.className = "cm-help-param-row";
      const code = document.createElement("code");
      code.textContent = `${p.name}=<${p.format || p.type}>`;
      const meta = document.createElement("span");
      meta.textContent = p.required ? " (required)" : ` (default: ${p.default ?? "null"})`;
      row.append(code, meta);
      paramsEl.append(row);
    }
  }
  wrap.append(paramsEl);
  return wrap;
}

function buildParamInfoNode(param) {
  const wrap = document.createElement("div");
  wrap.className = "cm-help-popup";

  const head = document.createElement("div");
  head.className = "cm-help-head";
  const title = document.createElement("strong");
  title.textContent = param.label || param.name;
  const typeTag = document.createElement("span");
  typeTag.className = "cm-help-badge";
  typeTag.textContent = formatParamTypeTag(param);
  head.append(title, typeTag);
  wrap.append(head);

  if (param.description) {
    const desc = document.createElement("div");
    desc.className = "cm-help-desc";
    desc.textContent = param.description;
    wrap.append(desc);
  }

  const meta = document.createElement("div");
  meta.className = "cm-help-meta";
  const parts = [param.required ? "Required" : `Optional (default: ${param.default ?? "null"})`];
  if (param.placeholder) parts.push(`Example: ${param.placeholder}`);
  meta.textContent = parts.join(" · ");
  wrap.append(meta);
  return wrap;
}

function createVariableOptions() {
  const vars = getDateTemplateVars();
  return [
    {
      label: "${YYYY}",
      type: "variable",
      detail: `Current year (${vars.YYYY})`,
      info: `Replaced with the 4-digit current year (${vars.YYYY}) before parsing.`,
    },
    {
      label: "${MM}",
      type: "variable",
      detail: `Current month (${vars.MM})`,
      info: `Replaced with the 2-digit current month (${vars.MM}) before parsing.`,
    },
    {
      label: "${DD}",
      type: "variable",
      detail: `Current day (${vars.DD})`,
      info: `Replaced with the 2-digit current day (${vars.DD}) before parsing.`,
    },
  ];
}

function createCompletionSource(getCatalog) {
  return (context) => {
    const line = context.state.doc.lineAt(context.pos);
    const cursorCol = context.pos - line.from;
    const ctx = getCursorContext(line.text, cursorCol);
    if (ctx.role === "comment") return null;

    // Template variable completion (${YYYY}, ${MM}, ${DD})
    const varMatch = context.matchBefore(/\$\{[A-Za-z0-9_]*\}?/);
    if (varMatch && (varMatch.from < varMatch.to || context.explicit)) {
      return {
        from: varMatch.from,
        options: createVariableOptions(),
        validFor: /^\$\{[A-Za-z0-9_]*\}?$/,
      };
    }

    const catalog = getCatalog();
    const commands = Array.isArray(catalog?.commands) ? catalog.commands : [];
    const categories = Array.isArray(catalog?.categories) ? catalog.categories : [];
    if (!commands.length) return null;

    const categoryMap = new Map(categories.map((c) => [c.id, c]));
    const commandMap = new Map(commands.map((c) => [c.name, c]));

    // 1. Command name completion at start of line
    if (ctx.role === "command") {
      const word = context.matchBefore(/[A-Za-z0-9_-]*/);
      if (!word || (word.from === word.to && !context.explicit)) return null;
      return {
        from: word.from,
        options: commands.map((cmd) => ({
          label: cmd.name,
          type: "function",
          detail: cmd.label || "",
          boost: cmd.advanced ? -1 : 1,
          info: () => buildCommandInfoNode(cmd, categoryMap),
        })),
        validFor: /^[A-Za-z0-9_-]*$/,
      };
    }

    const cmdDef = ctx.cmdToken ? commandMap.get(ctx.cmdToken.text) : null;
    if (!cmdDef) return null;
    const cmdParams = Array.isArray(cmdDef.params) ? cmdDef.params : [];

    // 2. Parameter name completion after command name
    if (ctx.role === "param_name") {
      const word = context.matchBefore(/[A-Za-z0-9_]*/);
      const from = word ? word.from : context.pos;
      const activeName = ctx.activeParam ? ctx.activeParam.name : "";
      const remaining = cmdParams.filter(
        (p) => !ctx.usedParamNames.has(p.name) || p.name === activeName
      );
      if (!remaining.length) return null;
      if (from === context.pos && !context.explicit) {
        // Trigger automatically right after trailing space on a parameterized command
        const prevChar = line.text[cursorCol - 1];
        if (prevChar !== " ") return null;
      }
      return {
        from,
        options: remaining.map((p) => ({
          label: p.name,
          apply: `${p.name}=`,
          type: "property",
          detail: `${p.format || p.type}${p.required ? " · required" : ""}`,
          boost: p.required ? 2 : 0,
          info: () => buildParamInfoNode(p),
        })),
        validFor: /^[A-Za-z0-9_]*$/,
      };
    }

    // 3. Parameter value completion after param_name=
    if (ctx.role === "param_value" && ctx.activeParam) {
      const paramDef = cmdParams.find((p) => p.name === ctx.activeParam.name);
      if (!paramDef) return null;
      const from = line.from + ctx.activeParam.valueFrom;
      const vars = getDateTemplateVars();
      const options = [];

      if (paramDef.type === "boolean") {
        options.push(
          { label: "true", type: "keyword", detail: paramDef.default === true ? "default" : "" },
          { label: "false", type: "keyword", detail: paramDef.default === false ? "default" : "" }
        );
      } else if (paramDef.format === "date") {
        options.push(
          {
            label: "${YYYY}-${MM}-${DD}",
            type: "variable",
            detail: `Dynamic today (${vars.iso})`,
            info: "Expands to the current date when validated/enqueued.",
          },
          {
            label: vars.iso,
            type: "constant",
            detail: "Today (literal)",
          }
        );
      } else if (paramDef.format === "year") {
        options.push(
          { label: "${YYYY}", type: "variable", detail: `Dynamic year (${vars.YYYY})` },
          { label: vars.YYYY, type: "constant", detail: "Current year (literal)" }
        );
      } else if (context.explicit) {
        options.push(
          {
            label: "${YYYY}-${MM}-${DD}",
            type: "variable",
            detail: `Dynamic date (${vars.iso})`,
          },
          ...createVariableOptions()
        );
      }

      if (!options.length) return null;
      return {
        from,
        options,
        validFor: /^[^\s]*$/,
      };
    }

    return null;
  };
}

function createHoverTooltip(getCatalog) {
  return hoverTooltip((view, pos) => {
    const line = view.state.doc.lineAt(pos);
    const col = pos - line.from;
    const analysis = analyzeScriptLine(line.text);
    if (analysis.kind !== "command") return null;

    // Check if hovering over ${YYYY}, ${MM}, or ${DD}
    const varRegex = /\$\{(YYYY|MM|DD)\}/g;
    let m;
    while ((m = varRegex.exec(line.text)) !== null) {
      if (col >= m.index && col <= m.index + m[0].length) {
        const vars = getDateTemplateVars();
        const key = m[1];
        return {
          pos: line.from + m.index,
          end: line.from + m.index + m[0].length,
          above: true,
          create() {
            const dom = document.createElement("div");
            dom.className = "cm-help-popup cm-hover-card";
            dom.innerHTML = `<strong>${m[0]}</strong> &rarr; <code>${vars[key]}</code><div class="cm-help-desc">Expanded to current date component before parsing.</div>`;
            return { dom };
          },
        };
      }
    }

    const catalog = getCatalog();
    const commands = Array.isArray(catalog?.commands) ? catalog.commands : [];
    const categories = Array.isArray(catalog?.categories) ? catalog.categories : [];
    const categoryMap = new Map(categories.map((c) => [c.id, c]));
    const cmdDef = commands.find((c) => c.name === analysis.cmdToken.text);
    if (!cmdDef) return null;

    if (col >= analysis.cmdToken.from && col <= analysis.cmdToken.to) {
      return {
        pos: line.from + analysis.cmdToken.from,
        end: line.from + analysis.cmdToken.to,
        above: true,
        create() {
          const dom = buildCommandInfoNode(cmdDef, categoryMap);
          dom.classList.add("cm-hover-card");
          return { dom };
        },
      };
    }

    for (const p of analysis.params) {
      if (col >= p.nameFrom && col <= p.nameTo) {
        const paramDef = (cmdDef.params || []).find((item) => item.name === p.name);
        if (!paramDef) return null;
        return {
          pos: line.from + p.nameFrom,
          end: line.from + p.nameTo,
          above: true,
          create() {
            const dom = buildParamInfoNode(paramDef);
            dom.classList.add("cm-hover-card");
            return { dom };
          },
        };
      }
    }

    return null;
  });
}

export function getInlineHelpContext(view, catalog) {
  const pos = view.state.selection.main.head;
  const line = view.state.doc.lineAt(pos);
  const col = pos - line.from;
  const ctx = getCursorContext(line.text, col);

  if (ctx.kind === "empty" || ctx.kind === "comment") {
    return { mode: "idle", lineNumber: line.number };
  }

  const commands = Array.isArray(catalog?.commands) ? catalog.commands : [];
  const categories = Array.isArray(catalog?.categories) ? catalog.categories : [];
  const cmdDef = commands.find((c) => c.name === ctx.cmdToken.text);
  if (!cmdDef) {
    return {
      mode: "unknown",
      lineNumber: line.number,
      commandName: ctx.cmdToken.text,
    };
  }

  const catDef = categories.find((c) => c.id === cmdDef.category) || null;
  return {
    mode: "command",
    lineNumber: line.number,
    command: cmdDef,
    category: catDef,
    activeParamName: ctx.activeParam ? ctx.activeParam.name : null,
    usedParamNames: ctx.usedParamNames,
  };
}

export function applyScriptDiagnostics(view, errors) {
  const doc = view.state.doc;
  const diagnostics = [];
  for (const err of Array.isArray(errors) ? errors : []) {
    const lineNum = Math.max(1, Math.min(doc.lines, Number(err.line) || 1));
    const lineInfo = doc.line(lineNum);
    const colOffset = Math.max(0, (Number(err.column) || 1) - 1);
    const from = Math.min(lineInfo.from + colOffset, lineInfo.to);
    const to = Math.max(from, lineInfo.to);
    diagnostics.push({
      from,
      to,
      severity: "error",
      source: err.code || "script",
      message: err.message || "Validation error",
    });
  }
  view.dispatch(setDiagnostics(view.state, diagnostics));
}

export function renderScriptErrors(container, errors, view) {
  const list = Array.isArray(errors) ? errors : [];
  container.innerHTML = "";
  if (!list.length) {
    container.classList.add("hidden");
    return;
  }
  container.classList.remove("hidden");

  const ul = document.createElement("ul");
  ul.className = "script-errors-list";
  for (const err of list) {
    const li = document.createElement("li");
    li.className = "script-error-item";
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "script-error-jump";
    btn.innerHTML = `<span class="script-error-loc">Line ${err.line}</span><span class="script-error-msg"></span>`;
    btn.querySelector(".script-error-msg").textContent = err.message;
    btn.addEventListener("click", () => {
      if (!view) return;
      const doc = view.state.doc;
      const lineNum = Math.max(1, Math.min(doc.lines, Number(err.line) || 1));
      const lineInfo = doc.line(lineNum);
      const colOffset = Math.max(0, (Number(err.column) || 1) - 1);
      const pos = Math.min(lineInfo.from + colOffset, lineInfo.to);
      view.dispatch({
        selection: { anchor: pos },
        scrollIntoView: true,
      });
      view.focus();
    });
    li.append(btn);
    ul.append(li);
  }
  container.append(ul);
}

export function renderScriptInlineHelp(container, ctx) {
  container.innerHTML = "";

  if (!ctx || ctx.mode === "idle") {
    const hint = document.createElement("div");
    hint.className = "script-help-idle";
    hint.innerHTML =
      '<span>Syntax: <code>&lt;command_name&gt; param=value ...</code> — move cursor onto a command line for inline help.</span>';
    container.append(hint);
    return;
  }

  if (ctx.mode === "unknown") {
    const warn = document.createElement("div");
    warn.className = "script-help-unknown";
    const code = document.createElement("code");
    code.textContent = ctx.commandName;
    warn.append("Unknown command ", code, " — press Ctrl+Space to see available commands.");
    container.append(warn);
    return;
  }

  const { command, category, activeParamName, usedParamNames } = ctx;
  const head = document.createElement("div");
  head.className = "script-help-head";

  const cmdTitle = document.createElement("strong");
  cmdTitle.textContent = command.label || command.name;
  const cmdCode = document.createElement("code");
  cmdCode.textContent = command.name;
  head.append(cmdTitle, cmdCode);

  if (category) {
    const catTag = document.createElement("span");
    catTag.className = "script-help-cat";
    catTag.textContent = category.label;
    head.append(catTag);
  }

  if (command.description) {
    const desc = document.createElement("span");
    desc.className = "script-help-desc";
    desc.textContent = command.description;
    head.append(desc);
  }
  container.append(head);

  const params = Array.isArray(command.params) ? command.params : [];
  const paramsWrap = document.createElement("div");
  paramsWrap.className = "script-help-params";
  if (!params.length) {
    const none = document.createElement("span");
    none.className = "hint-text";
    none.textContent = "No parameters";
    paramsWrap.append(none);
  } else {
    for (const p of params) {
      const chip = document.createElement("span");
      const isActive = p.name === activeParamName;
      const isUsed = usedParamNames && usedParamNames.has(p.name);
      chip.className = `script-param-chip${isActive ? " is-active" : ""}${isUsed ? " is-used" : ""}`;
      chip.title = p.description || "";
      const nameEl = document.createElement("code");
      nameEl.textContent = `${p.name}=`;
      const metaEl = document.createElement("span");
      metaEl.textContent = `${formatParamTypeTag(p)}${p.required ? " *" : ""}`;
      chip.append(nameEl, metaEl);
      paramsWrap.append(chip);
    }
  }
  container.append(paramsWrap);

  if (activeParamName) {
    const activeDef = params.find((p) => p.name === activeParamName);
    if (activeDef && activeDef.description) {
      const activeDesc = document.createElement("div");
      activeDesc.className = "script-help-active-param";
      const strong = document.createElement("strong");
      strong.textContent = `${activeDef.name}: `;
      activeDesc.append(strong, activeDef.description);
      container.append(activeDesc);
    }
  }
}

const FLOATING_HELP_ENABLED_KEY = "mex_puppet_script_inline_help_v1";

function loadFloatingHelpEnabled() {
  try {
    const raw = localStorage.getItem(FLOATING_HELP_ENABLED_KEY);
    return raw === null ? true : raw === "true";
  } catch {
    return true;
  }
}

function saveFloatingHelpEnabled(enabled) {
  try {
    localStorage.setItem(FLOATING_HELP_ENABLED_KEY, enabled ? "true" : "false");
  } catch {
    // ignore storage errors
  }
}

function buildInlineHelpContextKey(ctx) {
  if (!ctx || ctx.mode === "idle") return "idle";
  if (ctx.mode === "unknown") return `unknown:${ctx.commandName || ""}`;
  const used = ctx.usedParamNames ? [...ctx.usedParamNames].sort().join(",") : "";
  return `command:${ctx.command?.name || ""}|${ctx.activeParamName || ""}|${used}`;
}

export function createFloatingInlineHelp(editorHost, { toggleBtn = null } = {}) {
  const overlay = document.createElement("div");
  overlay.className = "script-help-overlay";
  overlay.setAttribute("role", "region");
  overlay.setAttribute("aria-label", "Command inline help");
  overlay.setAttribute("aria-live", "polite");

  const dismissBtn = document.createElement("button");
  dismissBtn.type = "button";
  dismissBtn.className = "script-help-dismiss";
  dismissBtn.title = "Dismiss help for this line (Esc)";
  dismissBtn.setAttribute("aria-label", "Dismiss inline help");
  dismissBtn.innerHTML = "&times;";

  const body = document.createElement("div");
  body.className = "script-help-overlay-body";

  overlay.append(dismissBtn, body);
  editorHost.append(overlay);

  let enabled = loadFloatingHelpEnabled();
  let lastCtx = null;
  let lastKey = null;
  let dismissedLine = null;
  let visible = false;

  const syncToggleBtn = () => {
    if (!toggleBtn) return;
    toggleBtn.classList.toggle("is-active", enabled);
    toggleBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
    toggleBtn.title = enabled
      ? "Hide floating command help overlay"
      : "Show floating command help overlay";
  };

  const applyVisibility = () => {
    const hasContent = Boolean(lastCtx && lastCtx.mode !== "idle");
    const isDismissed =
      dismissedLine !== null && lastCtx && lastCtx.lineNumber === dismissedLine;
    const shouldShow = enabled && hasContent && !isDismissed;
    visible = shouldShow;
    overlay.classList.toggle("is-visible", shouldShow);
    overlay.setAttribute("aria-hidden", shouldShow ? "false" : "true");
  };

  const update = (ctx) => {
    if (ctx && dismissedLine !== null && ctx.lineNumber !== dismissedLine) {
      dismissedLine = null;
    }
    lastCtx = ctx || null;
    const key = buildInlineHelpContextKey(lastCtx);
    if (key !== lastKey) {
      lastKey = key;
      if (lastCtx && lastCtx.mode !== "idle") {
        renderScriptInlineHelp(body, lastCtx);
      }
    }
    applyVisibility();
  };

  const dismiss = () => {
    if (!visible) return false;
    dismissedLine = lastCtx ? lastCtx.lineNumber : -1;
    applyVisibility();
    return true;
  };

  dismissBtn.addEventListener("mousedown", (event) => {
    event.preventDefault();
  });
  dismissBtn.addEventListener("click", () => {
    dismiss();
  });

  if (toggleBtn) {
    toggleBtn.addEventListener("click", () => {
      enabled = !enabled;
      saveFloatingHelpEnabled(enabled);
      if (enabled) {
        dismissedLine = null;
      }
      syncToggleBtn();
      applyVisibility();
    });
    syncToggleBtn();
  }

  applyVisibility();

  return {
    element: overlay,
    update,
    dismiss,
    isVisible: () => visible,
    dispose() {
      overlay.remove();
    },
  };
}

export function createCommandScriptEditor({
  parent,
  initialDoc = "",
  getCatalog,
  onDocChange,
  onCursorContextChange,
  onEscape,
  onSaveShortcut,
  onValidateShortcut,
  onEnqueueShortcut,
}) {
  const customKeyBindings = [
    {
      key: "Mod-Enter",
      run: () => {
        if (onValidateShortcut) onValidateShortcut();
        return true;
      },
    },
    {
      key: "Mod-Shift-Enter",
      run: () => {
        if (onEnqueueShortcut) onEnqueueShortcut();
        return true;
      },
    },
    {
      key: "Ctrl-Space",
      run: startCompletion,
    },
  ];

  if (onSaveShortcut) {
    customKeyBindings.unshift({
      key: "Mod-s",
      preventDefault: true,
      run: () => {
        onSaveShortcut();
        return true;
      },
    });
  }

  const extensions = [
    lineNumbers(),
    lintGutter(),
    highlightActiveLineGutter(),
    highlightActiveLine(),
    history(),
    drawSelection(),
    dropCursor(),
    bracketMatching(),
    commandScriptLanguage,
    syntaxHighlighting(catppuccinHighlightStyle),
    catppuccinTheme,
    placeholder(
      "# Enter one command per line (Ctrl+Space for autocomplete)\n# Variables: ${YYYY} ${MM} ${DD}\nopen_login\nlogin\nset_download_subdir subdir=${YYYY}-${MM}-${DD}\nexport_inventario ref_date=${YYYY}-${MM}-${DD}"
    ),
    autocompletion({
      override: [createCompletionSource(getCatalog)],
      activateOnTyping: true,
      icons: false,
    }),
    createHoverTooltip(getCatalog),
    keymap.of([
      ...customKeyBindings,
      ...completionKeymap,
      ...(onEscape
        ? [
            {
              key: "Escape",
              run: () => Boolean(onEscape()),
            },
          ]
        : []),
      ...defaultKeymap,
      ...historyKeymap,
    ]),
    EditorView.updateListener.of((update) => {
      if (update.docChanged && onDocChange) {
        onDocChange(update.state.doc.toString());
      }
      if ((update.selectionSet || update.docChanged) && onCursorContextChange) {
        onCursorContextChange(getInlineHelpContext(update.view, getCatalog()));
      }
    }),
  ];

  const state = EditorState.create({
    doc: initialDoc,
    extensions,
  });

  return new EditorView({ state, parent });
}
