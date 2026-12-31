'use strict';
const vscode = require('vscode');
const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const { execFile } = require('child_process');

let known;

// The first workspace folder containing tickets.
function clutchRoot() {
	if (known) return known;
	return (vscode.workspace.workspaceFolders ?? [])
		.map(f => f.uri.fsPath)
		.find(p => fs.existsSync(path.join(p, 'tickets')) && fs.statSync(path.join(p, 'tickets')).isDirectory());
}

function openTicket(rel) {
	const root = clutchRoot();
	if (root) {
		vscode.window.showTextDocument(vscode.Uri.file(path.join(root, rel)), { preview: true });
	}
}

function command(root) {
	return vscode.workspace.getConfiguration('clutch', vscode.Uri.file(root)).get('command');
}

function runData(root, args, options, callback) {
	const [binary, ...prefix] = command(root);
	execFile(binary, [...prefix, ...args], { cwd: root, ...options }, (err, stdout, stderr) => {
		if (err?.code === 'ENOENT') {
			callback(new Error(`clutch command not found: ${binary} (run from ${root}). Set clutch.command in settings.`), stdout, '');
		} else callback(err, stdout, stderr);
	});
}

function devCommand(...args) {
	const root = clutchRoot();
	if (!root) return;
	const [binary, ...prefix] = command(root);
	const argv = [...prefix, ...args];
	const task = new vscode.Task({ type: 'clutch', args }, vscode.workspace.getWorkspaceFolder(vscode.Uri.file(root)), args.join(' '), 'clutch', new vscode.ProcessExecution(binary, argv, { cwd: root }));
	vscode.tasks.executeTask(task);
}

async function orderTicket(ctx, snapshot, field) {
	const root = clutchRoot();
	const row = snapshot.snap?.rows.find(r => r.stem === ctx?.clutchStem);
	if (!root || !row) return;
	let args;
	if (field === 'priority') {
		const choice = await vscode.window.showQuickPick(row.priorityChoices, { placeHolder: 'Set priority' });
		if (!choice) return;
		args = [snapshot.snap.orderFlags.priority, choice.label];
	} else {
		const selected = await vscode.window.showQuickPick(row.runsBeforeChoices, { canPickMany: true, placeHolder: 'Run before' });
		if (!selected) return;
		args = [snapshot.snap.orderFlags.runsBefore, ...selected.map(item => item.label)];
	}
	runData(root, [...snapshot.snap.commands.order, row.stem, ...args], {}, (err, stdout, stderr) => {
		if (err) vscode.window.showErrorMessage((stderr || err.message).trim());
		else snapshot.refresh();
	});
}

// The Claude Code /open URI is undocumented and may change.
function openClaude(root, args) {
	runData(root, args, {}, (err, stdout, stderr) => {
		if (err) vscode.window.showErrorMessage((stderr || err.message).trim());
		else vscode.env.openExternal(vscode.Uri.parse(`${vscode.env.uriScheme}://anthropic.claude-code/open?prompt=${encodeURIComponent(stdout)}`));
	});
}

function askClaude(ctx, args) {
	const root = clutchRoot();
	const stem = ctx?.clutchStem;
	if (!root || !stem) return;
	openClaude(root, [...args, stem]);
}

// One snapshot run feeds every view and the Activity Bar badge.
class Snapshot {
	constructor() {
		this.snap = undefined;
		this.error = undefined;
		this.listeners = [];
		this.running = false;
		this.again = false;
	}

	refresh() {
		if (this.running) {
			this.again = true;
			return;
		}
		const root = clutchRoot();
		if (!root) {
			this.publish(undefined, 'no workspace folder holds tickets/');
			return;
		}
		this.running = true;
		runData(root, ['view', 'snapshot'], { timeout: 30000, maxBuffer: 64 * 1024 * 1024 }, (err, stdout, stderr) => {
			this.running = false;
			if (err) {
				this.publish(this.snap, (stderr || err.message).trim());
			} else {
				this.publish(JSON.parse(stdout), undefined);
			}
			if (this.again) {
				this.again = false;
				this.refresh();
			}
		});
	}

	publish(snap, error) {
		this.snap = snap;
		this.error = error;
		if (snap) {
			known = snap.root;
			vscode.commands.executeCommand('setContext', 'clutch.engineRunning', snap.engine);
		}
		this.listeners.forEach(f => f());
	}
}

function webviewHtml(extensionUri, webview, body, scripts) {
	const media = vscode.Uri.joinPath(extensionUri, 'media');
	webview.options = { enableScripts: true, localResourceRoots: [media] };
	const nonce = crypto.randomBytes(16).toString('base64');
	const uri = f => webview.asWebviewUri(vscode.Uri.joinPath(media, f));
	webview.html = `<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src ${webview.cspSource}; script-src 'nonce-${nonce}';">
<link rel="stylesheet" href="${uri('view.css')}">
</head><body>
${body}
${scripts.map(s => `<script nonce="${nonce}" src="${uri(s)}"></script>`).join('\n')}
</body></html>`;
}

function handleHelpMessage(msg, extensionUri) {
	if (msg.type === 'help') vscode.commands.executeCommand('clutch.openHelp', msg.topic);
	else if (msg.type === 'readme') vscode.commands.executeCommand('markdown.showPreview', vscode.Uri.joinPath(extensionUri, 'README.md'));
}

function showLifecycle(extensionUri) {
	const media = vscode.Uri.joinPath(extensionUri, 'media');
	const panel = vscode.window.createWebviewPanel('clutch.lifecycle', 'clutch ticket lifecycle', vscode.ViewColumn.Active, { localResourceRoots: [media] });
	const svg = panel.webview.asWebviewUri(vscode.Uri.joinPath(media, 'ticket-lifecycle.svg'));
	panel.webview.html = `<!doctype html>
<html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${panel.webview.cspSource};">
</head><body><img src="${svg}" alt="clutch ticket lifecycle"></body></html>`;
}

class TicketsView {
	constructor(extensionUri, snapshot, details) {
		this.extensionUri = extensionUri;
		this.snapshot = snapshot;
		this.details = details;
		snapshot.listeners.push(() => this.post());
	}

	resolveWebviewView(view) {
		this.view = view;
		webviewHtml(this.extensionUri, view.webview, '<div id="header">loading…</div><div id="list"></div>', ['graph.js', 'view.js']);
		view.webview.onDidReceiveMessage(msg => {
			handleHelpMessage(msg, this.extensionUri);
			if (msg.type === 'ready') {
				this.snapshot.snap ? this.post() : this.snapshot.refresh();
			} else if (msg.type === 'focus') {
				this.details.setFocus('ticket', msg.stem);
			} else if (msg.type === 'open') {
				openTicket(msg.path);
			}
		});
		view.onDidChangeVisibility(() => view.visible && this.snapshot.refresh());
	}

	post() {
		const { snap, error } = this.snapshot;
		if (error) {
			this.view?.webview.postMessage({ type: 'error', message: error });
		} else if (snap) {
			this.view?.webview.postMessage({ type: 'data', snap });
		}
	}
}

class BoxView {
	constructor(extensionUri, snapshot, details) {
		this.extensionUri = extensionUri;
		this.snapshot = snapshot;
		this.details = details;
		snapshot.listeners.push(() => this.post());
	}
	resolveWebviewView(view) {
		this.view = view;
		webviewHtml(this.extensionUri, view.webview, '<div id="header">loading…</div><div id="list"></div>', ['box.js']);
		view.webview.onDidReceiveMessage(msg => {
			handleHelpMessage(msg, this.extensionUri);
			if (msg.type === 'ready') this.snapshot.snap ? this.post() : this.snapshot.refresh();
			else if (msg.type === 'focus') this.details.setFocus('box', msg.id);
			else if (msg.type === 'open' && msg.path) openTicket(msg.path);
		});
		view.onDidChangeVisibility(() => view.visible && this.snapshot.refresh());
	}
	post() {
		const { snap, error } = this.snapshot;
		if (error) this.view?.webview.postMessage({ type: 'error', message: error });
		else if (snap) this.view?.webview.postMessage({ type: 'data', snap });
	}
}

class DetailsView {
	constructor(extensionUri, snapshot) {
		this.extensionUri = extensionUri;
		this.snapshot = snapshot;
		this.focus = undefined;
		this.focuses = {};
		snapshot.listeners.push(() => this.post());
	}

	resolveWebviewView(view) {
		this.view = view;
		webviewHtml(this.extensionUri, view.webview, '<div id="detail"></div>', ['detail.js']);
		view.webview.onDidReceiveMessage(msg => {
			handleHelpMessage(msg, this.extensionUri);
			if (msg.type === 'ready') {
				this.snapshot.snap ? this.post() : this.snapshot.refresh();
			} else if (msg.type === 'open') {
				openTicket(msg.path);
			}
		});
		view.onDidChangeVisibility(() => view.visible && this.post());
	}

	setFocus(kind, id) {
		const previous = this.focuses[kind];
		this.focuses[kind] = id;
		const other = kind === 'box' ? 'ticket' : 'box';
		if (id && id !== previous) this.focus = { kind, id };
		else if (!id && this.focus?.kind === kind) this.focus = this.focuses[other] ? { kind: other, id: this.focuses[other] } : undefined;
		this.post();
	}

	post() {
		if (this.snapshot.snap) {
			this.view?.webview.postMessage({ snap: this.snapshot.snap, focus: this.focus });
		}
	}
}

// Recent Steps is a native tree, newest first, like watch's "Recent steps".
class StepsTree {
	constructor(snapshot) {
		this.snapshot = snapshot;
		this.changed = new vscode.EventEmitter();
		this.onDidChangeTreeData = this.changed.event;
		snapshot.listeners.push(() => this.changed.fire());
	}

	getChildren() {
		return this.snapshot.snap?.steps ?? [];
	}

	getTreeItem(step) {
		const item = new vscode.TreeItem(`${step.timeDisplay}  ${step.stem ?? ''}`);
		item.description = step.text;
		item.contextValue = step.contextValue;
		item.tooltip = new vscode.MarkdownString().appendText(step.tooltip).appendMarkdown(`\n\n[Learn more](command:clutch.openHelp?${encodeURIComponent(JSON.stringify([step.help]))})`);
		item.tooltip.isTrusted = { enabledCommands: ['clutch.openHelp'] };
		const icons = { doc_fold_start: ['diff'], doc_fold_ok: ['diff', 'testing.iconPassed'], doc_fold_failed: ['diff', 'testing.iconFailed'], doc_derive_start: ['references'], doc_derive_ok: ['references', 'testing.iconPassed'], doc_derive_failed: ['references', 'testing.iconFailed'], doc_draft_start: ['new-file'], doc_draft_ok: ['new-file', 'testing.iconPassed'], doc_draft_failed: ['new-file', 'testing.iconFailed'], doc_review_start: ['book'], doc_review_ok: ['book', 'testing.iconPassed'], doc_review_failed: ['book', 'testing.iconFailed'], meta_start: ['symbol-file'], meta_ok: ['symbol-file', 'testing.iconPassed'], meta_failed: ['symbol-file', 'testing.iconFailed'], review_visual_start: ['device-camera'], review_visual_ok: ['device-camera', 'testing.iconPassed'], review_visual_failed: ['device-camera', 'testing.iconFailed'], resolve_start: ['git-compare'], resolve_ok: ['git-compare', 'testing.iconPassed'], resolve_failed: ['git-compare', 'testing.iconFailed'], acceptance_start: ['verified'], acceptance_ok: ['verified', 'testing.iconPassed'], acceptance_failed: ['verified', 'testing.iconFailed'], preflight_start: ['rocket'], preflight_ok: ['rocket', 'testing.iconPassed'], preflight_failed: ['rocket', 'testing.iconFailed'], retro_check_start: ['calendar'], retro_check_ok: ['calendar', 'testing.iconPassed'], retro_check_failed: ['calendar', 'testing.iconFailed'], requisition_review_start: ['law'], requisition_review_ok: ['law', 'testing.iconPassed'], requisition_review_failed: ['law', 'testing.iconFailed'], stage_start: ['question'], stage_ok: ['question', 'testing.iconPassed'], stage_failed: ['question', 'testing.iconFailed'], author_start: ['edit'], author_ok: ['edit', 'testing.iconPassed'], author_failed: ['edit', 'testing.iconFailed'], engine_start: ['debug-start'], engine_stop: ['debug-stop'], engine_lost: ['warning'], implement_start: ['code'], implement_ok: ['code', 'testing.iconPassed'], implement_failed: ['code', 'testing.iconFailed'], review_start: ['eye'], review_ok: ['eye', 'testing.iconPassed'], review_failed: ['eye', 'testing.iconFailed'], diagnose_start: ['debug'], diagnose_ok: ['debug', 'testing.iconPassed'], diagnose_failed: ['debug', 'testing.iconFailed'], rework_start: ['tools'], rework_ok: ['tools', 'testing.iconPassed'], rework_failed: ['tools', 'testing.iconFailed'], retro_start: ['history'], retro_ok: ['history', 'testing.iconPassed'], retro_failed: ['history', 'testing.iconFailed'], check_start: ['checklist'], check_ok: ['checklist', 'testing.iconPassed'], check_failed: ['checklist', 'testing.iconFailed'], merge_start: ['git-merge'], merge_ok: ['git-merge', 'testing.iconPassed'], merge_failed: ['git-merge', 'testing.iconFailed'], triage_start: ['inbox'], triage_ok: ['inbox', 'testing.iconPassed'], triage_failed: ['inbox', 'testing.iconFailed'] };
		if (icons[step.kind] === undefined) {
			item.iconPath = new vscode.ThemeIcon('warning');
			item.description = `cannot draw the clutch snapshot: unknown step kind ${step.kind}`;
		} else {
			const [icon, color] = icons[step.kind];
			item.iconPath = new vscode.ThemeIcon(icon, color ? new vscode.ThemeColor(color) : undefined);
		}
		if (step.path) {
			item.command = { command: 'clutch.openTicket', title: 'Open step file', arguments: [step.path] };
		}
		return item;
	}
}

class StatsTree {
	constructor(snapshot) {
		this.snapshot = snapshot;
		this.rows = [];
		this.running = false;
		this.again = false;
		this.changed = new vscode.EventEmitter();
		this.onDidChangeTreeData = this.changed.event;
		snapshot.listeners.push(() => this.refresh());
	}

	refresh() {
		if (!this.view?.visible || !this.snapshot.snap) return;
		if (this.running) {
			this.again = true;
			return;
		}
		const root = clutchRoot();
		if (!root) {
			this.rows = [{ label: 'no workspace folder holds tickets/', description: '', children: [] }];
			this.changed.fire();
			return;
		}
		this.running = true;
		const window = vscode.workspace.getConfiguration('clutch', vscode.Uri.file(root)).get('statsWindow');
		runData(root, [...this.snapshot.snap.commands.stats, '--window', window], { timeout: 30000 }, (err, stdout, stderr) => {
			this.running = false;
			this.rows = err ? [{ label: (stderr || err.message).trim(), description: '', children: [] }] : JSON.parse(stdout);
			this.changed.fire();
			if (this.again) {
				this.again = false;
				this.refresh();
			}
		});
	}

	getChildren(row) { return row ? row.children : this.rows; }

	getTreeItem(row) {
		const item = new vscode.TreeItem(row.label, row.children.length ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None);
		item.description = row.description;
		item.tooltip = row.tooltip;
		return item;
	}
}

function activate(context) {
	const snapshot = new Snapshot();
	const details = new DetailsView(context.extensionUri, snapshot);
	const tickets = new TicketsView(context.extensionUri, snapshot, details);
	const box = new BoxView(context.extensionUri, snapshot, details);
	const steps = new StepsTree(snapshot);
	const stepsView = vscode.window.createTreeView('clutch.steps', { treeDataProvider: steps });
	const stats = new StatsTree(snapshot);
	const statsView = vscode.window.createTreeView('clutch.stats', { treeDataProvider: stats });
	stats.view = statsView;
	statsView.onDidChangeVisibility(e => e.visible && stats.refresh());
	snapshot.listeners.push(() => { stepsView.badge = snapshot.snap?.badge ?? undefined; });
	stepsView.onDidChangeVisibility(e => e.visible && snapshot.refresh());
	context.subscriptions.push(
		stepsView,
		statsView,
		vscode.window.registerWebviewViewProvider('clutch.details', details),
		vscode.window.registerWebviewViewProvider('clutch.tickets', tickets),
		vscode.window.registerWebviewViewProvider('clutch.box', box),
		vscode.commands.registerCommand('clutch.box.open', ctx => openTicket(ctx.clutchPath)),
		vscode.commands.registerCommand('clutch.box.link', ctx => openTicket(ctx.clutchLink)),
		vscode.commands.registerCommand('clutch.box.triage', ctx => devCommand(...snapshot.snap.commands.triage, ...ctx.clutchIds)),
		vscode.commands.registerCommand('clutch.box.dismiss', ctx => devCommand(...snapshot.snap.commands.dismiss, ...ctx.clutchIds)),
		vscode.commands.registerCommand('clutch.box.discuss', ctx => {
			const root = clutchRoot();
			if (!root) return;
			openClaude(root, [...snapshot.snap.commands.askBox, ...ctx.clutchIds]);
		}),
		vscode.commands.registerCommand('clutch.bulkTriage', () => devCommand(...snapshot.snap.commands.triage)),
		vscode.commands.registerCommand('clutch.refresh', () => { snapshot.refresh(); stats.refresh(); }),
		vscode.commands.registerCommand('clutch.openTicket', openTicket),
		vscode.commands.registerCommand('clutch.help', async () => {
			const kinds = { separator: vscode.QuickPickItemKind.Separator };
			const items = (snapshot.snap?.helpPick ?? []).map(item => item.kind ? { ...item, kind: kinds[item.kind] } : item);
			const item = await vscode.window.showQuickPick(items);
			if (item?.command) vscode.commands.executeCommand(item.command);
			else if (item?.topic) vscode.commands.executeCommand('clutch.openHelp', item.topic);
		}),
		vscode.commands.registerCommand('clutch.openHelp', topic => {
			const link = snapshot.snap?.help[topic]?.link;
			if (link?.path) {
				const position = new vscode.Position(link.line, 0);
				vscode.window.showTextDocument(vscode.Uri.file(link.path), { preview: true, selection: new vscode.Range(position, position) });
			} else if (link?.url) vscode.env.openExternal(vscode.Uri.parse(link.url));
		}),
		vscode.commands.registerCommand('clutch.lifecycle', () => showLifecycle(context.extensionUri)),
		vscode.commands.registerCommand('clutch.openSettings', () => vscode.commands.executeCommand('workbench.action.openSettings', '@ext:chunkydragon.vscode-clutchwork')),
		vscode.commands.registerCommand('clutch.steps.copySession', step => vscode.env.clipboard.writeText(step.session.id)),
		vscode.commands.registerCommand('clutch.ticket.copySession', ctx => vscode.env.clipboard.writeText(ctx.clutchSessionId)),
		vscode.commands.registerCommand('clutch.ticket.copyStem', ctx => vscode.env.clipboard.writeText(ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.open', ctx => openTicket(`tickets/${ctx.clutchStem}/ticket.md`)),
		vscode.commands.registerCommand('clutch.ticket.review', ctx => devCommand(...snapshot.snap.commands.review, ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.lint', ctx => devCommand(...snapshot.snap.commands.lint, ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.priority', ctx => orderTicket(ctx, snapshot, 'priority')),
		vscode.commands.registerCommand('clutch.ticket.runsBefore', ctx => orderTicket(ctx, snapshot, 'runsBefore')),
		vscode.commands.registerCommand('clutch.ticket.run', ctx => devCommand(...snapshot.snap.commands.run, ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.confirm', ctx => devCommand(...snapshot.snap.verdictCommands.confirm, ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.reject', ctx => devCommand(...snapshot.snap.verdictCommands.reject, ctx.clutchStem)),
		vscode.commands.registerCommand('clutch.ticket.askDiagnose', ctx => askClaude(ctx, snapshot.snap.commands.askDiagnose)),
		vscode.commands.registerCommand('clutch.ticket.askReview', ctx => askClaude(ctx, snapshot.snap.commands.askReview)),
		vscode.commands.registerCommand('clutch.ticket.askDrafts', () => {
			const root = clutchRoot();
			if (!root) return;
			openClaude(root, snapshot.snap.commands.askDrafts);
		}),
		vscode.commands.registerCommand('clutch.askDrainLoop', () => {
			const root = clutchRoot();
			if (root) openClaude(root, snapshot.snap.commands.askDrainLoop);
		}),
		vscode.commands.registerCommand('clutch.askPrompt', async () => {
			const root = clutchRoot();
			if (!root || !snapshot.snap) return;
			const choice = await vscode.window.showQuickPick(snapshot.snap.promptPick);
			if (!choice) return;
			if (!choice.argv) { vscode.window.showErrorMessage(choice.detail); return; }
			let args = [];
			if (choice.takes === 'stem') {
				const stem = await vscode.window.showQuickPick(snapshot.snap.promptArgs.stem);
				if (!stem) return;
				args = [stem];
			} else if (choice.takes === 'box') {
				const ids = await vscode.window.showQuickPick(snapshot.snap.promptArgs.box, { canPickMany: true });
				if (!ids || !ids.length) return;
				args = ids;
			}
			openClaude(root, [...choice.argv, ...args]);
		}),
		vscode.commands.registerCommand('clutch.engine', async () => {
			const choice = await vscode.window.showQuickPick(snapshot.snap?.engineVerbs ?? []);
			if (choice) devCommand(...choice.argv);
		}),
		vscode.commands.registerCommand('clutch.updateProvider', async () => {
			const choice = await vscode.window.showQuickPick(snapshot.snap?.providerInstalls ?? []);
			if (choice) devCommand(...choice.argv);
		}),
		vscode.commands.registerCommand('clutch.playDrain', () => devCommand(...snapshot.snap.drainCommand)),
		vscode.commands.registerCommand('clutch.playServe', () => devCommand(...snapshot.snap.commands.serve)),
		vscode.commands.registerCommand('clutch.stopRunning', () => devCommand(...snapshot.snap.commands.stop)),
		vscode.commands.registerCommand('clutch.openConfig', () => {
			if (snapshot.snap) vscode.window.showTextDocument(vscode.Uri.file(snapshot.snap.configPath), { preview: true });
		}),
	);

	let timer;
	const soon = () => {
		clearTimeout(timer);
		timer = setTimeout(() => snapshot.refresh(), 700);
	};
	let watchers = [], watchList;
	snapshot.listeners.push(() => {
		const next = snapshot.snap?.watch;
		if (!next || JSON.stringify(next) === watchList) return;
		watchers.forEach(watcher => watcher.dispose());
		watchList = JSON.stringify(next);
		watchers = next.map(({ base, glob }) => {
			const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(base, glob));
			watcher.onDidChange(soon);
			watcher.onDidCreate(soon);
			watcher.onDidDelete(soon);
			return watcher;
		});
	});
	context.subscriptions.push({ dispose: () => watchers.forEach(watcher => watcher.dispose()) });

	// The running step's elapsed time moves without any file changing; 0 seconds leaves only file-change refreshes.
	let tick;
	const schedule = () => {
		clearInterval(tick);
		const seconds = vscode.workspace.getConfiguration('clutch').get('refreshSeconds');
		tick = seconds > 0 ? setInterval(() => snapshot.refresh(), seconds * 1000) : undefined;
	};
	schedule();
	snapshot.refresh();
	context.subscriptions.push(vscode.workspace.onDidChangeConfiguration(e => {
		if (e.affectsConfiguration('clutch.refreshSeconds')) schedule();
		if (e.affectsConfiguration('clutch.statsWindow')) stats.refresh();
	}));
	context.subscriptions.push({ dispose: () => clearInterval(tick) });
}

module.exports = { activate, deactivate() {} };
