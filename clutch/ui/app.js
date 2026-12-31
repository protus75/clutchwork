import { App, applyDocumentTheme, applyHostStyleVariables } from "@modelcontextprotocol/ext-apps";
import { z } from "zod";
import { renderGraph } from "../../vscode-clutchwork/media/graph.js";
import { createTicketsView } from "../../vscode-clutchwork/media/view.js";
import { createDetailView } from "../../vscode-clutchwork/media/detail.js";
import { createBoxView } from "../../vscode-clutchwork/media/box.js";

export function createHttpAppAdapter(fetchFn = globalThis.fetch) {
  return {
    readOnly: true,
    async connect() {},
    getHostContext: () => ({}),
    getHostCapabilities: () => ({}),
    async callServerTool({ name, arguments: args }) {
      if (name !== "clutch_app_snapshot") throw new Error("Read-only viewer");
      const query = args?.project ? "?project=" + encodeURIComponent(args.project) : "";
      const response = await fetchFn("/api/snapshot" + query, { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      return { structuredContent: await response.json() };
    }
  };
}

export async function createDashboardApp(options = {}) {
  const http = Boolean(options.http) || (typeof window !== "undefined" && typeof window.location !== "undefined" &&
    (window.location.protocol === "http:" || window.location.protocol === "https:") && window.self === window.top);
  const app = options.app || (http ? createHttpAppAdapter() : new App({ name: "ClutchWork", version: "1.0.0" }));
  const readOnly = () => app.readOnly || snap?.readOnly;
  const root = options.root || document.getElementById("dashboard");
  let snap, focus, explicitRepo = "", fileOpen = true, inFlight = 0, connected = false;
  let selectedProject = "";
  const waiting = [];
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const button = (label, action) => { const n = el("button", label); n.addEventListener("click", () => { clearNotice(); Promise.resolve(action()).catch(showError); }); return n; };
  const notice = el("div", "", "notice");
  notice.hidden = true;
  let noticeTransient = false;
  function clearNotice() { noticeTransient = false; notice.replaceChildren(); notice.hidden = true; notice.className = "notice"; }
  function showError(error, { transient = false } = {}) {
    noticeTransient = transient || (error !== null && typeof error === "object" && !error.toolError);
    notice.className = "notice"; notice.hidden = false; notice.setAttribute("role", "alert");
    const content = el("div", undefined, "notice-content");
    content.append(el("strong", `⚠ ${error?.code || "Error"}`), el("div", error?.message || String(error)));
    if (error?.pavedRoad) content.append(el("div", error.pavedRoad));
    notice.replaceChildren(content, button("Dismiss", clearNotice));
  }
  function loading(repo) {
    workspacePanel.hidden = true;
    docsPanel.hidden = true;
    snap = undefined; focus = undefined; ticketsView.setPinned(undefined);
    for (const node of [ticketsHeader, ticketsList, detail, actions, steps, boxHeader, boxList, boxActions, stats, help]) node.replaceChildren();
    notice.className = "notice notice-loading"; notice.hidden = false; notice.setAttribute("role", "status"); notice.textContent = `Loading ${repo || "active project"}...`;
  }
  async function callTool(name, args = {}, { auto = false } = {}) {
    const repo = explicitRepo || (auto ? "" : snap?.root || "");
    if (inFlight >= 4) await new Promise(resolve => waiting.push(resolve));
    else inFlight++;
    try {
      const result = await app.callServerTool({ name, arguments: { ...args, ...(repo ? { repo } : {}) } });
      if (result.isError) { const error = new Error(result.structuredContent?.message || result.content?.[0]?.text || "Tool failed"); error.toolError = true; error.code = result.structuredContent?.code; error.pavedRoad = result.structuredContent?.paved_road; throw error; }
      return result.structuredContent;
    } finally { if (waiting.length) waiting.shift()(); else inFlight--; }
  }
  async function openFile(path) {
    if (!fileOpen || !path) return;
    const absolute = path.startsWith("/") ? path : `${snap.root.replace(/\/$/, "")}/${path}`;
    const uri = `file://${absolute.split("/").map(encodeURIComponent).join("/")}`;
    try {
      const result = await app.request({ method: "com.google.antigravity/toggle-aux-pane", params: { tabType: "fileView", uri } }, z.object({}).passthrough());
      if (result?.isError) { fileOpen = false; showError("File opening is unavailable in this host."); }
    } catch (error) {
      if (error.code !== -32601) throw error;
      fileOpen = false; showError("File opening is unavailable in this host.");
    }
  }
  async function sendPrompt(kind, stems = [], background = false) {
    if (!app.getHostCapabilities()?.message) return;
    const result = await callTool("clutch_prompt", { kind, stems });
    await app.sendMessage({ role: "user", content: [{ type: "text", text: result.text }], ...(background ? { _meta: { "com.google.antigravity/message": { target: "new" } } } : {}) });
  }
  function select(kind, id) {
    focus = id ? { kind, id } : undefined;
    if (snap) { renderDetail(); renderActions(); }
  }
  function attachContext(kind, id) {
    const row = kind === "ticket" ? snap?.rows.find(r => r.stem === id) : snap?.box.find(r => r.id === id);
    if (row?.path && app.getHostCapabilities()?.updateModelContext) {
      const absolute = row.path.startsWith("/") ? row.path : `${snap.root}/${row.path}`;
      app.updateModelContext({ content: [{ type: "resource_link", uri: `file://${absolute.split("/").map(encodeURIComponent).join("/")}`, name: id }] }).catch(showError);
    }
  }
  const host = { callTool, openFile, sendPrompt, openHelp: topic => { const link = snap?.help[topic]?.link; if (link?.path) return openFile(link.path); if (link?.url) window.open(link.url, "_blank"); } };
  const svgIcon = (path, color = "muted") => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 16 16"); svg.setAttribute("width", "14"); svg.setAttribute("height", "14");
    svg.classList.add("step-icon"); svg.style.color = `var(--clutch-icon-${color})`;
    const shape = document.createElementNS("http://www.w3.org/2000/svg", "path");
    shape.setAttribute("d", path); shape.setAttribute("fill", "currentColor"); svg.append(shape); return svg;
  };
  const iconPaths = { play: "M4 2v12l9-6z", stop: "M3 3h10v10H3z", refresh: "M8 1a7 7 0 1 0 7 7h-2a5 5 0 1 1-1-3L9 5v2h6V1l-2 2A7 7 0 0 0 8 1z", gear: "M7 1h2l1 2 2-1 2 2-1 2 2 1v2l-2 1 1 2-2 2-2-1-1 2H7l-1-2-2 1-2-2 1-2-2-1V7l2-1-1-2 2-2 2 1zm1 4a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", folder: "M1 3h5l2 2h7v8H1z", warning: "M8 1 0 15h16zm-1 5h2v4H7zm0 5h2v2H7z" };
  const iconButton = (label, icon, action) => { const n = button(label, action); n.prepend(svgIcon(iconPaths[icon])); return n; };
  const repoInput = el("input"); repoInput.placeholder = "Repository path";
  const repoButton = button("Load repository", () => { explicitRepo = repoInput.value.trim(); repoOpen = false; loading(explicitRepo); return refresh({ force: true, loading: true }); });
  const repoSwitcher = el("div", undefined, "repo-switcher"); repoSwitcher.append(repoInput, repoButton);
  let repoOpen = false, boxInitialized = false, hydrated = false, refreshing = false, timer;
  let refreshGen = 0, statsGen = 0, configRoot = null;
  let refreshSeconds = 15, playAction = "drain", recentRepos = [];
  let historyLimits = { merged: 20, resolvedBox: 20, steps: 20 };
  const toolbar = el("header", undefined, "top-bar"), promptBar = el("details", undefined, "agent-actions");
  const ticketsHeader = el("div", undefined, "view-header"), ticketsList = el("div"), actions = el("div", undefined, "toolbar"), detail = el("div");
  const boxHeader = el("div", undefined, "view-header"), boxList = el("div"), boxActions = el("div", undefined, "toolbar"), steps = el("div"), stats = el("div", undefined, "stats-list"), help = el("div");
  const windowSelect = el("select"); for (const w of ["24h", "7d", "30d", "20t"]) { const o = el("option", w); o.value = w; windowSelect.append(o); } windowSelect.value = "7d";
  const sections = {}, bodies = {}; let dragged;
  for (const [key, name, opened] of [["details", "Details", true], ["steps", "Recent Steps", true], ["tickets", "Tickets", true], ["box", "Suggestion Box", false], ["stats", "Stats", false], ["settings", "Settings", false], ["help", "Help & Lifecycle", false]]) {
    const section = el("details", undefined, "sidebar-section"), summary = el("summary"), body = el("div", undefined, "section-body"), resizer = el("div", undefined, "section-resizer"), controls = el("span", undefined, "section-controls"); section.dataset.section = key; section.open = opened; section.addEventListener("toggle", () => { if (hydrated) { persist(); if (key === "stats") { if (section.open) loadStats().catch(showError); else statsGen++; } } });
    for (const [label, direction] of [["▲", -1], ["▼", 1]]) { const move = el("button", label); move.addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); const siblings = Array.from(root.children).filter(n => n.className === "sidebar-section"); const target = siblings[siblings.indexOf(section) + direction]; if (target) root.insertBefore(section, direction < 0 ? target : target.nextSibling); persist(); }); controls.append(move); }
    summary.draggable = true; summary.addEventListener("dragstart", () => { dragged = section; }); summary.addEventListener("dragover", e => e.preventDefault()); summary.addEventListener("drop", e => { e.preventDefault(); if (dragged && dragged !== section) { const siblings = Array.from(root.children); root.insertBefore(dragged, siblings.indexOf(dragged) < siblings.indexOf(section) ? section.nextSibling : section); } dragged = undefined; persist(); });
    resizer.addEventListener("pointerdown", e => { e.preventDefault(); const previousSelection = document.body.style.userSelect; document.body.style.userSelect = "none"; resizer.setPointerCapture?.(e.pointerId); const start = e.clientY, height = body.getBoundingClientRect().height; const move = e => { body.style.height = `${Math.max(60, height + e.clientY - start)}px`; }; const up = () => { document.body.style.userSelect = previousSelection; window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); persist(); }; window.addEventListener("pointermove", move); window.addEventListener("pointerup", up); });
    summary.append(el("span", name, "section-title"), el("span", "", "section-count"), controls); section.append(summary, body, resizer); sections[key] = section; bodies[key] = body;
  }
  function persist() {
    if (!hydrated || readOnly()) return;
    const state = { order: Array.from(root.children).filter(n => n.dataset.section).map(n => n.dataset.section), open: {}, heights: {}, refreshSeconds, statsWindow: windowSelect.value, playAction, historyLimits: { ...historyLimits } };
    for (const [key, section] of Object.entries(sections)) { state.open[key] = section.open; if (bodies[key].style.height) state.heights[key] = parseFloat(bodies[key].style.height); }
    callTool("clutch_app_ui_state", { action: "set", state }, { auto: true }).catch(showError);
  }
  function schedule() { if (timer) clearInterval(timer); timer = refreshSeconds ? setInterval(() => (!readOnly() || !document.hidden) && refresh({ poll: true }), refreshSeconds * 1000) : undefined; }
  const settings = el("div", undefined, "settings-group"), configInputs = {}, dirtyConfig = new Set();
  function control(label, type, value, change) { const row = el("label", undefined, "settings-row"), input = el(type === "select" ? "select" : "input"); row.append(el("span", label), input); if (type === "select") for (const v of value) { const option = el("option", v); option.value = v; input.append(option); } else input.type = type; if (change) input.addEventListener("change", () => change(input)); settings.append(row); return input; }
  const refreshInput = control("Refresh seconds", "number", null, n => { refreshSeconds = Math.max(0, Math.round(Number(n.value)) || 0); n.value = refreshSeconds; schedule(); persist(); });
  refreshInput.step = 1;
  const statsInput = control("Stats window", "select", ["24h", "7d", "30d", "20t"], n => { windowSelect.value = n.value; persist(); if (sections.stats.open) loadStats().catch(showError); else statsGen++; });
  windowSelect.addEventListener("change", () => { statsInput.value = windowSelect.value; persist(); if (sections.stats.open) loadStats().catch(showError); else statsGen++; });
  const playInput = control("Default play action", "select", ["drain", "serve"], n => { playAction = n.value; persist(); refresh({ force: true }); });
  const historyInputs = {};
  function syncHistoryInput(key) {
    const input = historyInputs[key], value = String(historyLimits[key]);
    input.replaceChildren(...[...new Set(["0", "20", "50", "100", "all", value])].map(v => { const option = el("option", v); option.value = v; return option; }));
    input.value = value;
  }
  function setHistory(key, value) { historyLimits[key] = value; syncHistoryInput(key); persist(); return refresh({ force: true }); }
  for (const [key, label] of [["merged", "Merged tickets history"], ["resolvedBox", "Resolved box history"], ["steps", "Recent steps history"]]) {
    historyInputs[key] = control(label, "select", [], n => setHistory(key, n.value === "all" ? "all" : Number(n.value)));
    syncHistoryInput(key);
  }
  const historyFooters = Object.fromEntries(["merged", "resolvedBox", "steps"].map(key => [key, el("div", undefined, "history-footer")]));
  function renderHistory(key) {
    const footer = historyFooters[key], history = snap.history?.[key];
    footer.replaceChildren(); footer.hidden = !history || history.shown >= history.total;
    if (!footer.hidden) footer.append(el("span", `Showing ${history.shown} of ${history.total}`), button("Show more", () => setHistory(key, Math.min(history.shown + 50, history.total))), button("Show all", () => setHistory(key, "all")));
  }
  for (const [key, label, type] of [["retro.enabled", "Retro enabled", "checkbox"], ["retro.merges.enabled", "Retro merges enabled", "checkbox"], ["retro.merges.every", "Retro merges every", "number"], ["retro.settled.enabled", "Retro settled enabled", "checkbox"], ["retro.settled.every", "Retro settled every", "number"], ["retro.spikes.enabled", "Retro spikes enabled", "checkbox"], ["retro.spikes.count", "Retro spikes count", "number"], ["scheduler.parallel.enabled", "Parallel enabled", "checkbox"], ["scheduler.parallel.max_runs", "Parallel max runs", "number"]]) { const input = configInputs[key] = control(label, type); for (const event of ["input", "change"]) input.addEventListener(event, () => dirtyConfig.add(key)); }
  settings.append(button("Save config.yaml", async () => { if (!snap?.root) return; const updates = {}; for (const [path, input] of Object.entries(configInputs)) { const parts = path.split("."); let target = updates; for (const part of parts.slice(0, -1)) target = target[part] ||= {}; target[parts.at(-1)] = input.type === "checkbox" ? input.checked : Number(input.value); } await callTool("clutch_app_config", { action: "set", updates }); dirtyConfig.clear(); await refresh({ force: true }); }), button("Open config.yaml", () => openFile(snap?.configPath)));
  bodies.settings.append(settings);
  bodies.tickets.append(ticketsHeader, ticketsList, historyFooters.merged); bodies.details.append(detail, actions); bodies.steps.append(steps, historyFooters.steps);
  bodies.box.append(boxHeader, boxActions, boxList, historyFooters.resolvedBox); bodies.stats.append(windowSelect, stats); bodies.help.append(help);
  const workspacePanel = el("details", undefined, "workspace-panel");
  workspacePanel.open = true;
  workspacePanel.hidden = true;
  const docsPanel = el("details", undefined, "docs-panel");
  docsPanel.open = true;
  docsPanel.hidden = true;
  const proposals = new Map();
  root.replaceChildren(toolbar, repoSwitcher, notice, promptBar, workspacePanel, docsPanel, ...Object.values(sections));

  function renderDocs() {
    const docs = snap?.docsets;
    docsPanel.hidden = !docs?.items?.length;
    if (docsPanel.hidden) return;
    const counts = docs.counts;
    const summary = el("summary", `Documents (${counts.docsets}) · ${counts.stale} stale · ${counts.diverged} diverged · ${counts.drifted} drifted`);
    summary.title = snap.help?.[docs.help?.docsets]?.text || "";
    docsPanel.replaceChildren(summary);
    function choices(name, tags) {
      const picker = el("select", undefined, `doc-${name}-select`);
      picker.setAttribute("aria-label", name);
      for (const tag of tags) {
        const option = el("option", tag);
        option.value = tag;
        picker.append(option);
      }
      picker.value = tags[0];
      return picker;
    }
    function report(text) {
      notice.hidden = false;
      notice.textContent = text;
    }
    for (const item of docs.items) {
      const card = el("div", undefined, "docset-card");
      docsPanel.append(card);
      const status = button("Refresh Status", async () => {
        await callTool("clutch_doc_status", {paths: [item.manifestPath]});
        await refresh({force: true});
        report("Document status refreshed");
      });
      if (item.error) {
        card.append(el("div", item.error), status);
        continue;
      }
      const label = item.scope ? `${item.scope}: ${item.canonicalRel}` : item.canonicalRel;
      card.append(button(label, () => openFile(item.canonicalPath)),
        el("div", `${item.sectionCount} sections · ${item.counts.derived} derived · ${item.counts.missing} missing`));
      const controls = el("div", undefined, "docset-controls");
      const lens = choices("lens", docs.reviewLenses);
      const format = choices("format", docs.renderFormats);
      const theme = choices("theme", docs.renderThemes);
      const updateTheme = () => { theme.disabled = !docs.themeFormats.includes(format.value); };
      format.addEventListener("change", updateTheme);
      updateTheme();
      const derive = button("Derive Stale", async () => {
        await callTool("clutch_doc_derive", {docset: item.manifestPath, stale: true});
        await refresh({force: true});
      });
      derive.disabled = !item.hasStale;
      controls.append(status, lens, button("Review", async () => {
        const {report: result} = await callTool("clutch_doc_review", {lens: lens.value, path: item.canonicalPath});
        report(`${result.verdict} — ${result.summary}`);
      }), derive, format, theme, button("Render", async () => {
        const result = await callTool("clutch_doc_render", {input: item.canonicalPath, format: format.value, ...(theme.disabled ? {} : {theme: theme.value})});
        report(result.output || result.content);
      }));
      card.append(controls);
      function stateRow(entry) {
        const row = el("div", undefined, "doc-derived-row");
        row.append(el("span", entry.path), el("span", entry.state, "doc-state-badge"));
        card.append(row);
        return row;
      }
      for (const derived of item.derived) {
        const row = stateRow(derived);
        const path = proposals.get(derived.fullPath);
        if (path) {
          const actions = el("div", undefined, "doc-proposal-actions");
          actions.append(button("View proposal", () => openFile(path)));
          for (const [label, action] of [["Accept", "accept"], ["Reject", "reject"]]) {
            actions.append(button(label, async () => {
              await callTool("clutch_doc_fold", {action, path});
              proposals.delete(derived.fullPath);
              await refresh({force: true});
            }));
          }
          row.append(actions);
        } else if (derived.canFold) {
          row.append(button("Fold", async () => {
            const result = await callTool("clutch_doc_fold", {action: "fold", path: derived.fullPath});
            if (result.proposal_path) proposals.set(derived.fullPath, result.proposal_path);
            renderDocs();
          }));
        }
      }
      for (const artifact of item.renderArtifacts) stateRow(artifact);
    }
  }

  const workspaceRows = new Map();
  function renderWorkspace() {
    const ws = snap.workspace;
    workspaceRows.clear();
    workspacePanel.hidden = !ws;
    if (!ws) return;
    selectedProject = ws.selectedProject || "";
    const summary = el("summary", "Workspace");
    summary.append(el("span", Object.entries(ws.counts).map(([key, count]) => `${count} ${key}`).join(" · "), "section-count"));
    const controls = el("div", undefined, "workspace-controls");
    const picker = el("select", undefined, "project-select");
    picker.setAttribute("aria-label", "Filter project");
    for (const choice of ws.projectChoices) {
      const option = el("option", choice.label);
      option.value = choice.value;
      picker.append(option);
    }
    picker.value = selectedProject;
    picker.addEventListener("change", () => {
      selectedProject = picker.value;
      refresh({ force: true });
    });
    controls.append(picker);
    const queues = el("div", undefined, "workspace-queues");
    function rowNode(row, cls) {
      const node = el("div", undefined, cls);
      node.tabIndex = 0;
      node.setAttribute("role", "button");
      const choose = () => select(row.ticketId ? "dbTicket" : "queueRow", row.ticketId || row.id);
      node.addEventListener("click", choose);
      node.addEventListener("keydown", e => {
        if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); }
      });
      node.append(el("span", row.label), el("span", `${row.priority} · ${row.state}`, "section-count"));
      workspaceRows.set(row.id || row.ticketId, row);
      return node;
    }
    for (const key of ws.queueOrder) {
      const block = el("div", undefined, `queue-block queue-${key}`);
      const heading = el("div", `${key} (${ws.counts[key]})`, "queue-heading");
      heading.title = snap.help?.[ws.help?.[key]]?.text || "";
      block.append(heading);
      for (const row of ws.queues[key]) block.append(rowNode(row, "queue-row"));
      queues.append(block);
    }
    const tickets = el("div", undefined, "queue-block workspace-tickets");
    tickets.append(el("div", `Tickets (${ws.counts.tickets})`, "queue-heading"));
    for (const ticket of ws.tickets) {
      const node = rowNode(ticket, "db-ticket-row");
      for (const artifact of ticket.artifacts) node.append(el("span", `${artifact.stage}:${artifact.status}`, "artifact-badge"));
      tickets.append(node);
    }
    workspacePanel.replaceChildren(summary, controls, queues, tickets);
  }
  function renderDetail() {
    if (focus?.kind === "dbTicket" || focus?.kind === "queueRow") {
      const row = workspaceRows.get(focus.id);
      if (row) {
        const content = el("div", undefined, "workspace-detail");
        for (const part of row.detail) content.append(el("strong", part.heading), el("div", part.text));
        for (const a of row.artifacts || []) content.append(el("div", `#${a.attempt} · ${a.stage}:${a.status} · ${a.branchSha || ""} · ${a.evidenceCallId || ""} · ${a.createdAt}`));
        detail.replaceChildren(content);
        return;
      }
      focus = undefined;
    }
    if (readOnly()) detail.textContent = "Select a queue row or ticket for details.";
    else detailView.render(snap, focus);
  }
  const menu = el("div", undefined, "context-menu"); menu.hidden = true; root.append(menu);
  function closeMenu() { menu.hidden = true; menu.replaceChildren(); }
  document.addEventListener("click", e => { if (!menu.contains(e.target)) closeMenu(); });
  window.addEventListener("keydown", e => { if (e.key === "Escape") { closeMenu(); ticketsView.setPinned(undefined); } });
  function showMenu(e) { e.preventDefault(); menu.replaceChildren(); menu.hidden = false; menu.style.left = `${e.clientX}px`; menu.style.top = `${e.clientY}px`; }
  function menuItem(parent, label, action) { parent.append(button(label, async () => { closeMenu(); await action(); })); }
  const mutate = async (name, args) => { await callTool(name, args); await refresh({ force: true }); };
  const ticketEntries = new WeakMap(), boxEntries = new WeakMap();
  function ticketContext(node, row) {
    const first = !ticketEntries.has(node); ticketEntries.set(node, { row }); if (!first) return;
    node.addEventListener("click", () => attachContext("ticket", ticketEntries.get(node).row.stem));
    node.addEventListener("contextmenu", e => {
      const { row } = ticketEntries.get(node); select("ticket", row.stem); showMenu(e);
      const groups = [[], [], [], []];
      groups[0].push(() => menuItem(menu, "Open ticket.md", () => openFile(row.path)));
      if (row.menu.clutchCopyStem === "on") groups[0].push(() => menuItem(menu, "Copy Stem", async () => {
        try { if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(row.stem); return; } } catch (_) { /* Try the fallback. */ }
        const textarea = el("textarea"); textarea.value = row.stem; document.body.append(textarea);
        try { textarea.select(); if (!document.execCommand("copy")) throw new Error("Could not copy ticket stem."); }
        finally { textarea.remove(); }
      }));
      if (row.menu.clutchRunsBefore === "on") groups[1].push(() => { const sub = el("div", undefined, "submenu"); sub.hidden = true; const toggle = button("Run before...", () => { sub.hidden = !sub.hidden; }); menu.append(toggle, sub); const selected = new Set(row.runsBeforeChoices.filter(c => c.picked).map(c => c.label)); for (const choice of row.runsBeforeChoices) { const label = el("label"), input = el("input"); input.type = "checkbox"; input.checked = choice.picked; input.addEventListener("change", () => { if (input.checked) selected.add(choice.label); else selected.delete(choice.label); }); label.append(input, el("span", choice.label)); sub.append(label); } menuItem(sub, "Set runs before", () => mutate("clutch_ticket_order", { stem: row.stem, runs_before: [...selected] })); });
      if (row.menu.clutchPriority === "on") groups[1].push(() => { const sub = el("div", undefined, "submenu"); sub.hidden = true; menu.append(button("Set priority...", () => { sub.hidden = !sub.hidden; }), sub); for (const choice of row.priorityChoices) menuItem(sub, choice.label, () => mutate("clutch_ticket_order", { stem: row.stem, priority: choice.label })); });
      if (row.menu.clutchLint === "on") groups[1].push(() => menuItem(menu, "Lint", async () => { const result = await callTool("clutch_ticket_lint", { stems: [row.stem] }); notice.className = "notice notice-loading"; notice.hidden = false; notice.textContent = `${result.valid}/${result.total} valid`; }));
      for (const [label, key, tool] of [["Confirm (keep)", "clutchConfirm", "clutch_app_ticket_confirm"], ["Reject (kill)", "clutchReject", "clutch_app_ticket_reject"]]) if (row.menu[key] === "on") groups[2].push(() => menuItem(menu, label, () => mutate(tool, { stem: row.stem })));
      if (app.getHostCapabilities()?.message) for (const [kind, key] of [["diagnose", "clutchAskDiagnose"], ["review", "clutchAskReview"], ["drafts", "clutchAskDrafts"]]) if (row.menu[key] === "on") groups[3].push(() => menuItem(menu, `Ask Agent: ${kind}`, () => sendPrompt(kind, kind === "drafts" ? [] : [row.stem])));
      let previous = false; for (const group of groups) if (group.length) { if (previous) menu.append(el("hr", undefined, "menu-sep")); group.forEach(render => render()); previous = true; }

    });
  }
  function boxContext(node, row, ids) {
    const first = !boxEntries.has(node); boxEntries.set(node, { row, ids }); if (!first) return;
    node.addEventListener("click", () => attachContext("box", boxEntries.get(node).row.id));
    node.addEventListener("contextmenu", e => {
      const { row, ids } = boxEntries.get(node); showMenu(e);
      const selected = ids.map(id => snap.box.find(r => r.id === id));
      for (const [label, key, tool] of [["Triage", "clutchTriage", "clutch_box_triage"], ["Dismiss", "clutchDismiss", "clutch_box_dismiss"]]) if (selected.length && selected.every(r => r && r.menu[key] === "on")) menuItem(menu, label, () => mutate(tool, { ids }));
      if (app.getHostCapabilities()?.message) menuItem(menu, "Ask Agent: discuss", () => sendPrompt("box", ids));
      if (row.path) menuItem(menu, "Open message file", () => openFile(row.path)); if (row.link) menuItem(menu, "Open ticket/record", () => openFile(row.link));
    });
  }
  const ticketsView = createTicketsView({ header: ticketsHeader, list: ticketsList, renderGraph, host: { ...host, onFocus: id => select("ticket", id), onRowContext: ticketContext } });
  const detailView = createDetailView({ detail, host });
  const boxView = createBoxView({ header: boxHeader, list: boxList, host: { ...host, onFocus: id => select("box", id), onRowContext: boxContext } });
  function renderActions() {
    if (!snap || readOnly()) return;
    const row = focus?.kind === "ticket" ? snap.rows.find(r => r.stem === focus.id) : undefined;
    actions.replaceChildren(); boxActions.replaceChildren();
    if (row) {
      const mutate = async (name, args) => { await callTool(name, args); await refresh({ force: true }); };
      for (const [label, key, name] of [["Confirm", "clutchConfirm", "clutch_app_ticket_confirm"], ["Reject", "clutchReject", "clutch_app_ticket_reject"]]) if (row.menu[key] === "on") actions.append(button(label, () => mutate(name, { stem: row.stem })));
      if (row.menu.clutchPriority === "on") { const choice = el("select"); for (const item of row.priorityChoices) { const o = el("option", item.label); o.value = item.label; choice.append(o); } choice.value = row.priority; actions.append(choice, button("Set priority", () => mutate("clutch_ticket_order", { stem: row.stem, priority: choice.value }))); }
      if (row.menu.clutchRunsBefore === "on") { const choice = el("select"); choice.multiple = true; for (const item of row.runsBeforeChoices) { const o = el("option", item.label); o.value = item.label; o.selected = item.picked; choice.append(o); } actions.append(choice, button("Set runs before", () => mutate("clutch_ticket_order", { stem: row.stem, runs_before: Array.from(choice.selectedOptions, o => o.value) }))); }
    }
    if ((snap.boxCounts?.pending ?? 0) > 0) boxActions.append(button("Bulk Triage", () => mutate("clutch_box_triage", { ids: [] })));
    const ids = boxView.getSelected(); const selected = ids.map(id => snap.box.find(r => r.id === id)).filter(Boolean);
    for (const [label, key, tool] of [["Triage", "clutchTriage", "clutch_box_triage"], ["Dismiss", "clutchDismiss", "clutch_box_dismiss"]]) if (selected.length && selected.every(r => r.menu[key] === "on")) boxActions.append(button(label, async () => { await callTool(tool, { ids }); await refresh({ force: true }); }));
  }
  function statsRow(row) {
    const node = el(row.children.length ? "details" : "div", undefined, "stats-row");
    const line = row.children.length ? el("summary") : node; line.title = row.tooltip || "";
    line.append(el("span", row.label, "stats-label"), el("span", row.description, "stats-desc"));
    if (row.children.length) { node.append(line); for (const child of row.children) node.append(statsRow(child)); }
    return node;
  }
  async function loadStats() {
    if (!snap?.root) return;
    const generation = refreshGen, request = ++statsGen, window = windowSelect.value;
    try {
      const result = await callTool("clutch_app_stats", { window, tree: true });
      if (generation === refreshGen && request === statsGen && sections.stats.open && window === windowSelect.value) stats.replaceChildren(...result.tree.map(statsRow));
    } catch (error) { if (generation === refreshGen && request === statsGen) throw error; }
  }
  const shapes = { meta: "M3 1h7l3 3v11H3z", doc_fold: "M2 2h12v12H2zm2 3h8v1.5H4zm0 3h5v1.5H4zm0 3h8v1.5H4z", doc_derive: "M2 2h6v5H2zm8 0h4v4h-4zm-8 7h5v5H2zm7 1h5v4H9z", doc_draft: "M2 1h7l4 4v10H2zm5 5v3H4v1h3v3h1v-3h3V9H8V6z", doc_review: "M1 2Q5 1 7.5 3V14Q5 12 1 13ZM15 2Q11 1 8.5 3V14Q11 12 15 13Z", review_visual: "M1 4h3l1-2h6l1 2h3v9H1zm7 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", resolve: "M2 3h9L9 1l1-1 4 4-4 4-1-1 2-2H2zm12 10H5l2 2-1 1-4-4 4-4 1 1-2 2h9z", acceptance: "M8 1 15 4v4c0 4-3 6-7 7C4 14 1 12 1 8V4zm-1 9 5-5-1-1-4 4-2-2-1 1z", preflight: "M15 1c-5 0-8 2-10 6L2 8 1 11l4-1 1 1-1 4 3-1 1-3c4-2 6-5 6-10zM10 4a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3z", retro_check: "M2 2h12v12H2zm2 4v6h8V6z", requisition_review: "M8 1 1 4v2h14V4zM3 7h2v5H3zm4 0h2v5H7zm4 0h2v5h-2zM1 13h14v2H1z", stage: "M8 1a7 7 0 1 0 0 14A7 7 0 0 0 8 1zm-1 10h2v2H7zm1-8c3 0 4 3 1 5v2H7V7c2-1 2-2 1-2S7 6 7 6H5c0-2 1-3 3-3z", author: "M2 11 11 2l3 3-9 9-3 1z", implement: "M5 3 0 8l5 5 1-2-3-3 3-3zm6 0-1 2 3 3-3 3 1 2 5-5z", review: "M0 8c4-7 12-7 16 0-4 7-12 7-16 0zm8-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", diagnose: "M6 1a5 5 0 1 0 3 9l4 4 2-2-4-4A5 5 0 0 0 6 1z", rework: "M2 1l4 4-1 2 7 7 2-2-7-7 1-2-3-2 1 3-2 1z", retro: "M8 1a7 7 0 1 1-6 10h2a5 5 0 1 0 0-6l2 2H1V2l2 2a7 7 0 0 1 5-3zm-1 3h2v4l3 2-1 1-4-2z", check: "M1 2h3v3H1zm5 0h9v2H6zM1 7h3v3H1zm5 0h9v2H6zM1 12h3v3H1zm5 0h9v2H6z", merge: "M3 1a2 2 0 1 0 1 4v5a2 2 0 1 0 2 0V9c0-2 5-2 5-5a2 2 0 1 0-2 0c0 2-2 2-3 3V5a2 2 0 0 0-3-4z", triage: "M1 2h14v12H1zm2 2v5h3l1 2h2l1-2h3V4z", engine_start: "M4 2v12l9-6L4 2zm1.5 2.7L10.4 8l-4.9 3.3V4.7z", engine_stop: "M3 3h10v10H3V3zm1.5 1.5v7h7v-7h-7z", engine_lost: iconPaths.warning };
  iconPaths.retro = shapes.retro; iconPaths.triage = shapes.triage;
  const stepIcons = {}; for (const [name, path] of Object.entries(shapes)) { if (name.startsWith("engine_")) stepIcons[name] = [path, name === "engine_lost" ? "warning" : name === "engine_start" ? "passed" : "failed"]; else for (const [suffix, color] of [["start", "muted"], ["ok", "passed"], ["failed", "failed"]]) stepIcons[`${name}_${suffix}`] = [path, color]; }
  function stepRow(step) {
    const known = stepIcons[step.kind], row = button("", () => openFile(step.path)); row.className = `step-row step-${known?.[1] || "warning"}`; row.title = step.tooltip; row.disabled = !step.path;
    row.append(svgIcon(...(known || [iconPaths.warning, "warning"])), el("span", step.timeDisplay, "step-time")); if (step.stem) row.append(el("span", step.stem, "step-stem"));
    row.append(el("span", known ? step.text : `cannot draw the clutch snapshot: unknown step kind ${step.kind}`, "step-text")); return row;
  }
  let remoteMounted = false;
  function remoteToolbar() {
    if (!remoteMounted) {
      root.replaceChildren(toolbar, notice, workspacePanel, sections.details);
      remoteMounted = true;
    }
    toolbar.replaceChildren(el("strong", "Remote viewer (read-only)"),
      el("span", snap ? "Last updated " + snap.at : "Waiting for snapshot"),
      button("Refresh", () => refresh({ force: true })));
    actions.replaceChildren();
  }
  async function refresh({ poll = false, force = false, loading: isLoading = false } = {}) {
    if (refreshing && !force) return;
    if (!poll && !isLoading) clearNotice();
    const generation = ++refreshGen; refreshing = true;
    try {
      const data = await callTool("clutch_app_snapshot", { ...(selectedProject ? { project: selectedProject } : {}), merged_limit: historyLimits.merged, resolved_box_limit: historyLimits.resolvedBox, steps_limit: historyLimits.steps }, { auto: true });
      if (generation !== refreshGen) return;
      if (app.readOnly || data.readOnly) {
        snap = data;
        clearNotice();
        remoteToolbar();
        renderWorkspace();
        renderDetail();
        return;
      }
      const ping = data.root ? await callTool("clutch_engine_control", { action: "ping" }, { auto: true }) : { engine: false };
      if (generation !== refreshGen) return; const changedRoot = snap?.root && snap.root !== data.root; if (changedRoot) ticketsView.setPinned(undefined); snap = data;
      if (notice.className === "notice notice-loading" || noticeTransient) clearNotice();
      if (!hydrated) {
        const previousSeconds = refreshSeconds;
        try { await hydrateUiState(); if (refreshSeconds !== previousSeconds) schedule(); }
        catch (error) { showError(error, { transient: true }); }
        if (generation !== refreshGen) return;
      }
      if (snap.root) recentRepos = [snap.root, ...recentRepos.filter(path => path !== snap.root)].slice(0, 10);
      const running = ping.engine && snap.engine;
      repoInput.value = explicitRepo || snap.root || "";
      toolbar.replaceChildren(el("span", `Engine: ${running ? "running" : "stopped"}`));
      if (snap.root && !running) for (const mode of playAction === "serve" ? ["serve", "drain"] : ["drain", "serve"]) toolbar.append(iconButton(mode === "drain" ? "Drain" : "Serve", "play", async () => { await callTool("clutch_engine_start", { mode }); await refresh({ force: true }); }));
      if (running) toolbar.append(iconButton("Stop", "stop", async () => { await callTool("clutch_engine_control", { action: "stop" }); await refresh({ force: true }); }));
      if (snap.root) toolbar.append(iconButton("Run Retro", "retro", async () => { const result = await callTool("clutch_engine_retro"); await refresh({ force: true }); if (result?.started || result?.request_id || result?.submitted) { notice.hidden = false; notice.textContent = result.started ? (result.pid ? `Retro started (pid ${result.pid})` : "Retro started") : (result.request_id ? `Retro submitted: ${result.request_id}` : "Retro submitted"); } }));
      if ((snap.boxCounts?.pending ?? 0) > 0) toolbar.append(iconButton("Bulk Triage", "triage", async () => { const result = await callTool("clutch_box_triage", { ids: [] }); await refresh({ force: true }); if (result?.started || result?.request_id || result?.submitted) { notice.hidden = false; notice.textContent = result.started ? (result.pid ? `Triage started (pid ${result.pid})` : "Triage started") : (result.request_id ? `Triage submitted: ${result.request_id}` : "Triage submitted"); } }));
      for (const [label, icon, action] of [["Refresh", "refresh", () => refresh({ force: true })], ["Open config.yaml", "gear", () => openFile(snap?.configPath)]]) { const control = iconButton("", icon, action); control.title = label; control.setAttribute("aria-label", label); toolbar.append(control); }
      const repoSelect = el("select", undefined, "repo-select"); repoSelect.setAttribute("aria-label", "Switch repository");
      const auto = el("option", snap.root ? `Auto: ${snap.root.replace(/\/+$/, "").split("/").pop()}` : "Auto (active project)"); auto.value = ""; repoSelect.append(auto);
      for (const path of recentRepos) { const option = el("option", path.replace(/\/+$/, "").split("/").pop() || path); option.value = path; option.title = path; repoSelect.append(option); }
      const other = el("option", "Other path..."); other.value = "__other__"; repoSelect.append(other);
      repoSelect.value = explicitRepo; repoSelect.title = explicitRepo || snap.root || "";
      repoSelect.addEventListener("change", () => { if (repoSelect.value === "__other__") { repoOpen = true; repoSwitcher.hidden = false; } else { explicitRepo = repoSelect.value; repoOpen = false; repoSwitcher.hidden = true; loading(explicitRepo); refresh({ force: true, loading: true }); } });
      toolbar.append(repoSelect);
      repoSwitcher.hidden = !!snap.root && !repoOpen;
      if (!boxInitialized) { sections.box.open = snap.boxCounts.pending > 0; boxInitialized = true; }
      renderWorkspace();
      renderDocs();
      ticketsView.render(snap); boxView.render(snap); if (changedRoot) focus = undefined; renderDetail(); renderActions();
      steps.replaceChildren(...snap.steps.map(stepRow));
      for (const key of Object.keys(historyFooters)) renderHistory(key);
      help.replaceChildren();
      const svg = document.querySelector("body > div[hidden] svg"); if (svg) { const diagram = el("div", undefined, "lifecycle-diagram"); diagram.append(svg.cloneNode(true)); help.append(diagram); }
      let heading, headingAdded = false;
      for (const item of snap.helpPick || []) {
        if (item.kind === "separator") { heading = item.label; headingAdded = false; continue; }
        const entry = snap.help?.[item.topic];
        if (!item.topic || item.command || item.topic.startsWith("view.") || item.topic.startsWith("command.") || entry?.link?.label === "VS Code extension") continue;
        if (heading && !headingAdded) { help.append(el("div", heading, "help-group-heading")); headingAdded = true; }
        const row = el("div", undefined, "help-row"); row.append(el("span", item.label, "help-label"), el("span", entry?.what || item.detail || item.description || "", "help-desc"));
        const link = entry?.link; if (link?.path) row.append(button(link.label, () => openFile(link.path))); else if (link?.url) { const anchor = el("a", link.label); anchor.href = link.url; anchor.target = "_blank"; row.append(anchor); }
        help.append(row);
      }
      // Older checkout snapshots omit configPath. A workspace explicitly has no config.
      const hasConfig = snap.configPath === undefined ? !!snap.root : !!snap.configPath;
      for (const input of Object.values(configInputs)) input.disabled = !hasConfig;
      if (hasConfig && (!poll || changedRoot || configRoot !== snap.root)) {
        const config = await callTool("clutch_app_config", { action: "get" });
        if (generation !== refreshGen) return;
        configRoot = snap.root;
        for (const [path, input] of Object.entries(configInputs)) { if (dirtyConfig.has(path)) continue; const value = path.split(".").reduce((v, k) => v?.[k], config); if (input.type === "checkbox") input.checked = !!value; else input.value = value; }
      }
      if (sections.stats.open) await loadStats();
    } catch (error) {
      if (generation !== refreshGen) return;
      if (readOnly()) {
        notice.hidden = false;
        notice.setAttribute("role", "alert");
        notice.textContent = "Stale — unable to refresh. Retrying automatically.";
      } else if (error.code !== "invalid_repo" || explicitRepo || snap || isLoading) showError(error, { transient: poll });
    } finally { if (generation === refreshGen) refreshing = false; }
  }
  function renderPrompts() {
    promptBar.replaceChildren(); promptBar.hidden = !app.getHostCapabilities()?.message; if (promptBar.hidden) return;
    promptBar.append(el("summary", "Agent Actions"));
    const background = el("input"); background.type = "checkbox"; const label = el("label", "Run in new chat "); label.title = "When checked, sends the action to a new background Antigravity conversation instead of the current chat."; label.append(background); promptBar.append(label);
    for (const [name, kind] of [["Supervise Drain Loop", "drain-loop"], ["Run Roadmap (Drain)", "plan-ticket-drain"], ["Run Roadmap (Serve)", "plan-ticket-serve"], ["Diagnose Ticket", "diagnose"], ["Review Drafts", "drafts"]]) promptBar.append(button(name, () => { const stem = focus?.kind === "ticket" ? focus.id : ""; if (kind === "diagnose" && !stem) { showError("Select a ticket to diagnose."); return; } return sendPrompt(kind, stem && kind === "diagnose" ? [stem] : [], background.checked); }));
  }
  const applyContext = context => { if (context?.theme) applyDocumentTheme(context.theme); if (context?.styles?.variables) applyHostStyleVariables(context.styles.variables); };
  app.ontoolinput = params => {
    if (typeof params?.arguments?.project === "string") {
      selectedProject = params.arguments.project;
      if (connected && typeof params.arguments.repo !== "string") refresh({ force: true });
    }
    if (typeof params?.arguments?.repo === "string") { const changed = explicitRepo !== params.arguments.repo; explicitRepo = params.arguments.repo; repoInput.value = explicitRepo; if (connected) { if (changed) loading(explicitRepo); refresh({ force: true, loading: changed }); } } options.ontoolinput?.(params); };
  app.ontoolresult = result => { if (result?.structuredContent?.repo) { repoInput.value = result.structuredContent.repo; if (connected) refresh({ force: true }); } options.ontoolresult?.(result); };
  app.onhostcontextchanged = context => { applyContext(context); renderPrompts(); options.onhostcontextchanged?.(context); };
  if (app.readOnly) remoteToolbar();
  await app.connect(); connected = true; applyContext(app.getHostContext()); renderPrompts();
  async function hydrateUiState() {
    const state = await callTool("clutch_app_ui_state", { action: "get" }, { auto: true });
    recentRepos = state.recentRepos || [];
    historyLimits = { ...historyLimits, ...state.historyLimits };
    for (const key of Object.keys(historyInputs)) syncHistoryInput(key);
    for (const key of state.order || []) if (sections[key]) root.insertBefore(sections[key], menu);
    for (const [key, section] of Object.entries(sections)) { if (typeof state.open?.[key] === "boolean") section.open = state.open[key]; if (state.heights?.[key] != null) bodies[key].style.height = `${state.heights[key]}px`; }
    boxInitialized = state.saved?.includes("box") || false; refreshSeconds = state.refreshSeconds ?? 15; playAction = state.playAction || "drain"; windowSelect.value = state.statsWindow || "7d"; refreshInput.value = refreshSeconds; statsInput.value = windowSelect.value; playInput.value = playAction; hydrated = true;
  }
  if (!app.readOnly) {
    try { await hydrateUiState(); } catch (error) { showError(error, { transient: true }); }
  }
  refreshInput.value = refreshSeconds; statsInput.value = windowSelect.value; playInput.value = playAction;
  schedule();
  window.addEventListener("focus", () => refresh({ poll: true }));
  await refresh({ force: true });
  return app;
}
if (typeof document !== "undefined" && !globalThis.__CLUTCH_DASHBOARD_NO_AUTOBOOT__) createDashboardApp();
