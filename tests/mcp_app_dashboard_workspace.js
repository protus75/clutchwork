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
const dashboard=new Node(), html=new Node('html'), body=new Node('body'), svg=new Node('svg'), listeners={};
const doc={documentElement:html,body,createElement:t=>new Node(t),createElementNS:(ns,t)=>new Node(t),getElementById:()=>dashboard,querySelector:()=>svg,addEventListener:(k,v)=>{(listeners['doc:'+k] ||= []).push(v)}};
const opened=[]; const win={addEventListener:(k,v)=>{(listeners[k] ||= []).push(v)},removeEventListener:(k,v)=>{listeners[k]=(listeners[k]||[]).filter(f=>f!==v)},open:(...args)=>opened.push(args)};
const intervals=[], cleared=[]; const context={document:doc,window:win,globalThis:null,__CLUTCH_DASHBOARD_NO_AUTOBOOT__:true,console,URL, setTimeout,clearTimeout,setInterval:(fn,ms)=>{intervals.push({fn,ms});return intervals.length},clearInterval:id=>cleared.push(id)}; context.globalThis=context;
vm.createContext(context); const source=fs.readFileSync(process.argv[2],'utf8').match(/<script>([\s\S]*)<\/script>/)[1]; vm.runInContext(source,context);

const [all, filtered] = JSON.parse(fs.readFileSync(0, 'utf8'));
const calls = [];
let legacy = false;
const app = {
  connect: async () => {}, getHostContext: () => ({}), getHostCapabilities: () => ({}),
  async callServerTool({name, arguments: args}) {
    calls.push({name, args});
    if (name === 'clutch_app_ui_state') return {structuredContent: {refreshSeconds: 0}};
    if (name === 'clutch_app_snapshot') {
      const data = args.project === 'proj-b' ? filtered : all;
      return {structuredContent: legacy ? {...data, workspace: undefined} : data};
    }
    throw new Error(name);
  }
};
function nodes(root, cls) {
  return [...(root.className.split(' ').includes(cls) ? [root] : []),
    ...root.children.flatMap(n => typeof n === 'string' ? [] : nodes(n, cls))];
}
(async () => {
  await context.ClutchDashboardApp.createDashboardApp({app, root: dashboard});
  const panel = nodes(dashboard, 'workspace-panel')[0];
  // Wrong: mount as a hidden sidebar section or reverse queue order.
  assert(panel.tag === 'details' && panel.open && !panel.hidden && !panel.dataset.section);
  assert.deepStrictEqual(nodes(panel, 'queue-block').slice(0, 2).map(n => n.className),
    ['queue-block queue-impromptu', 'queue-block queue-roadmap']);
  const picker = nodes(panel, 'project-select')[0];
  // Wrong: populate only the current project or switch locally without an RPC.
  assert.deepStrictEqual(picker.children.map(n => n.text), ['All projects (2)', 'proj-a', 'proj-b']);
  assert.deepStrictEqual(nodes(panel, 'queue-row').map(n => n.children[0].text),
    ['#1 proj-a:urgent', '#2 proj-b:urgent', '#1 proj-a:planned', '#2 proj-b:planned']);
  picker.value = 'proj-b';
  picker.dispatch('change');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls.filter(c => c.name === 'clutch_app_snapshot').at(-1).args.project, 'proj-b');
  assert.deepStrictEqual(nodes(panel, 'queue-row').map(n => n.children[0].text), ['#2 proj-b:urgent', '#2 proj-b:planned']);
  const details = dashboard.children.find(n => n.dataset.section === 'details');
  // Wrong: show just badges, leave stale detail or ignore the linked queue row.
  for (const node of [nodes(panel, 'db-ticket-row')[0], nodes(panel, 'queue-row')[0]]) {
    nodes(panel, 'queue-roadmap')[0].children[1].click();
    assert(details.textContent.includes('second'));
    node.click();
    for (const text of ['built feature', 'verify build', 'reviewed build']) assert(details.textContent.includes(text));
  }
  // Wrong: fetch checkout config on a fileless refresh or keep the panel after workspace loss.
  assert(!calls.some(c => c.name === 'clutch_app_config'));
  legacy = true;
  await listeners.focus[0]();
  assert(panel.hidden);
})().catch(error => { console.error(error); process.exitCode = 1; });
