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

function nodes(root, cls) {
  return [...(root.className.split(' ').includes(cls) ? [root] : []),
    ...root.children.flatMap(n => typeof n === 'string' ? [] : nodes(n, cls))];
}
const snap = JSON.parse(fs.readFileSync(0, 'utf8'));
const docs = snap.docsets, item = docs.items[0], calls = [];
const app = {
  connect: async () => {}, getHostContext: () => ({}), getHostCapabilities: () => ({}),
  async callServerTool({name, arguments: args}) {
    if (name === 'clutch_app_ui_state') return {structuredContent: {refreshSeconds: 0}};
    if (name === 'clutch_app_snapshot') return {structuredContent: snap};
    if (name === 'clutch_app_config') return {structuredContent: {retro:{merges:{},settled:{},spikes:{}},scheduler:{parallel:{}}}};
    if (name === 'clutch_engine_control') return {structuredContent: {}};
    calls.push([name, JSON.parse(JSON.stringify(args))]);
    return {structuredContent: {proposal_path:'/review/proposal.json',report:{verdict:'PASS',summary:'Clear'},output:'out.html'}};
  }
};
(async () => {
  await context.ClutchDashboardApp.createDashboardApp({app, root: dashboard});
  const panel = nodes(dashboard,'docs-panel')[0];
  // Read-only documents overview: no action forms or fold buttons, only status rows and clickable doc links.
  assert.deepStrictEqual([panel.tag,panel.open,panel.hidden,panel.dataset.section,
    nodes(panel,'doc-derived-row').map(n=>n.textContent)],['details',true,false,undefined,
    ['same.mdcurrent','old.mdstale','edited.mddiverged','page.htmldrifted']]);
  assert.deepStrictEqual(nodes(panel,'docset-controls'),[]);
  assert.deepStrictEqual(calls,[]);
  // Catch a stale panel after losing docsets on refresh.
  for (const value of [{items:[]},undefined]) {
    snap.docsets=value;
    await listeners.focus[0]();
    assert(panel.hidden);
    snap.docsets=docs;
    await listeners.focus[0]();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
