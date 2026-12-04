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
const help={engine:{text:'engine'},commit:{text:'commit'},section:{text:'section'},status:{text:'status',what:'status',link:{label:'path docs',path:'clutch/docs/host-running.md',line:12}},box:{text:'box'},topic:{text:'help',link:{label:'docs',url:'https://example.com'}}};
for (const entry of Object.values(help)) entry.link ||= {label:'docs',url:'https://example.com'};
const row={stem:'alpha',section:'queued',path:'tickets/alpha/ticket.md',graph:{segments:[],circle:0,width:1},status:'ready',tooltip:'tip',priority:'P1',priorityChoices:[{label:'P1'},{label:'P2'}],runsBeforeChoices:[{label:'beta',picked:true}],menu:{clutchConfirm:'on',clutchReject:'on',clutchPriority:'on',clutchRunsBefore:'on',clutchAskDiagnose:'on',clutchAskReview:'on',clutchAskDrafts:'on',clutchLint:'on'},help:{section:'section',status:'status'},detail:[{heading:null,text:'detail'}],next:['topic']};
const box=id=>({id,summary:id,state:'pending',status:'new',path:`box/${id}.md`,help:{class:'box',outcome:'box'},fields:[],menu:{clutchTriage:'on',clutchDismiss:'on'}});
help.extension={what:'extension only',link:{label:'VS Code extension',path:'extension.md'}};
const helpPick=[{kind:'separator',label:'Topics'},{label:'Status',topic:'status'},{label:'Topic',topic:'topic',detail:'fallback'},{kind:'separator',label:'Commands'},{label:'hidden',topic:'command.foo'},{label:'view hidden',topic:'view.foo'},{label:'extension hidden',topic:'extension'},{label:'Settings',command:'settings'}];
const snap={helpPick,root:'/repo #space',configPath:'/repo #space/config.yaml',counts:{},help,headerHelp:{engine:'engine',commit:'commit'},rows:[row],verdictDecisions:[],runningStem:null,box:[box('one'),box('two')],boxCounts:{pending:2},boxHeaderHelp:{},steps:['stage_ok'].map(kind=>({kind,stem:'alpha',timeDisplay:'now',text:'step',path:'step.md',tooltip:'step'})).concat([{kind:'unknown',text:'bad',timeDisplay:'later',tooltip:'bad'}]),engine:false};
let blockSnapshot, calls=[], messages=[], contexts=[], requests=[], capabilities={message:{},updateModelContext:{}}, fileResult={}, engineRunning=false;
const app={connect:async()=>{},getHostContext:()=>({theme:'dark',styles:{variables:{'--color-text-primary':'red'}}}),getHostCapabilities:()=>capabilities,callServerTool:async x=>{calls.push(x); if (x.name==='clutch_app_snapshot' && blockSnapshot) await blockSnapshot; return {structuredContent:x.name==='clutch_app_ui_state'?{order:['details','steps','tickets','box','stats','settings','help'],open:{details:true,steps:true,tickets:true,box:false,stats:false,settings:false,help:false},heights:{},refreshSeconds:15,statsWindow:'7d',playAction:'drain',recentRepos:['/old/repo']}:x.name==='clutch_app_config'?{retro:{enabled:true,merges:{enabled:true,every:25},settled:{enabled:true,every:40},spikes:{enabled:true,count:5}},scheduler:{parallel:{enabled:false,max_runs:2}}}:x.name==='clutch_app_snapshot'?{...snap}:x.name==='clutch_engine_control'?{engine:engineRunning}:x.name==='clutch_prompt'?{text:'prompt text'}:x.name==='clutch_app_stats'?{tree:[{label:'Health',description:'',tooltip:'health tip',children:[{label:'Passed',description:'7',children:[]}]}]}:{value:7}}},request:async x=>{requests.push(x); if(fileResult instanceof Error) throw fileResult; return fileResult},sendMessage:async x=>messages.push(x),updateModelContext:async x=>contexts.push(x)};
function find(n,text) { if(n.text===text)return n; for(const c of n.children) if(typeof c!=='string'){const x=find(c,text);if(x)return x;} }
function findAll(n,text) { return (n.text===text?[n]:[]).concat(n.children.flatMap(c=>typeof c==='string'?[]:findAll(c,text))); }
function rowNode(n,key,value) { if(n.dataset[key]===value)return n; for(const c of n.children) if(typeof c!=='string'){const x=rowNode(c,key,value);if(x)return x;} }
const tick=()=>new Promise(r=>setTimeout(r,0));

const baseCall=app.callServerTool;
app.callServerTool=async x=>x.name==='clutch_box_triage'?{structuredContent:{started:true,pid:731}}:x.name==='clutch_engine_retro'?{structuredContent:{started:true,pid:732}}:baseCall(x);
const all=(n,p)=>[...(p(n)?[n]:[]),...n.children.flatMap(c=>typeof c==='string'?[]:all(c,p))];
(async()=>{
 await context.ClutchDashboardApp.createDashboardApp({app,root:dashboard});
 const top=all(dashboard,n=>n.className==='top-bar')[0], notice=all(dashboard,n=>n.className==='notice')[0];
 assert(find(top,'Bulk Triage')); assert(find(top,'Run Retro'));
 find(top,'Bulk Triage').click(); await tick(); assert(!notice.hidden && notice.textContent==='Triage started (pid 731)');
 find(top,'Run Retro').click(); await tick(); assert(!notice.hidden && notice.textContent==='Retro started (pid 732)');
 snap.boxCounts.pending=0; for(const f of listeners.focus) await f(); await tick(); assert(!find(top,'Bulk Triage'));
})().catch(e=>{console.error(e);process.exitCode=1});
