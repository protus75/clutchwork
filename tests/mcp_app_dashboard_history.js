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
const snap={helpPick,root:'/repo #space',configPath:'/repo #space/config.yaml',counts:{},help,headerHelp:{engine:'engine',commit:'commit'},rows:[row],verdictDecisions:[],runningStem:null,box:[box('one'),box('two')],boxCounts:{pending:2},boxHeaderHelp:{},steps:JSON.parse(process.argv[3]).map(kind=>({kind,stem:'alpha',timeDisplay:'now',text:'step',path:'step.md',tooltip:'step'})).concat([{kind:'unknown',text:'bad',timeDisplay:'later',tooltip:'bad'}]),engine:true};
let blockSnapshot, calls=[], messages=[], contexts=[], requests=[], capabilities={message:{},updateModelContext:{}}, fileResult={}, engineRunning=true, retroResult={submitted:true,request_id:'retro-req-1'}, retroError=false, triageResult={submitted:true,request_id:'triage-req-1'}, triageError=false;
const app={connect:async()=>{},getHostContext:()=>({theme:'dark',styles:{variables:{'--color-text-primary':'red'}}}),getHostCapabilities:()=>capabilities,callServerTool:async x=>{calls.push(x); if (x.name==='clutch_box_triage' && triageError) return {isError:true,structuredContent:{message:'Triage failed'}}; if (x.name==='clutch_engine_retro' && retroError) return {isError:true,structuredContent:{message:'Retro failed'}}; if (x.name==='clutch_app_snapshot' && blockSnapshot) await blockSnapshot; return {structuredContent:x.name==='clutch_app_ui_state'?{order:['details','steps','tickets','box','stats','settings','help'],open:{details:true,steps:true,tickets:true,box:false,stats:false,settings:false,help:false},heights:{},refreshSeconds:15,statsWindow:'7d',playAction:'drain',recentRepos:['/old/repo']}:x.name==='clutch_app_config'?{retro:{enabled:true,merges:{enabled:true,every:25},settled:{enabled:true,every:40},spikes:{enabled:true,count:5}},scheduler:{parallel:{enabled:false,max_runs:2}}}:x.name==='clutch_app_snapshot'?{...snap}:x.name==='clutch_engine_control'?{engine:engineRunning}:x.name==='clutch_engine_retro'?retroResult:x.name==='clutch_box_triage'?triageResult:x.name==='clutch_prompt'?{text:'prompt text'}:x.name==='clutch_app_stats'?{tree:[{label:'Health',description:'',tooltip:'health tip',children:[{label:'Passed',description:'7',children:[]}]}]}:{value:7}}},request:async x=>{requests.push(x); if(fileResult instanceof Error) throw fileResult; return fileResult},sendMessage:async x=>messages.push(x),updateModelContext:async x=>contexts.push(x)};
function find(n,text) { if(n.text===text)return n; for(const c of n.children) if(typeof c!=='string'){const x=find(c,text);if(x)return x;} }
function findAll(n,text) { return (n.text===text?[n]:[]).concat(n.children.flatMap(c=>typeof c==='string'?[]:findAll(c,text))); }
function rowNode(n,key,value) { if(n.dataset[key]===value)return n; for(const c of n.children) if(typeof c!=='string'){const x=rowNode(c,key,value);if(x)return x;} }
const tick=()=>new Promise(r=>setTimeout(r,0));
(async()=>{
 const calls2=[];
 const snapshot={...snap, history:{merged:{shown:20,total:120,limit:20},resolvedBox:{shown:10,total:40,limit:10},steps:{shown:5,total:5,limit:5}}};
 const testApp={...app,callServerTool:async x=>{calls2.push(x); if(x.name==='clutch_app_ui_state' && x.arguments.action==='get') return {structuredContent:{historyLimits:{merged:20,resolvedBox:10,steps:5},refreshSeconds:0}}; if(x.name==='clutch_app_snapshot') return {structuredContent:snapshot}; return app.callServerTool(x);}};
 await context.ClutchDashboardApp.createDashboardApp({app:testApp,root:dashboard});
 const all=(n,p)=>[...(p(n)?[n]:[]),...n.children.flatMap(c=>typeof c==='string'?[]:all(c,p))];
 const section=k=>all(dashboard,n=>n.dataset.section===k)[0];
 const last=(name)=>calls2.filter(x=>x.name===name).at(-1).arguments;
 const check=(expected)=>{assert.deepEqual(JSON.parse(JSON.stringify(last('clutch_app_snapshot'))),expected); assert.deepEqual(JSON.parse(JSON.stringify(last('clutch_app_ui_state').state.historyLimits)),{merged:expected.merged_limit,resolvedBox:expected.resolved_box_limit,steps:expected.steps_limit});};
 assert.deepEqual(JSON.parse(JSON.stringify(last('clutch_app_snapshot'))),{merged_limit:20,resolved_box_limit:10,steps_limit:5});
 assert(find(section('tickets'),'Showing 20 of 120')); assert(find(section('box'),'Showing 10 of 40')); assert(all(section('steps'),n=>n.className==='history-footer')[0].hidden);
 const input=find(section('settings'),'Recent steps history').parent.children[1]; input.value='100'; input.dispatch('change'); await tick(); check({merged_limit:20,resolved_box_limit:10,steps_limit:100});
 find(section('tickets'),'Show more').click(); await tick(); check({merged_limit:70,resolved_box_limit:10,steps_limit:100});
 find(section('box'),'Show more').click(); await tick(); check({merged_limit:70,resolved_box_limit:40,steps_limit:100});
 find(section('tickets'),'Show all').click(); await tick(); check({merged_limit:'all',resolved_box_limit:40,steps_limit:100});
 snapshot.history.merged.shown=120; for(const f of listeners.focus) await f(); await tick(); assert(all(section('tickets'),n=>n.className==='history-footer')[0].hidden);
 delete snapshot.history; for(const f of listeners.focus) await f(); await tick(); assert(all(section('box'),n=>n.className==='history-footer')[0].hidden);
})().catch(e=>{console.error(e);process.exitCode=1});
