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
let offline = false;
context.fetch = async url => {
  calls.push(url);
  if (offline) throw Error('disconnected');
  return {ok: true, json: async () => url.includes('?') ? filtered : all};
};
function nodes(root, cls) {
  return [...(root.className.split(' ').includes(cls) ? [root] : []),
    ...root.children.flatMap(n => typeof n === 'string' ? [] : nodes(n, cls))];
}
const tick = () => new Promise(resolve => setImmediate(resolve));
(async () => {
  const api = context.ClutchDashboardApp;
  const app = {
    connect: async () => {}, getHostContext: () => ({}), getHostCapabilities: () => ({message:true}),
    callServerTool: async ({name}) => ({structuredContent: name === 'clutch_app_snapshot' ? {...all,readOnly:false} : {}})
  };
  // Wrong: force the HTTP adapter even for supplied MCP apps without location.
  assert.strictEqual(await api.createDashboardApp({app, http:true}), app);
  win.location = {protocol:'https:'};
  win.self = win.top = win;
  await api.createDashboardApp();
  const find = cls => nodes(dashboard, cls)[0];
  const rows = () => nodes(dashboard,'queue-row').map(n => n.children[0].text);
  // Wrong: render checkout controls, omit timestamp, or reorder queues.
  assert.deepStrictEqual([calls.at(-1),find('top-bar').textContent,rows(),/Drain|Serve|Stop|config.yaml|Agent Actions|Load repository|Confirm|Reject|Triage/.test(dashboard.textContent)],
    ['/api/snapshot','Remote viewer (read-only)Last updated '+all.at+'Refresh',
    ['#1 proj-a:urgent','#2 proj-b:urgent','#1 proj-a:planned','#2 proj-b:planned'],false]);
  const picker = find('project-select');
  picker.value = 'proj-b';
  picker.dispatch('change');
  await tick();
  // Wrong: switch locally without requesting a filtered snapshot.
  assert.deepStrictEqual([calls.at(-1),rows()],['/api/snapshot?project=proj-b',['#2 proj-b:urgent','#2 proj-b:planned']]);
  find('db-ticket-row').click();
  const detail = () => find('workspace-detail')?.textContent || '';
  // Wrong: render only stage badges.
  assert(["built feature", "verify build", "reviewed build"].every(text => detail().includes(text)));
  const saved = detail();
  offline = true;
  find('top-bar').children.at(-1).click();
  await tick();
  // Wrong: clear data and focus, or fail silently on a manual refresh.
  assert.deepStrictEqual([find('notice').textContent.includes('Stale'),detail(),rows()],[true,saved,['#2 proj-b:urgent','#2 proj-b:planned']]);
  offline = false;
  filtered.workspace.tickets[0].detail[0].text = 'reconnected';
  await intervals.at(-1).fn();
  // Wrong: keep stale state or drop focus on automatic recovery.
  assert.deepStrictEqual([find('notice').hidden,detail().includes('reconnected')],[true,true]);
})().catch(error => { console.error(error); process.exitCode = 1; });
