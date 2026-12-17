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
const row={stem:'alpha',section:'queued',path:'tickets/alpha/ticket.md',graph:{segments:[],circle:0,width:1},status:'ready',priority:'P1',priorityChoices:[{label:'P1'},{label:'P2'}],runsBeforeChoices:[{label:'beta',picked:true}],menu:{clutchConfirm:'on',clutchReject:'on',clutchPriority:'on',clutchRunsBefore:'on',clutchLint:'on'},help:{section:'topic'},detail:[],next:[]};
let activeRepo='/repo/fungo', engineRunning=true;
const calls=[];
const snapshot=root=>({root,rows:[row],box:[{id:'one',summary:'suggestion',state:'pending',status:'new',help:{class:'topic',outcome:'topic'},fields:[],menu:{clutchTriage:'on',clutchDismiss:'on'}}],boxCounts:{pending:1},steps:[],help:{topic:{text:'help'}},headerHelp:{engine:'topic',commit:'topic'},boxHeaderHelp:{},counts:{},verdictDecisions:[],engine:engineRunning});
const app={connect:async()=>{},getHostContext:()=>({}),getHostCapabilities:()=>({message:{}}),sendMessage:async()=>{},callServerTool:async call=>{
 calls.push(call);
 const {name,arguments:args}=call;
 if(name==='clutch_engine_control' && args.action==='stop') engineRunning=false;
 if(name==='clutch_engine_start') engineRunning=true;
 return {structuredContent:name==='clutch_app_snapshot'?snapshot(args.repo || activeRepo):name==='clutch_app_ui_state'?{refreshSeconds:0,recentRepos:['/repo/other']}:name==='clutch_engine_control'?{engine:engineRunning}:name==='clutch_app_stats'?{tree:[]}:name==='clutch_prompt'?{text:'review drafts'}:{}};
}};
const all=(n,p)=>[...(p(n)?[n]:[]),...n.children.flatMap(c=>typeof c==='string'?[]:all(c,p))];
const find=text=>all(dashboard,n=>n.tag==='button' && n.text===text)[0];
const section=key=>all(dashboard,n=>n.dataset.section===key)[0];
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const last=(name,action)=>calls.filter(c=>c.name===name && (!action || c.arguments.action===action)).at(-1);
function pinned(call,repo,label) {
 // Reject omitting repo in Auto, keeping the previous root, or preferring snap.root over an explicit selection.
 assert.equal(call?.arguments.repo,repo,label);
}
function globalCall(call,label) {
 // Reject pinning a global/follow-active call to the rendered root (including repo: "").
 assert(call && !Object.hasOwn(call.arguments,'repo'),label);
}
async function click(label,name,repo,action) {
 const before=calls.length;
 find(label).click(); await tick();
 pinned(calls.slice(before).find(c=>c.name===name && (!action || c.arguments.action===action)),repo,label);
}
async function selectRepo(repo) {
 const picker=all(dashboard,n=>n.className==='repo-select')[0];
 picker.value=repo; picker.dispatch('change'); await tick();
}
(async()=>{
 await context.ClutchDashboardApp.createDashboardApp({app,root:dashboard});
 // Refresh again with a populated snapshot: boot alone cannot expose accidentally pinned refreshes.
 for(const f of listeners.focus) f(); await tick();
 globalCall(last('clutch_app_snapshot'),'Auto snapshot follows active project');
 globalCall(last('clutch_engine_control','ping'),'Auto ping follows active project');
 // A failed initial hydration retries after snap.root is populated; reject pinning that retry.
 let failHydration=true;
 const hydratedApp={...app,callServerTool:async call=>{
   if(failHydration && call.name==='clutch_app_ui_state') { failHydration=false; return {isError:true,structuredContent:{message:'retry hydration'}}; }
   return app.callServerTool(call);
 }};
 await context.ClutchDashboardApp.createDashboardApp({app:hydratedApp,root:new Node()});
 globalCall(last('clutch_app_ui_state','get'),'Auto global UI state get');
 pinned(last('clutch_app_config','get'),'/repo/fungo','config get follows rendered repo');
 const ticket=()=>all(dashboard,n=>n.dataset.stem==='alpha')[0];
 ticket().click();
 for(const [label,name] of [['Confirm','clutch_app_ticket_confirm'],['Reject','clutch_app_ticket_reject'],['Set priority','clutch_ticket_order'],['Set runs before','clutch_ticket_order'],['Bulk Triage','clutch_box_triage'],['Stop','clutch_engine_control'],['Drain','clutch_engine_start'],['Run Retro','clutch_engine_retro'],['Save config.yaml','clutch_app_config'],['Review Drafts','clutch_prompt']]) {
   await click(label,name,'/repo/fungo',label==='Stop'?'stop':label==='Save config.yaml'?'set':undefined);
 }
 ticket().dispatch('contextmenu');
 await click('Lint','clutch_ticket_lint','/repo/fungo');
 all(dashboard,n=>n.dataset.id==='one')[0].click();
 await click('Triage','clutch_box_triage','/repo/fungo');
 await click('Dismiss','clutch_box_dismiss','/repo/fungo');
 section('stats').open=true; section('stats').dispatch('toggle'); await tick();
 pinned(last('clutch_app_stats'),'/repo/fungo','stats follows rendered repo');
 globalCall(last('clutch_app_ui_state','set'),'Auto global UI state set');
 // Active host changed, but no new snapshot has been fetched: actions still target what is displayed.
 activeRepo='/repo/new-active';
 await click('Review Drafts','clutch_prompt','/repo/fungo');
 await selectRepo('/repo/other');
 pinned(last('clutch_app_snapshot'),'/repo/other','explicit snapshot');
 pinned(last('clutch_engine_control','ping'),'/repo/other','explicit ping');
 ticket().click();
 await click('Confirm','clutch_app_ticket_confirm','/repo/other');
 await click('Review Drafts','clutch_prompt','/repo/other');
 section('stats').dispatch('toggle'); await tick();
 pinned(last('clutch_app_ui_state','set'),'/repo/other','explicit UI state');
 await selectRepo('');
 globalCall(last('clutch_app_snapshot'),'return to Auto snapshot');
 globalCall(last('clutch_engine_control','ping'),'return to Auto ping');
 ticket().click();
 await click('Confirm','clutch_app_ticket_confirm','/repo/new-active');
 pinned(last('clutch_app_config','get'),'/repo/new-active','new Auto config root');
 pinned(last('clutch_app_stats'),'/repo/new-active','new Auto stats root');
})().catch(error=>{console.error(error);process.exitCode=1});
