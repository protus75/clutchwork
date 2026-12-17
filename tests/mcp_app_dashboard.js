'use strict';
const assert = require('assert'), fs = require('fs'), vm = require('vm');
class Node {
 constructor(tag='div') { this.tag=tag; this.children=[]; this.dataset={}; this.style={setProperty:(k,v)=>{this.style[k]=v}}; this.events={}; this.className=''; this.classList={add:(c)=>{this.className+=' '+c},toggle(){}}; this.text=''; this.value=''; this.open=false; this.hidden=false; }
 set textContent(v) { this.text=v; this.children=[]; } get textContent() { return this.text+this.children.map(c=>typeof c==='string'?c:c.textContent).join(''); }
 append(...c) { for(const x of c) { if(typeof x!=='string') x.parent=this; this.children.push(x); } } prepend(...c) { for(const x of c) if(typeof x!=='string') x.parent=this; this.children.unshift(...c); } replaceChildren(...c) { this.text=''; this.children=[]; this.append(...c); }
 addEventListener(t,f) { (this.events[t] ||= []).push(f); } setAttribute(k,v) { this[k]=v; } cloneNode() { return new Node('svg'); }
 contains(node) { return node===this || this.children.some(c=>typeof c!=='string' && c.contains(node)); }
 insertBefore(node,ref) { const old=this.children.indexOf(node); if(old>=0)this.children.splice(old,1); const at=this.children.indexOf(ref); this.children.splice(at<0?this.children.length:at,0,node); node.parent=this; }
 select() { this.selected=true; } remove() { const i=this.parent.children.indexOf(this); if(i>=0)this.parent.children.splice(i,1); this.parent=null; }
 get nextSibling() { const siblings=this.parent?.children || []; return siblings[siblings.indexOf(this)+1]; }
 getBoundingClientRect() { return {height:100}; }
 get selectedOptions() { return this.children.filter(c=>c.selected); }
 dispatch(t,event={}) { for(const f of this.events[t] || []) f({preventDefault(){},target:this,clientX:12,clientY:34,...event}); }
 click(event={}) { this.dispatch('click',event); }
}
const dashboard=new Node(), html=new Node('html'), body=new Node('body'), svg=new Node('svg'), listeners={};
const doc={documentElement:html,body,createElement:t=>new Node(t),createElementNS:(ns,t)=>new Node(t),getElementById:()=>dashboard,querySelector:()=>svg,addEventListener:(k,v)=>{(listeners['doc:'+k] ||= []).push(v)}};
const opened=[]; const win={addEventListener:(k,v)=>{(listeners[k] ||= []).push(v)},removeEventListener:(k,v)=>{listeners[k]=(listeners[k]||[]).filter(f=>f!==v)},open:(...args)=>opened.push(args)};
const copied=[]; let fallbackResult=true, fallbackCalls=[]; doc.execCommand=command=>{ const textarea=body.children.at(-1); fallbackCalls.push([command,textarea?.value,textarea?.selected]); return fallbackResult; };
const intervals=[], cleared=[]; const context={navigator:{clipboard:{writeText:async text=>copied.push(text)}},document:doc,window:win,globalThis:null,__CLUTCH_DASHBOARD_NO_AUTOBOOT__:true,console,URL, setTimeout,clearTimeout,setInterval:(fn,ms)=>{intervals.push({fn,ms});return intervals.length},clearInterval:id=>cleared.push(id)}; context.globalThis=context;
vm.createContext(context); const source=fs.readFileSync(process.argv[2],'utf8').match(/<script>([\s\S]*)<\/script>/)[1]; vm.runInContext(source,context);
const help={engine:{text:'engine'},commit:{text:'commit'},section:{text:'section'},status:{text:'status',what:'status',link:{label:'path docs',path:'clutch/docs/host-running.md',line:12}},box:{text:'box'},topic:{text:'help',link:{label:'docs',url:'https://example.com'}}};
for (const entry of Object.values(help)) entry.link ||= {label:'docs',url:'https://example.com'};
const row={stem:'alpha',section:'queued',path:'tickets/alpha/ticket.md',graph:{segments:[],circle:0,width:1},status:'ready',tooltip:'tip',priority:'P1',priorityChoices:[{label:'P1'},{label:'P2'}],runsBeforeChoices:[{label:'beta',picked:true}],menu:{clutchCopyStem:'on',clutchConfirm:'on',clutchReject:'on',clutchPriority:'on',clutchRunsBefore:'on',clutchAskDiagnose:'on',clutchAskReview:'on',clutchAskDrafts:'on',clutchLint:'on'},help:{section:'section',status:'status'},detail:[{heading:null,text:'detail'}],next:['topic']};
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
 await context.ClutchDashboardApp.createDashboardApp({app,root:dashboard});
 const path=require('path'), repoRoot=path.resolve(__dirname,'..');
 const viewCss=fs.readFileSync(path.join(repoRoot,'vscode-clutchwork/media/view.css'),'utf8'), css=fs.readFileSync(path.join(repoRoot,'clutch/ui/dashboard.css'),'utf8');
 for(const token of new Set(viewCss.match(/--vscode-[A-Za-z0-9-]+/g))) assert(css.includes(token+':'), `missing ${token}`);
 assert(/\.step-row\s*\{[^}]*display:\s*flex[^}]*width:\s*100%/s.test(css));
 const rule=selector=>css.split(selector+' {')[1]?.split('}')[0] || '';
 assert(/opacity:\s*1/.test(rule('.step-row:disabled')) && /cursor:\s*default/.test(rule('.step-row:disabled')));
 for(const [kind,color] of [['muted','--vscode-foreground'],['passed','--clutch-icon-passed'],['failed','--clutch-icon-failed'],['warning','--clutch-icon-warning']]) assert(rule('.step-row.step-'+kind).includes('var('+color+')'));
 assert(!/font-weight:\s*bold/.test(rule('.step-stem'))); assert(!/margin-left:\s*auto/.test(rule('.step-time'))); assert(!/color\s*:/.test(rule('.step-time'))); assert(rule('.step-text').includes('var(--vscode-descriptionForeground)'));
 const all=(n,p)=>[...(p(n)?[n]:[]),...n.children.flatMap(c=>typeof c==='string'?[]:all(c,p))];
 const section=k=>all(dashboard,n=>n.tag==='details'&&n.dataset.section===k)[0];
 const helpContainer=section('help').children[1].children[0]; assert.equal(helpContainer.children[0].className,'lifecycle-diagram'); assert.equal(helpContainer.children[0].children[0].tag,'svg'); assert(find(helpContainer,'Topics')); assert(find(helpContainer,'Status')); assert(!find(helpContainer,'Commands')); assert(!find(helpContainer,'hidden')); assert(!find(helpContainer,'view hidden')); assert(!find(helpContainer,'extension hidden')); assert(!find(helpContainer,'VS Code extension')); assert(!helpContainer.textContent.includes('command.foo:')); assert.equal(find(helpContainer,'status').className,'help-desc');
 for(const [selector,values] of [['.lifecycle-diagram svg',['width: 100%','height: auto','display: block']],['.section-body',['height: 200px','overflow: auto']],['[data-section="tickets"] > .section-body',['height: 280px']],['[data-section="details"] > .section-body',['height: 180px']],['[data-section="steps"] > .section-body',['height: 160px']],['.section-resizer',['cursor: ns-resize','user-select: none','touch-action: none']]]) for(const value of values) assert(rule(selector).includes(value));
 assert.deepEqual(dashboard.children.filter(n=>n.dataset.section).map(n=>n.dataset.section),['details','steps','tickets','box','stats','settings','help']);
 assert(calls.some(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='get'));
 assert(calls.some(x=>x.name==='clutch_app_config'&&x.arguments.action==='get')); assert.equal(intervals[0].ms,15000);
 const refreshControl=find(section('settings'),'Refresh seconds').parent.children[1]; assert.equal(refreshControl.step,1); refreshControl.value='2.5'; refreshControl.dispatch('change'); assert(cleared.includes(1)); assert.equal(intervals.at(-1).ms,3000); assert(calls.some(x=>x.name==='clutch_app_ui_state'&&x.arguments.state?.refreshSeconds===3));
 let release; blockSnapshot=new Promise(r=>release=r); const beforeSnapshot=calls.filter(x=>x.name==='clutch_app_snapshot').length; intervals.at(-1).fn(); intervals.at(-1).fn(); assert.equal(calls.filter(x=>x.name==='clutch_app_snapshot').length,beforeSnapshot+1); release(); blockSnapshot=null; await tick();
 const maxRuns=find(section('settings'),'Parallel max runs').parent.children[1]; maxRuns.value='9'; maxRuns.dispatch('input'); intervals.at(-1).fn(); await tick(); assert.equal(maxRuns.value,'9'); // Reject polling that replaces an unsaved edit.
 find(section('settings'),'Save config.yaml').click(); await tick(); assert.equal(calls.filter(x=>x.name==='clutch_app_config'&&x.arguments.action==='set').at(-1).arguments.updates.scheduler.parallel.max_runs,9); // Reject saving the stale on-disk value.
 const live=intervals.length; refreshControl.value='0'; refreshControl.dispatch('change');
 assert(cleared.includes(live)); // Reject leaving the current timer running when polling is disabled.
 assert.equal(intervals.length,live); // Reject scheduling a replacement timer at zero milliseconds.
 assert(calls.some(x=>x.name==='clutch_app_ui_state'&&x.arguments.state?.refreshSeconds===0));
 find(section('settings'),'Save config.yaml').click(); await tick(); assert(calls.some(x=>x.name==='clutch_app_config'&&x.arguments.action==='set'&&x.arguments.updates.retro.merges.every===25));
 assert(find(dashboard,'Bulk Triage'));
 for(const [k,title] of [['tickets','Tickets'],['details','Details'],['steps','Recent Steps']]) { assert(section(k).open); assert(find(section(k),title)); }
 assert(section('box').open); // A fresh state opens pending suggestions.
 const boxBody=section('box').children[1], boxToolbar=boxBody.children[1];
 // Reject an action bar below the rows, a misplaced footer, or a toolbar outside this section.
 assert.equal(boxBody.children[0].className,'view-header'); assert.equal(boxToolbar.className,'toolbar');
 assert(rowNode(boxBody.children[2],'id','one')); assert.equal(boxBody.children[3].className,'history-footer'); assert.equal(boxBody.children.length,4);
 const boxBulk=find(boxToolbar,'Bulk Triage'); assert(boxBulk && boxBulk.tag==='button');
 const beforeBoxTriage=calls.length; boxBulk.click(); await tick();
 const boxTriageCalls=calls.slice(beforeBoxTriage); const boxTriage=boxTriageCalls.find(x=>x.name==='clutch_box_triage');
 assert(boxTriage && JSON.stringify(boxTriage.arguments)==='{"ids":[],"repo":"/repo #space"}'); // Reject another tool or nonempty selection.
 assert(boxTriageCalls.some(x=>x.name==='clutch_app_snapshot')); // Reject mutation without refreshing.
 for(const k of ['stats','settings','help']) assert(!section(k).open);
 assert(!all(dashboard,n=>n.tag==='nav'&&n.className==='tabs').length);
 const steps=all(section('steps'),n=>n.className.startsWith('step-row ')); assert.equal(steps.length,JSON.parse(process.argv[3]).length+1); assert.equal(steps[0].children[1].className,'step-time'); assert(steps.at(-1).className.includes('step-warning'));
 const kinds=JSON.parse(process.argv[3]); for (const [i,kind] of kinds.entries()) { const color=kind==='engine_start'?'passed':kind==='engine_stop'?'failed':kind==='engine_lost'?'warning':kind.endsWith('_start')?'muted':kind.endsWith('_ok')?'passed':'failed'; assert(steps[i].className.includes('step-'+color),kind); assert.deepEqual(steps[i].children.map(n=>n.className.trim()),['step-icon','step-time','step-stem','step-text']); }
 for(const [kind,path] of [['engine_start','M4 2v12l9-6L4 2zm1.5 2.7L10.4 8l-4.9 3.3V4.7z'],['engine_stop','M3 3h10v10H3V3zm1.5 1.5v7h7v-7h-7z'],['preflight_start','M15 1c-5 0-8 2-10 6L2 8 1 11l4-1 1 1-1 4 3-1 1-3c4-2 6-5 6-10zM10 4a1.5 1.5 0 1 1 0 3 1.5 1.5 0 0 1 0-3z']]) assert.equal(steps[kinds.indexOf(kind)].children[0].children[0].d,path);
 for(const step of steps.slice(0,-1)) { assert(all(step,n=>n.tag==='svg').length); assert(find(step,'alpha')); assert(find(step,'step')); assert(find(step,'now')); assert(!step.textContent.includes('unknown step kind')); }
 assert(all(steps.at(-1),n=>n.tag==='svg').length); assert(steps.at(-1).textContent.includes('unknown step kind unknown'));
 section('stats').open=true; section('stats').dispatch('toggle'); await tick();
 assert(calls.some(x=>x.name==='clutch_app_stats'&&x.arguments.window==='7d'&&x.arguments.tree===true));
 const statsWindow=section('stats').children[1].children[0], settingsWindow=find(section('settings'),'Stats window').parent.children[1];
 statsWindow.value='30d'; statsWindow.dispatch('change'); await tick();
 assert.equal(settingsWindow.value,'30d'); // Reject updating stats while leaving the Settings preference stale at 7d.
 assert.equal(calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').at(-1).arguments.state.statsWindow,'30d'); // Reject persisting the previous window instead of the selected one.
 const health=all(section('stats'),n=>n.className==='stats-row'&&n.tag==='details').find(n=>find(n,'Health'));
 assert(health); // Reject unformatted or non-collapsible parent metrics.
 assert.equal(health.children[0].title,'health tip'); // Reject a dropped parent tooltip.
 const passed=all(health,n=>n.className==='stats-row'&&n.tag==='div').find(n=>find(n,'Passed'));
 assert(passed && find(passed,'7')); // Reject flattened children or an incorrect metric value.
 assert(!all(section('stats'),n=>n.tag==='pre').length);
 for (const value of ['#B180D7','#3794FF','#EA5C00','#73C991','#F14C4C','#CCA700','#388A34','#E51400','#BF8803']) assert(css.includes(value));
 assert(!css.includes('--vscode-clutchwork-merged: var(--color-text-success')); assert(!css.includes('--vscode-clutchwork-blocked: var(--color-text-warning'));
 assert(css.includes('font-size: var(--vscode-font-size, 13px)')); for(const cls of ['view-header','menu-sep','agent-actions','section-body','section-resizer']) assert(css.includes('.'+cls));
 assert.equal(all(dashboard,n=>n.className==='view-header').length,2);
 const original=dashboard.children.filter(n=>n.className==='sidebar-section'); const summary=original[1].children[0]; find(summary,'▲').click({stopPropagation(){}}); assert(dashboard.children.indexOf(original[1])<dashboard.children.indexOf(original[0])); assert(calls.some(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set'));
 let sets=calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').length; original[0].open=false; original[0].dispatch('toggle'); assert.equal(calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').length,++sets);
 original[0].children[0].dispatch('dragstart'); original[1].children[0].dispatch('drop'); assert.equal(calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').length,++sets); assert(dashboard.children.indexOf(original[0])<dashboard.children.indexOf(original[1]));
 // Reject inserting before a lower adjacent target, which leaves the order unchanged.
 original[0].children[0].dispatch('dragstart'); original[1].children[0].dispatch('drop'); assert(dashboard.children.indexOf(original[0])>dashboard.children.indexOf(original[1]));
 // Reject landing one position short when dragging onto the final section.
 original[0].children[0].dispatch('dragstart'); original.at(-1).children[0].dispatch('drop'); assert.equal(dashboard.children.filter(n=>n.className==='sidebar-section').at(-1),original[0]);
 const bodySection=original[0].children[1], handle=original[0].children[2]; doc.body.style.userSelect='text'; handle.dispatch('pointerdown',{clientY:100}); assert.equal(doc.body.style.userSelect,'none'); for(const f of listeners.pointermove) f({clientY:-100}); assert.equal(bodySection.style.height,'60px'); await tick(); sets=calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').length; for(const f of [...listeners.pointerup]) f(); assert.equal(doc.body.style.userSelect,'text'); await tick(); assert.equal(calls.filter(x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='set').length,sets+1);
 const top=all(dashboard,n=>n.className==='top-bar')[0]; for(const name of ['Refresh','Open config.yaml']) assert(all(top,n=>n.title===name && n.tag==='button').length);
 assert(!find(section('details'),'Open config.yaml')); for(const name of ['run.md','checks.json','review.md','diagnosis.json','rework.md']) assert(!find(section('details'),name));
 const switcher=all(dashboard,n=>n.className==='repo-switcher')[0]; assert(switcher.hidden); const picker=all(top,n=>n.className==='repo-select')[0]; assert.equal(picker.children[0].textContent,'Auto: repo #space'); assert.equal(picker.value,''); assert(!('repo' in calls.filter(x=>x.name==='clutch_app_snapshot').at(-1).arguments)); assert.equal(picker.children[2].title,'/old/repo'); picker.value='__other__'; picker.dispatch('change'); assert(!switcher.hidden); picker.value='/old/repo'; picker.dispatch('change'); await tick(); assert(switcher.hidden); assert(calls.some(x=>x.name==='clutch_app_snapshot' && x.arguments.repo==='/old/repo')); let currentPicker=all(top,n=>n.className==='repo-select')[0]; currentPicker.value=''; currentPicker.dispatch('change'); await tick(); assert(!('repo' in calls.filter(x=>x.name==='clutch_app_snapshot').at(-1).arguments));
 rowNode(dashboard,'stem','alpha').click(); assert(section('details').textContent.includes('alpha')); snap.root='/different/project'; for(const f of listeners.focus) await f(); await tick(); assert(section('details').textContent.includes('Nothing running')); assert.equal(all(top,n=>n.className==='repo-select')[0].children[0].textContent,'Auto: project'); snap.root='/repo #space'; for(const f of listeners.focus) await f(); await tick();
 all(top,n=>n.title==='Open config.yaml')[0].click(); await tick(); assert(requests.at(-1).params.uri.endsWith('/config.yaml')); requests.length=0;
 let ticket=rowNode(dashboard,'stem','alpha'); const beforeHover=contexts.length; ticket.dispatch('mouseenter'); assert.equal(contexts.length,beforeHover); assert(section('details').textContent.includes('alpha')); ticket.parent.dispatch('mouseleave'); assert(section('details').textContent.includes('Nothing running')); ticket.dispatch('contextmenu'); let menu=all(dashboard,n=>n.className==='context-menu')[0]; assert(!menu.hidden); for(const name of ['Confirm (keep)','Reject (kill)','Run before...','Set priority...','Lint','Open ticket.md','Ask Agent: diagnose','Ask Agent: review','Ask Agent: drafts']) assert(find(menu,name),name); for (const name of ['Open run.md','Open review.md','Open diagnosis.json']) assert(!find(menu,name)); assert.equal(all(menu,n=>n.className==='menu-sep').length,3); find(menu,'Set priority...').click();

 // Reject a misplaced item, a wrong clipboard value, and fallback failures hidden from the operator.
 assert.equal(menu.children[0].textContent,'Open ticket.md'); assert.equal(menu.children[1].textContent,'Copy Stem');
 find(menu,'Copy Stem').click(); await tick(); assert.deepEqual(copied,['alpha']); assert.equal(fallbackCalls.length,0);
 context.navigator.clipboard.writeText=async()=>{throw new Error('denied')}; ticket.dispatch('contextmenu'); find(menu,'Copy Stem').click(); await tick(); assert.deepEqual(fallbackCalls.at(-1),['copy','alpha',true]); assert.equal(body.children.length,0);
 delete context.navigator.clipboard; ticket.dispatch('contextmenu'); find(menu,'Copy Stem').click(); await tick(); assert.equal(fallbackCalls.length,2); assert.deepEqual(fallbackCalls.at(-1),['copy','alpha',true]); assert.equal(body.children.length,0);
 fallbackResult=false; ticket.dispatch('contextmenu'); find(menu,'Copy Stem').click(); await tick(); assert(dashboard.textContent.includes('Could not copy ticket stem.')); assert.equal(body.children.length,0); fallbackResult=true;
 row.menu.clutchCopyStem='off'; ticket.dispatch('contextmenu'); assert(!find(menu,'Copy Stem')); row.menu.clutchCopyStem='on'; ticket.dispatch('contextmenu'); find(menu,'Set priority...').click();
 assert.equal(menu.style.left,'12px'); assert.equal(menu.style.top,'34px'); find(menu,'P2').click(); await tick(); assert(calls.some(x=>x.name==='clutch_ticket_order'&&x.arguments.priority==='P2'));
 for(const [label,tool] of [['Confirm (keep)','clutch_app_ticket_confirm'],['Reject (kill)','clutch_app_ticket_reject']]) { ticket=rowNode(dashboard,'stem','alpha'); ticket.dispatch('contextmenu'); find(menu,label).click(); await tick(); assert(calls.some(x=>x.name===tool&&x.arguments.stem==='alpha')); }
 ticket=rowNode(dashboard,'stem','alpha'); ticket.dispatch('contextmenu'); find(menu,'Run before...').click(); find(menu,'Set runs before').click(); await tick(); assert(calls.some(x=>x.name==='clutch_ticket_order'&&x.arguments.runs_before?.join(',')==='beta'));
 ticket=rowNode(dashboard,'stem','alpha'); ticket.dispatch('contextmenu'); for(const f of listeners.keydown) f({key:'Escape'}); assert(menu.hidden);
 ticket.dispatch('contextmenu'); for(const f of listeners['doc:click']) f({target:dashboard}); assert(menu.hidden);
 assert.equal(html['data-theme'],'dark'); assert.equal(html.style['--color-text-primary'],'red');
 app.onhostcontextchanged({theme:'light',styles:{variables:{'--color-text-primary':'blue'}}}); assert.equal(html['data-theme'],'light'); assert.equal(html.style['--color-text-primary'],'blue');
 app.ontoolresult({structuredContent:{repo:'/another'}}); await tick(); assert(!('repo' in calls.filter(x=>x.name==='clutch_app_snapshot').at(-1).arguments)); assert(calls.some(x=>x.name==='clutch_app_snapshot')); assert(calls.some(x=>x.name==='clutch_app_stats'&&x.arguments.window==='7d'));
 for(const name of ['Tickets','Details','Recent Steps','Suggestion Box','Stats','Help & Lifecycle']) assert(find(dashboard,name));
 ticket=rowNode(dashboard,'stem','alpha'); ticket.click(); await tick(); assert(contexts.some(x=>x.content[0].name==='alpha'));
 for(const name of ['Confirm','Reject','Set priority','Set runs before']) { find(dashboard,name).click(); await tick(); }
 for(const name of ['clutch_app_ticket_confirm','clutch_app_ticket_reject','clutch_ticket_order']) assert(calls.some(x=>x.name===name));
 // Reject missing toolbar placement or icon, wrong arguments, stale snapshots, and lost confirmations.
 const bulk=find(top,'Bulk Triage'); assert(bulk && bulk.tag==='button' && all(bulk,n=>n.tag==='svg').some(n=>n.children[0].d==='M1 2h14v12H1zm2 2v5h3l1 2h2l1-2h3V4z'));
 app.ontoolinput({arguments:{repo:'/chosen-triage'}}); await tick(); const beforeTriage=calls.length; find(top,'Bulk Triage').click(); await tick();
 const triageCall=calls.slice(beforeTriage).find(x=>x.name==='clutch_box_triage'); assert(triageCall && triageCall.arguments.ids.length===0 && triageCall.arguments.repo==='/chosen-triage');
 assert(calls.slice(beforeTriage).some(x=>x.name==='clutch_app_snapshot'));
 const triageNotice=all(dashboard,n=>n.className==='notice')[0]; assert(!triageNotice.hidden && triageNotice.textContent==='Triage submitted: triage-req-1');
 triageResult={submitted:true}; find(top,'Bulk Triage').click(); await tick(); assert(!triageNotice.hidden && triageNotice.textContent==='Triage submitted');
 triageError=true; find(top,'Bulk Triage').click(); await tick(); assert(!triageNotice.hidden && triageNotice.textContent.includes('Triage failed')); triageError=false;
 snap.boxCounts.pending=0; for(const f of listeners.focus) await f(); await tick(); assert(!find(top,'Bulk Triage')); // Reject a clickable action with no pending messages.
 snap.boxCounts.pending=2; for(const f of listeners.focus) await f(); await tick(); assert(find(top,'Bulk Triage')); // Reject failure to restore the action.
 const retro=find(top,'Run Retro'); assert(retro && retro.tag==='button'); assert(all(retro,n=>n.tag==='svg').length); // Reject omission, placement outside the toolbar, or a missing icon.
 app.ontoolinput({arguments:{repo:'/chosen-retro'}}); await tick(); const beforeRetro=calls.length; find(top,'Run Retro').click(); await tick();
 assert(calls.slice(beforeRetro).some(x=>x.name==='clutch_engine_retro' && x.arguments.repo==='/chosen-retro')); // Reject another tool or losing the explicit repository.
 assert(calls.slice(beforeRetro).some(x=>x.name==='clutch_app_snapshot')); // Reject submitting without refreshing.
 const notice=all(dashboard,n=>n.className==='notice')[0]; assert(!notice.hidden && notice.textContent==='Retro submitted: retro-req-1'); // Reject a cleared or hidden confirmation.
 retroResult={submitted:true}; find(top,'Run Retro').click(); await tick(); assert(!notice.hidden && notice.textContent==='Retro submitted'); // Reject omitting confirmation without an ID.
 retroError=true; find(top,'Run Retro').click(); await tick(); assert(notice.textContent.includes('Retro failed') && !notice.hidden); // Reject swallowing a tool error.
 retroError=false; app.ontoolinput({arguments:{repo:''}}); await tick(); rowNode(dashboard,'stem','alpha').click();
 assert(!find(dashboard,'Drain')); assert(!find(dashboard,'Serve')); assert(find(dashboard,'Stop'));
 find(dashboard,'Stop').click(); await tick(); assert(calls.some(x=>x.name==='clutch_engine_control'&&x.arguments.action==='stop'));
 engineRunning=false; snap.engine=false; for(const f of listeners.focus) await f(); await tick(); assert(!find(dashboard,'Stop')); assert(find(top,'Run Retro')); assert(find(top,'Bulk Triage')); triageResult={started:true,pid:912}; find(top,'Bulk Triage').click(); await tick(); assert(!notice.hidden && notice.textContent==='Triage started (pid 912)'); triageResult={started:true}; find(top,'Bulk Triage').click(); await tick(); assert(!notice.hidden && notice.textContent==='Triage started'); retroResult={started:true,pid:913}; find(top,'Run Retro').click(); await tick(); assert(!notice.hidden && notice.textContent==='Retro started (pid 913)'); retroResult={started:true}; find(top,'Run Retro').click(); await tick(); assert(!notice.hidden && notice.textContent==='Retro started'); snap.boxCounts.pending=0; for(const f of listeners.focus) await f(); await tick(); assert(!find(top,'Bulk Triage')); snap.boxCounts.pending=2; assert(find(dashboard,'Drain')); assert(find(dashboard,'Serve'));
 find(dashboard,'Drain').click(); await tick(); assert(calls.some(x=>x.name==='clutch_engine_start'&&x.arguments.mode==='drain'));
 find(dashboard,'Open ticket.md').click(); await tick(); assert.equal(requests[0].method,'com.google.antigravity/toggle-aux-pane'); assert.equal(requests[0].params.uri,'file:///repo%20%23space/tickets/alpha/ticket.md');
 find(dashboard,'path docs').click(); await tick(); assert.equal(requests.at(-1).params.uri,'file:///repo%20%23space/clutch/docs/host-running.md');
 const links=findAll(dashboard,'Learn more'); const beforeDetailHelp=requests.length; links[0].click(); await tick(); assert.equal(requests.length,beforeDetailHelp+1); assert.equal(requests.at(-1).params.uri,'file:///repo%20%23space/clutch/docs/host-running.md'); links[1].click(); assert.equal(opened.at(-1)[0],'https://example.com');
 const urlLink=find(dashboard,'docs'); assert.equal(urlLink.href,'https://example.com'); assert.equal(urlLink.target,'_blank');
 find(dashboard,'Supervise Drain Loop').click(); await tick(); assert.equal(messages[0].content[0].text,'prompt text');
 const checkbox=find(dashboard,'Run in new chat ').children[0]; checkbox.checked=true; find(dashboard,'Review Drafts').click(); await tick(); assert.equal(messages[1]._meta['com.google.antigravity/message'].target,'new');
 rowNode(dashboard,'id','one').click({}); rowNode(dashboard,'id','two').click({ctrlKey:true}); await tick(); assert(contexts.some(x=>x.content[0].name==='two'));
 let boxRow=rowNode(dashboard,'id','one'); boxRow.dispatch('contextmenu'); assert(!menu.hidden); for(const name of ['Triage','Dismiss','Open message file','Ask Agent: discuss']) assert(find(menu,name));
 find(menu,'Triage').click(); await tick(); assert(calls.some(x=>x.name==='clutch_box_triage'&&x.arguments.ids.join(',')==='one,two'));
 boxRow=rowNode(dashboard,'id','one'); boxRow.dispatch('contextmenu'); find(menu,'Dismiss').click(); await tick(); assert(calls.some(x=>x.name==='clutch_box_dismiss'&&x.arguments.ids.join(',')==='one,two'));
 find(dashboard,'Triage').click(); await tick(); find(dashboard,'Dismiss').click(); await tick(); assert(calls.some(x=>x.name==='clutch_box_triage'&&x.arguments.ids.length===2)); assert(calls.some(x=>x.name==='clutch_box_dismiss'&&x.arguments.ids.length===2));
 row.menu={clutchConfirm:'off',clutchReject:'off',clutchPriority:'off',clutchRunsBefore:'off'}; snap.box.forEach(r=>{r.menu={clutchTriage:'off',clutchDismiss:'off'}}); for(const f of listeners.focus) await f(); await tick(); rowNode(dashboard,'stem','alpha').click({}); rowNode(dashboard,'stem','alpha').click({}); await tick(); for(const name of ['Confirm','Reject','Set priority','Set runs before','Triage','Dismiss']) assert(!find(dashboard,name));
 ticket=rowNode(dashboard,'stem','alpha'); ticket.dispatch('contextmenu'); for(const name of ['Confirm','Reject','P2','Runs before...','Diagnose Stem']) assert(!find(menu,name)); boxRow=rowNode(dashboard,'id','one'); boxRow.dispatch('contextmenu'); assert(!find(menu,'Triage')); assert(!find(menu,'Dismiss'));
 capabilities={}; app.onhostcontextchanged({}); assert(!find(dashboard,'Review Drafts'));
 fileResult=Object.assign(new Error('unsupported'),{code:-32601}); find(dashboard,'step').parent.click(); await tick(); assert(dashboard.textContent.includes('File opening is unavailable'));
 app.ontoolinput({arguments:{repo:'/chosen'}}); await tick(); assert(calls.some(x=>x.name==='clutch_app_snapshot' && x.arguments.repo==='/chosen')); app.ontoolinput({arguments:{repo:''}}); await tick(); assert(!('repo' in calls.filter(x=>x.name==='clutch_app_snapshot').at(-1).arguments));
 const bootRoot=new Node(); let failBoot=true; const bootApp={...app, callServerTool:async x=>{ if (failBoot && x.name==='clutch_app_snapshot') return {isError:true,structuredContent:{code:'invalid_repo',message:'repo is not a checkout containing tickets/'}}; return app.callServerTool(x); }};
 await context.ClutchDashboardApp.createDashboardApp({app:bootApp,root:bootRoot}); assert.equal(all(bootRoot,n=>n.className==='notice')[0].textContent,''); failBoot=false; bootApp.ontoolresult({structuredContent:{repo:'/repo'}}); await tick(); assert(all(bootRoot,n=>n.className==='repo-switcher')[0].hidden); assert.equal(all(bootRoot,n=>n.className==='notice')[0].textContent,'');
 const closedRoot=new Node(); const closedApp={...app,callServerTool:async x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='get'?{structuredContent:{open:{box:false},saved:['box']}}:app.callServerTool(x)}; await context.ClutchDashboardApp.createDashboardApp({app:closedApp,root:closedRoot}); assert.equal(all(closedRoot,n=>n.dataset.section==='box')[0].open,false);
 const savedRoot=new Node(); const savedApp={...app,callServerTool:async x=>x.name==='clutch_app_ui_state'&&x.arguments.action==='get'?{structuredContent:{order:['help','details','steps','tickets','box','stats','settings'],open:{details:false,box:true},saved:['details','box'],heights:{details:144},refreshSeconds:0,statsWindow:'30d',playAction:'serve'}}:app.callServerTool(x)}; await context.ClutchDashboardApp.createDashboardApp({app:savedApp,root:savedRoot}); const savedSections=savedRoot.children.filter(n=>n.dataset.section); assert.equal(savedSections[0].dataset.section,'help'); assert.equal(savedSections.find(n=>n.dataset.section==='details').open,false); assert.equal(savedSections.find(n=>n.dataset.section==='box').open,true); assert.equal(savedSections.find(n=>n.dataset.section==='details').children[1].style.height,'144px');
 const d2=new Node(); fileResult={isError:true}; await context.ClutchDashboardApp.createDashboardApp({app,root:d2}); find(d2,'step').parent.click(); await tick(); assert(d2.textContent.includes('File opening is unavailable'));
})().catch(e=>{console.error(e);process.exitCode=1});
