'use strict';
const assert = require('assert'), fs = require('fs'), vm = require('vm');
class Node {
 constructor(tag='div') { this.tag=tag; this.children=[]; this.dataset={}; this.style={setProperty:(k,v)=>{this.style[k]=v}}; this.events={}; this.className=''; this.classList={add:(c)=>{this.className+=' '+c},toggle(){}}; this.text=''; this.value=''; this.open=false; this.hidden=false; }
 set textContent(v) { this.text=v; this.children=[]; } get textContent() { return this.text+this.children.map(c=>typeof c==='string'?c:c.textContent).join(''); }
 append(...c) { for(const x of c) { if(typeof x!=='string') x.parent=this; this.children.push(x); } } prepend(...c) { for(const x of c) if(typeof x!=='string') x.parent=this; this.children.unshift(...c); } replaceChildren(...c) { this.text=''; this.children=[]; this.append(...c); }
 addEventListener(t,f) { (this.events[t] ||= []).push(f); } setAttribute(k,v) { this[k]=v; } cloneNode() { return new Node('svg'); }
 contains(node) { return node===this || this.children.some(c=>typeof c!=='string' && c.contains(node)); }
 insertBefore(node,ref) { const old=this.children.indexOf(node); if(old>=0)this.children.splice(old,1); const at=this.children.indexOf(ref); this.children.splice(at<0?this.children.length:at,0,node); node.parent=this; }
 get nextSibling() { const siblings=this.parent?.children || []; return siblings[siblings.indexOf(this)+1]; }
 getBoundingClientRect() { return {height:100}; }
 get selectedOptions() { return this.children.filter(c=>c.selected); }
 dispatch(t,event={}) { for(const f of this.events[t] || []) f({preventDefault(){},target:this,clientX:12,clientY:34,...event}); }
 click(event={}) { this.dispatch('click',event); }
}
const source = fs.readFileSync(process.argv[2], 'utf8').match(/<script>([\s\S]*)<\/script>/)[1];
const proxy = () => Object.assign(new Error('[unavailable] Upstream proxy error: HTTP 503: Rpc failed due to xhr error'), {code: 14});
const all = (node, predicate) => [...(predicate(node) ? [node] : []), ...node.children.flatMap(child => typeof child === 'string' ? [] : all(child, predicate))];
const tick = async () => { for (let i = 0; i < 40; i++) await Promise.resolve(); };
function rig({bootFailure = false} = {}) {
 const root = new Node(), listeners = {}, intervals = new Map(); let intervalId = 0;
 const document = {documentElement: new Node(), body: new Node(), createElement: t => new Node(t), createElementNS: (_, t) => new Node(t), querySelector: () => null, addEventListener() {}};
 const window = {addEventListener: (key, fn) => (listeners[key] ||= []).push(fn), removeEventListener() {}};
 const context = {document, window, console, URL, __CLUTCH_DASHBOARD_NO_AUTOBOOT__: true,
  setInterval: (fn, ms) => { intervals.set(++intervalId, {fn, ms}); return intervalId; }, clearInterval: id => intervals.delete(id)};
 vm.createContext(context); vm.runInContext(source, context);
 const calls = [], failures = new Map(); let repo = '/repo', configValue = 7, stateFailures = bootFailure ? 1 : 0;
 const order = ['help', 'box', 'tickets', 'details', 'settings', 'steps', 'stats'];
 const state = {order, open: {details: false, box: false}, saved: ['details', 'box'], heights: {details: 143}, refreshSeconds: 23, statsWindow: '30d', playAction: 'serve', recentRepos: ['/saved/repo'], historyLimits: {merged: 31}};
 const row = {stem: 'recovered-ticket', section: 'queued', graph: {segments: [], circle: 0, width: 1}, status: 'ready', tooltip: '', priority: 'P1', menu: {}, help: {}, detail: [], next: []};
 const snapshot = () => ({root: repo, engine: true, counts: {}, rows: [row], box: [], boxCounts: {pending: 2}, boxHeaderHelp: {}, headerHelp: {engine: 'engine', commit: 'commit'}, help: {engine: {text: 'engine'}, commit: {text: 'commit'}}, steps: [], verdictDecisions: []});
 const app = {connect: async () => {}, getHostContext: () => ({}), getHostCapabilities: () => ({}), callServerTool: async call => {
  calls.push(call); const {name, arguments: args} = call;
  if (name === 'clutch_app_ui_state' && args.action === 'get' && stateFailures) { stateFailures--; throw proxy(); }
  const failure = failures.get(name); if (failure) { failures.delete(name); if (failure === 'domain') return {isError: true, structuredContent: {code: 'bad_repo', message: 'Repository refused'}}; throw proxy(); }
  return {structuredContent: name === 'clutch_app_ui_state' ? state : name === 'clutch_app_snapshot' ? snapshot() : name === 'clutch_engine_control' ? {engine: true} : name === 'clutch_app_config' ? {scheduler: {parallel: {max_runs: configValue}}} : {}};
 }};
 if (bootFailure) failures.set('clutch_app_snapshot', 'proxy');
 const node = predicate => all(root, predicate)[0];
 const section = key => node(n => n.dataset.section === key);
 const input = label => node(n => n.tag === 'label' && n.children[0]?.text === label).children[1];
 const count = (name, action) => calls.filter(c => c.name === name && (!action || c.arguments.action === action)).length;
 const poll = async () => { await [...intervals.values()].at(-1).fn(); await tick(); };
 const manual = async () => { node(n => n.title === 'Refresh').click(); await tick(); };
 const notice = () => node(n => n.className.startsWith('notice'));
 const banner = () => ({hidden: notice().hidden, role: notice().role, text: notice().textContent.includes('⚠ 14') && notice().textContent.includes('HTTP 503')});
 return {root, app, calls, failures, intervals, listeners, order, section, input, count, poll, manual, notice, banner,
  boot: () => context.ClutchDashboardApp.createDashboardApp({app, root}),
  failState: () => { stateFailures++; }, setRepo: value => { repo = value; }, setConfig: value => { configValue = value; },
  focus: async () => { for (const fn of listeners.focus || []) await fn(); await tick(); },
  save: async () => { node(n => n.text === 'Save config.yaml').click(); await tick(); },
  switchRepo: async value => { repo = value; const picker = node(n => n.className === 'repo-select'); picker.value = value; picker.dispatch('change'); await tick(); }
 };
}
(async () => {
 const r = rig(); await r.boot();
 // A missing request, repeated per-poll fetch, or skipped explicit refresh gives a different count.
 assert.equal(r.count('clutch_app_config', 'get'), 1, 'boot loads config');
 for (const trigger of [r.poll, r.focus]) { const before = r.count('clutch_app_config', 'get'); await trigger(); assert.equal(r.count('clutch_app_config', 'get') - before, 0, 'passive ticks reuse config'); }
 for (const trigger of [r.manual, () => r.switchRepo('/other'), r.save]) {
  const before = r.count('clutch_app_config', 'get'); if (trigger === r.save) r.setConfig(19);
  await trigger(); assert.equal(r.count('clutch_app_config', 'get') - before, 1, 'explicit actions reload config');
 }
 assert.equal(r.input('Parallel max runs').value, 19, 'save refresh populates new config');
 for (const trigger of [r.poll, r.manual]) {
  r.failures.set('clutch_app_snapshot', 'proxy'); await trigger();
  // Hidden notices, dropped transport codes, and missing alert semantics each differ.
  assert.deepEqual(r.banner(), {hidden: false, role: 'alert', text: true}, 'proxy rejection displays alert');
  await r.poll(); assert.equal(r.notice().hidden, true, 'recovery clears transport banner');
 }
 r.failures.set('clutch_app_snapshot', 'domain'); await r.manual(); await r.poll();
 assert.deepEqual({hidden: r.notice().hidden, refused: r.notice().textContent.includes('bad_repo')}, {hidden: false, refused: true}, 'manual domain refusal persists');
 await r.manual();
 r.failures.set('clutch_app_snapshot', 'domain'); await r.poll(); await r.poll();
 assert.equal(r.notice().hidden, true, 'passive domain failure clears on recovery');
 // Failed new-root config must not mark that root as loaded.
 r.setRepo('/config-retry'); r.setConfig(43); r.failures.set('clutch_app_config', 'proxy');
 await r.poll(); assert.deepEqual(r.banner(), {hidden: false, role: 'alert', text: true}, 'config transport failure displays alert');
 const beforeRetry = r.count('clutch_app_config', 'get'); await r.poll();
 assert.equal(r.count('clutch_app_config', 'get') - beforeRetry, 1, 'failed config is retried');
 assert.equal(r.input('Parallel max runs').value, 43, 'retried config populates settings');
 assert.equal(r.notice().hidden, true, 'config recovery clears banner');
 const afterRetry = r.count('clutch_app_config', 'get'); await r.poll();
 assert.equal(r.count('clutch_app_config', 'get'), afterRetry, 'successful config retry is cached');
 const b = rig({bootFailure: true}); await b.boot();
 // Throwing startup, no timer/focus registration, or premature default writes must fail.
 assert.equal(b.intervals.size, 1, 'failed boot schedules recovery');
 assert.equal(b.listeners.focus?.length, 1, 'failed boot registers focus');
 assert.deepEqual(b.banner(), {hidden: false, role: 'alert', text: true}, 'failed boot displays alert');
 b.section('details').dispatch('toggle'); b.input('Stats window').value = '24h'; b.input('Stats window').dispatch('change');
 assert.equal(b.count('clutch_app_ui_state', 'set'), 0, 'unhydrated changes never persist defaults');
 assert.equal(b.input('Refresh seconds').value, 15, 'failed hydration syncs default controls');
 // A second hydration failure must still render the snapshot and remain recoverable.
 b.failState(); await b.poll();
 assert(b.section('tickets').textContent.includes('recovered-ticket'), 'hydration failure still renders snapshot');
 assert.deepEqual(b.banner(), {hidden: false, role: 'alert', text: true}, 'repeated hydration failure stays visible');
 b.section('details').dispatch('toggle');
 assert.equal(b.count('clutch_app_ui_state', 'set'), 0, 'failed retry remains unhydrated');
 await b.poll();
 assert.equal(b.count('clutch_app_ui_state', 'get'), 3, 'later poll retries hydration');
 assert.equal(b.notice().hidden, true, 'deferred hydration recovery clears banner');
 assert.deepEqual(b.root.children.filter(n => n.dataset.section).map(n => n.dataset.section), b.order, 'deferred saved order applies');
 assert.deepEqual([b.section('details').open, b.section('box').open], [false, false], 'saved closed sections beat defaults and pending box auto-open');
 assert.equal(b.section('details').children[1].style.height, '143px', 'deferred saved height applies');
 assert.equal([...b.intervals.values()].at(-1).ms, 23000, 'saved refresh period reschedules timer');
 assert.deepEqual([b.input('Refresh seconds').value, b.input('Stats window').value, b.input('Default play action').value], [23, '30d', 'serve'], 'deferred saved settings sync controls');
 assert(b.section('tickets').textContent.includes('recovered-ticket'), 'snapshot is rendered after recovery');
 await b.poll();
 assert.equal(b.calls.filter(c => c.name === 'clutch_app_snapshot').at(-1).arguments.merged_limit, 31, 'deferred history preference affects next snapshot');
 const picker = all(b.root, n => n.className === 'repo-select')[0];
 assert(picker.children.some(n => n.value === '/saved/repo'), 'deferred recent repositories apply');
 b.section('details').dispatch('toggle');
 assert.equal(b.count('clutch_app_ui_state', 'set'), 1, 'successful hydration enables persistence');
})().catch(error => { console.error(error); process.exitCode = 1; });
