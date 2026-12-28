"use strict";
const $=id=>document.getElementById(id);
const el=(tag,cls="",value="")=>{const n=document.createElement(tag);if(cls)n.className=cls;if(value!==undefined&&value!==null)n.textContent=String(value);return n;};
const labels={requirements:"Requirements",impact:"Impact analysis",architecture:"Architecture",plan:"Engineering plan",approve_plan:"Plan approval",developer:"Developer proposal",approve_change:"Change approval",apply:"Apply candidate",build:"Gradle build",test:"Automated tests",security:"Policy checks",documentation:"Documentation",join:"Validation join",approve_release:"Release approval",finalize:"Release candidate",report:"Analysis report"};
const modeNames={analysis:"Requirement analysis",migration:"Database migration",expiry:"URL expiration",greenfield_feature:"URL validation"};
const s={token:null,presets:{},scenarios:{},runs:[],job:null,runId:null,detail:null,view:"create",tab:"workflow",reviewer:"",clarification:"",reviewed:false,gateKey:"",artifact:null,artifactRevision:null,artifactNode:null,artifactRequest:0,detailRequest:0,noticeTimer:null,lastJob:null,polling:false,actionPending:false,portfolio:null,signature:""};
const readyStatuses=new Set(["CREATED","READY","RUNNING"]);
function pretty(v){return String(v||"").replaceAll("_"," ").toLowerCase().replace(/\b[a-z]/g,c=>c.toUpperCase());}
function tone(v){return ["PASSED","SUCCEEDED","ANALYSIS_COMPLETE"].includes(v)?"good":["WAITING_APPROVAL","WAITING_CLARIFICATION"].includes(v)?"wait":["FAILED","REJECTED"].includes(v)?"bad":v==="RUNNING"?"live":"neutral";}
function pill(value,cls){return el("span","pill "+(cls||tone(value)),pretty(value));}
function seconds(v){return v===null||v===undefined?"—":Number(v).toFixed(v>=60?0:2)+" s";}
function busy(){return s.actionPending||s.job?.status==="RUNNING";}
function titleFor(r){return r.scenario==="ambiguous"?"Ambiguous requirement":modeNames[r.mode]||pretty(r.mode);}
function fmtTime(ts){if(!ts)return "—";return new Date(ts*1000).toLocaleString(undefined,{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit"});}
function btn(text,cls,fn){const b=el("button","button "+cls,text);b.type="button";b.onclick=fn;b.disabled=busy();return b;}
function notice(message,kind=""){const n=$("notice");n.textContent=message;n.className="notice "+kind;if(s.noticeTimer)clearTimeout(s.noticeTimer);if(kind!=="error")s.noticeTimer=setTimeout(()=>n.classList.add("hidden"),8000);}
async function api(path,body){
  const opts=body?{method:"POST",headers:{"Content-Type":"application/json","X-Dashboard-Token":s.token},body:JSON.stringify(body)}:{cache:"no-store"};
  const r=await fetch(path,opts);const data=await r.json();
  if(!r.ok)throw new Error(data.error||"Request failed");
  return data;
}
const url=(path,params={})=>path+"?"+new URLSearchParams(params);
async function action(body){
  if(busy())return;
  s.actionPending=true;renderBusy();
  try{
    s.job=await api("/api/action",body);
    notice("Workflow command started. You can monitor its progress here.");
    s.signature="";
  }catch(e){notice(e.message,"error");}
  finally{s.actionPending=false;renderBusy();}
  schedulePoll(100);
}
function renderBusy(){
  const i=$("job-indicator");
  i.replaceChildren(el("span","local-dot"),document.createTextNode(busy()?" Command running":" Ready"));
  i.classList.toggle("busy",busy());
  $("create-submit").disabled=busy();
  for(const button of document.querySelectorAll("#action-panel button[data-mutate]"))button.disabled=busy()||(button.dataset.review==="true"&&!s.reviewed);
}
function setView(view){
  s.view=view;
  for(const v of ["create","run","portfolio"])$(v+"-view").classList.toggle("hidden",v!==view);
  $("new-nav").classList.toggle("selected",view==="create");
  $("portfolio-nav").classList.toggle("selected",view==="portfolio");
  $("breadcrumb").textContent=view==="create"?"New workflow":view==="portfolio"?"Reliability portfolio":"Run detail";
  renderRuns();
  if(view==="portfolio")loadPortfolio();
}
function renderRuns(){
  $("run-count").textContent=s.runs.length;
  $("no-runs").classList.toggle("hidden",s.runs.length>0);
  const list=$("run-list");list.replaceChildren();
  for(const run of s.runs){
    const b=el("button","history-run"+(s.view==="run"&&s.runId===run.id?" active":""));
    const name=el("div","history-name");name.append(el("span","",titleFor(run)),el("span","history-status "+tone(run.status)));
    b.append(name,el("span","history-meta",run.provider+" · Rev "+run.revision+" · "+run.id.slice(0,8)),el("span","history-meta",pretty(run.status)));
    b.onclick=()=>selectRun(run.id);list.append(b);
  }
}
function changePreset(){
  const key=$("preset").value,p=s.presets[key],provider=$("provider").value;
  if(!p)return;
  $("preset-description").textContent=p.description;
  $("scenario-field").classList.toggle("hidden",key!=="analysis");
  const area=$("requirement");
  if(key==="analysis"){
    area.readOnly=provider==="fixture";
    if(provider==="fixture"){area.value=s.scenarios[$("scenario").value];$("scope-note").textContent="Fixture mode uses the selected scenario's deterministic requirement. No live model is involved.";}
    else{area.value=s.customDraft||"";$("scope-note").textContent="Enter your own requirement, or leave blank to use the selected scenario. Analysis mode never applies source code.";}
  }else{
    area.value=p.requirement;
    area.readOnly=true;
    $("scope-note").textContent="Predefined executable scope. The approval and policy checks restrict any proposed source changes.";
  }
  $("model").disabled=provider==="fixture";
}
function initForm(){
  for(const [key,p] of Object.entries(s.presets)){const o=el("option","",p.label);o.value=key;$("preset").append(o);}
  $("preset").value="analysis";
  $("preset").onchange=changePreset;$("provider").onchange=changePreset;$("scenario").onchange=changePreset;
  $("requirement").oninput=()=>{if($("preset").value==="analysis"&&$("provider").value==="ollama")s.customDraft=$("requirement").value;};
  changePreset();
  $("create-form").onsubmit=e=>{e.preventDefault();
    const preset=$("preset").value,provider=$("provider").value;
    action({action:"create",preset,provider,model:$("model").value||"qwen2.5-coder:3b",scenario:$("scenario").value,
            requirement:preset==="analysis"&&provider==="ollama"?$("requirement").value:""});
  };
}
async function selectRun(id){
  s.runId=id;s.detail=null;s.signature="";s.tab="workflow";s.artifact=null;s.artifactNode=null;s.artifactRevision=null;s.reviewed=false;s.gateKey="";
  setView("run");
  $("run-title").textContent="Loading workflow…";$("run-context").textContent="";$("run-stats").replaceChildren();$("workflow-graph").replaceChildren();$("action-panel").replaceChildren();$("activity-list").replaceChildren();
  setTab("workflow");
  await pullDetail();
}
async function pullDetail(){
  if(!s.runId||s.view!=="run")return;
  const id=s.runId,req=++s.detailRequest;
  try{
    const d=await api(url("/api/run",{id}));
    if(s.runId!==id||s.view!=="run"||req!==s.detailRequest)return;
    s.detail=d;
    const signature=JSON.stringify([d.revision,d.status,d.tasks.map(t=>[t.node,t.status,t.attempts,t.approval_digest,t.error]),d.events.length,busy()]);
    if(signature!==s.signature){
      s.signature=signature;renderRun();
    }else renderActivity();
  }catch(e){notice(e.message,"error");}
}
function stat(label,value,note="",valueClass=""){
  const c=el("div","stat");c.append(el("span","stat-label",label));
  if(value instanceof HTMLElement)c.append(value);else c.append(el("div","stat-value "+valueClass,value));
  if(note)c.append(el("small","",note));return c;
}
function renderRun(){
  const d=s.detail;if(!d)return;
  $("run-subtitle").textContent="Workflow · "+d.id;
  $("run-title").textContent=titleFor(d);
  $("run-context").textContent=(d.provider==="ollama"?"Live local model · "+d.model:"Fixture · simulated model output")+"  ·  Revision "+d.revision+"  ·  "+pretty(d.mode);
  const passed=d.tasks.filter(t=>t.status==="PASSED").length;
  const tests=d.evidence?.test_totals;
  $("run-stats").replaceChildren(stat("Workflow status",pill(d.status),"Revision "+d.revision),
    stat("Stages passed",passed+" / "+d.tasks.length,"Required dependency stages"),
    stat("Java tests",tests?(tests.tests-tests.failures-tests.errors-tests.skipped)+" / "+tests.tests:"—",tests?"Observed JUnit results":"Not executed","good"),
    stat("Retries / rollback",d.metrics.retry_count+" / "+d.metrics.rollback_count,"Recorded workflow events"));
  $("stage-count").textContent=passed+" of "+d.tasks.length+" passed";
  renderGraph();renderAction();renderActivity();
  if(s.tab==="metrics")renderMetrics();
  if(s.tab==="audit")renderAudit();
  if(s.tab==="artifacts")fillArtifactSelectors();
}
function taskCard(t){
  const b=el("button","task "+tone(t.status)+(t.node.startsWith("approve_")?" gate":""));
  b.type="button";
  const icon=t.status==="PASSED"?"✓":t.status==="FAILED"?"!":t.status==="RUNNING"?"↻":t.status==="WAITING_APPROVAL"?"◇":t.node.startsWith("approve_")?"◇":"·";
  const body=el("span","task-text");body.append(el("span","task-name",labels[t.node]||pretty(t.node)),el("span","task-detail",pretty(t.status)+(t.attempts?" · "+t.attempts+"×":"")));
  b.append(el("span","task-icon",icon),body);
  b.title=t.depends_on.length?"Depends on "+t.depends_on.map(x=>labels[x]||x).join(", "):"Entry stage";
  b.onclick=()=>openArtifact(t.node);return b;
}
function renderGraph(){
  const d=s.detail,graph=$("workflow-graph");graph.replaceChildren();
  const by=new Map(d.tasks.map(t=>[t.node,t]));
  const rows=[["requirements"],["impact"],["architecture"],["plan"],["approve_plan"],["developer"],["approve_change"],["apply"],["build"],["test","security","documentation"],["join"],["approve_release"],["finalize"],["report"]].map(row=>row.filter(n=>by.has(n))).filter(row=>row.length);
  rows.forEach((row,i)=>{if(i)graph.append(el("div","graph-connector"+(row.length>1||rows[i-1].length>1?" branch":"")));const r=el("div","graph-row"+(row.length===1?" single":""));row.forEach(n=>r.append(taskCard(by.get(n))));graph.append(r);});
}
function reviewerField(container){
  const label=el("label","","Reviewer");label.htmlFor="reviewer";
  const input=el("input");input.id="reviewer";input.placeholder="Your name";input.maxLength=100;input.value=s.reviewer;input.oninput=()=>s.reviewer=input.value;container.append(label,input);return input;
}
function mutation(text,cls,fn,review=false){
  const b=btn(text,cls,fn);b.dataset.mutate="true";if(review){b.dataset.review="true";b.disabled=busy()||!s.reviewed;}return b;
}
function renderAction(){
  const d=s.detail,box=$("action-panel");box.replaceChildren();
  const currentGate=d.tasks.find(t=>t.status==="WAITING_APPROVAL");
  const gateKey=d.id+":"+d.revision+":"+(currentGate?.approval_digest||d.status);
  if(s.gateKey!==gateKey){s.gateKey=gateKey;s.reviewed=false;s.clarification="";}
  box.append(pill(d.status));
  const base={run_id:d.id,revision:d.revision};
  if(d.status==="WAITING_APPROVAL"&&currentGate){
    const mapping={approve_plan:"plan",approve_change:"developer",approve_release:"join"};
    box.append(el("h2","",labels[currentGate.node]),el("p","","Review the current revision's artifacts. Approval is tied to the exact digest; it does not automatically advance execution."));
    const links=el("div","approval-buttons");
    links.append(btn("Review "+(labels[mapping[currentGate.node]]||"artifact"),"outline small",()=>openArtifact(mapping[currentGate.node])));
    if(currentGate.node==="approve_release")links.append(btn("Review test evidence","outline small",()=>openArtifact("test")));
    box.append(links);
    reviewerField(box);
    const check=el("label","approval-check");const cb=el("input");cb.type="checkbox";cb.checked=s.reviewed;
    cb.onchange=()=>{s.reviewed=cb.checked;renderBusy();};
    check.append(cb,el("span","","I reviewed the artifact and accept responsibility for this decision."));box.append(check);
    const controls=el("div","approval-buttons");
    for(const decision of ["approve","reject"]){
      controls.append(mutation(decision==="approve"?"Approve gate":"Reject & stop",decision==="approve"?"primary":"danger",()=>{
        if(!s.reviewer.trim()){notice("Enter the reviewer's name.","error");return;}
        if(decision==="reject"&&!window.confirm("Reject this gate? Applied changes may be rolled back by the workflow."))return;
        action({action:"decision",...base,gate:currentGate.node,digest:currentGate.approval_digest,actor:s.reviewer,reviewed:s.reviewed,decision});
      },true));
    }
    box.append(controls,el("div","digest",currentGate.approval_digest));
  }else if(d.status==="WAITING_CLARIFICATION"){
    box.append(el("h2","","Human clarification needed"),el("p","","The requirements agent detected ambiguity. Answer the questions before creating a new revision."));
    const questions=el("ul","questions");(d.requirements?.questions||[]).forEach(q=>questions.append(el("li","",q)));box.append(questions);reviewerField(box);
    const l=el("label","","Clarification");l.htmlFor="clarification";const area=el("textarea");area.id="clarification";area.rows=4;area.maxLength=8000;area.value=s.clarification;area.oninput=()=>s.clarification=area.value;
    box.append(l,area);
    if(d.clarification_fixed)box.append(btn("Use supported scoped clarification","outline small",()=>{area.value=s.fixedClarification;s.clarification=area.value;}));
    box.append(mutation("Create new revision","primary block",()=>action({action:"revise",...base,actor:s.reviewer,clarification:s.clarification})));
  }else if(readyStatuses.has(d.status)){
    box.append(el("h2","",d.status==="RUNNING"?"Execution in progress":d.status==="CREATED"?"Ready to start":"Next stages ready"),
      el("p","",d.status==="RUNNING"?"Tasks are being recorded in persistent state. If a previous process was interrupted, advance will ask the engine to reconcile safely.":"Advance until the next approval, clarification or terminal state."));
    box.append(mutation(d.status==="CREATED"?"Start workflow":"Advance workflow","primary block",()=>action({action:"advance",...base})));
  }else{
    const successful=["SUCCEEDED","ANALYSIS_COMPLETE"].includes(d.status);
    box.append(el("h2","",successful?"Review complete":d.status==="REJECTED"?"Release rejected":"Workflow safely stopped"),
      el("p","",successful?(d.mode==="analysis"?"Reviewable engineering plan. No source was applied.":"A local validated candidate is available. No merge, push or deployment was performed."): "Inspect the audit trail and recorded metrics before taking further action."));
    if(d.fallback_eligible){reviewerField(box);box.append(mutation("Create explicit fixture fallback","outline block",()=>action({action:"fallback",...base,actor:s.reviewer}))); }
    box.append(btn("Inspect audit trail","outline block",()=>setTab("audit")));
    box.append(btn("Export evidence","outline block",downloadEvidence));
  }
  renderBusy();
}
function renderActivity(){
  const box=$("activity-list");box.replaceChildren();
  const events=s.detail?.events||[];
  const progress=s.job?.status==="RUNNING"&&s.job.run_id===s.runId?s.job.progress:[];
  if(progress?.length){for(const line of progress.slice(-5).reverse()){const n=el("div","event-mini");n.append(el("span","mini-dot"),el("span","",line));box.append(n);}return;}
  for(const e of events.slice(-6).reverse()){
    const row=el("div","event-mini"),body=el("div");
    body.append(el("strong","",pretty(e.event)+(e.node?" · "+(labels[e.node]||pretty(e.node)):"")),el("time","",fmtTime(e.ts)));
    row.append(el("span","mini-dot"),body);box.append(row);
  }
  if(!events.length)box.append(el("p","empty-body","No activity recorded."));
}
function setTab(tab){
  s.tab=tab;
  document.querySelectorAll(".tab").forEach(x=>x.classList.toggle("active",x.dataset.tab===tab));
  for(const i of ["workflow","artifacts","audit","metrics"])$("tab-"+i).classList.toggle("hidden",i!==tab);
  if(!s.detail)return;
  if(tab==="artifacts"){fillArtifactSelectors();loadArtifact();}
  if(tab==="audit")renderAudit();
  if(tab==="metrics")renderMetrics();
}
function openArtifact(node){s.artifactNode=node;s.artifactRevision=s.detail.revision;setTab("artifacts");}
function fillArtifactSelectors(){
  const d=s.detail,rev=$("artifact-revision"),node=$("artifact-node");
  const requested=s.artifactRevision||d.revision;rev.replaceChildren();
  for(const r of d.revisions){const o=el("option","","Revision "+r);o.value=r;rev.append(o);}
  rev.value=requested;node.replaceChildren();
  for(const t of d.tasks){const o=el("option","",labels[t.node]||pretty(t.node));o.value=t.node;node.append(o);}
  node.value=s.artifactNode||"requirements";
  rev.onchange=()=>{s.artifactRevision=Number(rev.value);loadArtifact();};
  node.onchange=()=>{s.artifactNode=node.value;loadArtifact();};
}
async function loadArtifact(){
  const req=++s.artifactRequest,run=s.runId,revision=Number($("artifact-revision").value),node=$("artifact-node").value;
  $("artifact-body").replaceChildren(el("p","empty-body","Loading artifact…"));
  try{
    const a=await api(url("/api/artifact",{id:run,node,revision}));
    if(req!==s.artifactRequest||run!==s.runId)return;
    s.artifact=a;renderArtifact(a);
  }catch(e){$("artifact-body").replaceChildren(el("p","notice error",e.message));}
}
function renderArtifact(a){
  const box=$("artifact-body");box.replaceChildren(pill(a.status));
  if(a.error)box.append(el("p","notice error",a.error));
  if(a.output===null){box.append(el("p","empty-body","No output recorded for this stage yet."));return;}
  const o=a.output;
  if(o.summary)box.append(el("p","footer-note",o.summary));
  if(Array.isArray(o.changes)){
    for(const change of o.changes){
      const c=el("div","artifact-card"),head=el("div","file-head");
      head.append(el("strong","",change.path),pill(o.origins?.[change.path]||"proposal","neutral"));
      c.append(head,el("p","",change.operation+" · "+change.rationale),el("pre","artifact-code",change.content));box.append(c);
    }
    const raw=el("details");raw.append(el("summary","","Full proposal JSON"),el("pre","json",JSON.stringify(a,null,2)));box.append(raw);
  }else{
    box.append(el("pre","json",JSON.stringify(a,null,2)));
  }
}
function renderAudit(){
  const events=s.detail.events.slice().reverse(),box=$("audit-body");
  box.replaceChildren();
  const table=el("table"),head=el("thead"),tr=el("tr");["Time","Revision","Event","Stage","Detail"].forEach(x=>tr.append(el("th","",x)));head.append(tr);table.append(head);
  const tb=el("tbody");
  for(const e of events){const r=el("tr");[fmtTime(e.ts),e.revision,pretty(e.event),labels[e.node]||e.node||"—"].forEach(x=>r.append(el("td","",x)));const d=el("td"),details=el("details");details.append(el("summary","","Inspect"),el("pre","",JSON.stringify(e.detail,null,2)));d.append(details);r.append(d);tb.append(r);}
  table.append(tb);box.append(table);
}
function renderMetrics(){
  const d=s.detail,box=$("metrics-body");box.replaceChildren();
  const content=el("div","metrics-pad");content.append(el("h2","","Observed task durations"),el("p","footer-note","Elapsed time includes human review and waiting. Parallel task durations can overlap."));
  const values=Object.entries(d.metrics.task_durations_seconds||{}),max=Math.max(1,...values.map(([,v])=>v));
  const metrics=el("div","stats-grid");metrics.append(stat("Elapsed",seconds(d.metrics.elapsed_seconds)),stat("Retries",d.metrics.retry_count),stat("Rollbacks",d.metrics.rollback_count),stat("Revisions",d.metrics.revisions));content.append(metrics);
  for(const [n,v] of values){const r=el("div","metric-row"),p=el("progress");p.max=max;p.value=v;r.append(el("span","",labels[n]||pretty(n)),p,el("strong","",seconds(v)));content.append(r);}
  if(!values.length)content.append(el("p","empty-body","No task duration measurements yet."));
  const test=d.evidence?.test_totals;
  if(test){content.append(el("h3","","Test totals"),el("pre","json",JSON.stringify(test,null,2)));}
  box.append(content);
}
async function loadPortfolio(){
  try{s.portfolio=await api("/api/portfolio");if(s.view!=="portfolio")return;renderPortfolio();}catch(e){notice(e.message,"error");}
}
function renderPortfolio(){
  const box=$("portfolio-body"),groups=s.portfolio?.groups||[];box.replaceChildren();
  if(!groups.length){box.append(el("p","empty-body","Run a workflow to collect reliability metrics."));return;}
  const table=el("table"),head=el("thead"),tr=el("tr");["Provider / scope","Runs","Terminal","Success rate","Retries","Rollbacks","Restore MTTR","Mean elapsed"].forEach(x=>tr.append(el("th","",x)));head.append(tr);table.append(head);
  const tb=el("tbody");
  for(const g of groups){const row=el("tr");const first=el("td");first.append(el("strong","",g.provider),el("div","field-hint",pretty(g.mode)));row.append(first);
    [g.runs,g.terminal_runs,g.success_rate===null?"—":(g.success_rate*100).toFixed(1)+"%",g.retry_count,g.rollback_count,seconds(g.mttr_source_restore_seconds),seconds(g.mean_terminal_elapsed_seconds)].forEach(x=>row.append(el("td","",x)));tb.append(row);}
  table.append(tb);box.append(table);
}
function download(data,name){
  const blob=new Blob([JSON.stringify(data,null,2)+"\n"],{type:"application/json"});
  const link=el("a");link.href=URL.createObjectURL(blob);link.download=name;document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
async function downloadEvidence(){if(!s.runId)return;try{download(await api(url("/api/evidence",{id:s.runId})),"run-"+s.runId+".json");}catch(e){notice(e.message,"error");}}
let timer=null;
function schedulePoll(ms=1800){clearTimeout(timer);timer=setTimeout(poll,ms);}
async function poll(){
  if(s.polling){schedulePoll();return;}
  s.polling=true;
  try{
    const [runs,job]=await Promise.all([api("/api/runs"),api("/api/job")]);
    const newJob=job&&job.status!=="RUNNING"&&s.lastJob!==job.id;
    if(JSON.stringify(runs)!==JSON.stringify(s.runs)){s.runs=runs;renderRuns();}
    s.job=job;
    if(newJob){
      s.lastJob=job.id;
      if(job.status==="ERROR")notice(job.error,"error");
      else{
        notice("Command completed · "+pretty(job.result?.status||"DONE"),job.result?.status==="FAILED"?"error":"success");
        if(["create","fallback"].includes(job.action)&&job.run_id&&s.runId!==job.run_id)await selectRun(job.run_id);
      }
    }
    renderBusy();
    if(s.view==="run")await pullDetail();
  }catch(e){notice(e.message,"error");}
  finally{s.polling=false;schedulePoll(busy()?1200:3500);}
}
async function init(){
  try{
    const boot=await api("/api/bootstrap");s.token=boot.csrf;s.presets=boot.presets;s.scenarios=boot.scenarios;s.fixedClarification=boot.fixed_clarification;
    initForm();s.runs=await api("/api/runs");s.job=await api("/api/job");s.lastJob=s.job?.status!=="RUNNING"?s.job?.id:null;
    renderRuns();renderBusy();schedulePoll();
  }catch(e){notice(e.message,"error");}
}
$("new-nav").onclick=()=>setView("create");$("portfolio-nav").onclick=()=>setView("portfolio");
$("refresh").onclick=()=>{if(s.view==="portfolio")loadPortfolio();schedulePoll(1);};
$("download-evidence").onclick=downloadEvidence;
$("download-portfolio").onclick=async()=>{try{download(await api("/api/portfolio"),"portfolio.json");}catch(e){notice(e.message,"error");}};
$("artifact-copy").onclick=async()=>{if(!s.artifact)return;try{await navigator.clipboard.writeText(JSON.stringify(s.artifact,null,2));notice("Artifact copied.","success");}catch(e){notice("Clipboard unavailable. Select and copy the visible JSON.","error");}};
document.querySelectorAll(".tab").forEach(b=>b.onclick=()=>setTab(b.dataset.tab));
init();
