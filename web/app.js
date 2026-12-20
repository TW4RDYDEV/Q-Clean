'use strict';
const $ = id => document.getElementById(id);
const svg = name => `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const busyStages = new Set(["scanning","cleaning","stopping","starting"]);
let categories = [], selected = new Set(), rows = new Map(), stage = "boot", report = null;
let activity = [], pollTimer = null, booted = false, pendingInvalidate = Promise.resolve(), toastTimer;
let lastMetric = "", lastActivity = "", lastRowsKey = "", lastFocus = null, closeAfterStop = false;
let themePreference = "system", systemDrive = "", awaitingCleanupResult = false;
const systemDark = matchMedia("(prefers-color-scheme: dark)");
const api = () => window.pywebview?.api;
const isBusy = () => busyStages.has(stage);
const number = n => Number(n || 0).toLocaleString("en-US");
const statusLabels = {boot:"Connecting",idle:"Ready to scan",starting:"Preparing",scanning:"Scan in progress",scanned:"Scan complete",scan_cancelled:"Scan cancelled",cleaning:"Cleanup in progress",cleaned:"Cleanup complete",clean_cancelled:"Cleanup stopped",stopping:"Stopping safely",error:"Operation stopped"};
const format = (n=0) => {
  let value = Number(n) || 0, i=0;
  const units = ["B","KiB","MiB","GiB","TiB"];
  while(Math.abs(value)>=1024 && i<units.length-1){value/=1024;i++;}
  const digits = i === 0 ? 0 : Math.abs(value)>=100 ? 1 : 2;
  return {value:value.toLocaleString("en-US",{maximumFractionDigits:digits}),unit:units[i]};
};
const size = n => {const f=format(n);return f.value+" "+f.unit;};

function renderDisk(disk) {
  if (!disk) return;
  systemDrive = disk.drive || "";
  $("drive-name").textContent = disk.drive ? "System drive · "+disk.drive.replace("\\","") : "System drive";
  $("drive-free").textContent = disk.total ? size(disk.free)+" free" : "Unavailable";
  $("drive-total").textContent = disk.total ? size(disk.total)+" total" : "";
  const percent = disk.total ? Math.round(disk.used/disk.total*100) : 0;
  $("drive-capacity").textContent = disk.total ? percent+"% used" : "—";
  $("drive-fill").style.width = Math.max(0, Math.min(100, percent))+"%";
}

function signedSize(value){return value==null?"Unavailable":(value>0?"+":value<0?"−":"")+size(Math.abs(value));}
function renderComparison(){
  const isResult = ["cleaned","clean_cancelled"].includes(stage);
  const pair = isResult && report?.driveSpace?.find(d=>d.drive===systemDrive);
  $("space-comparison").hidden=!pair;
  if(pair){
    $("space-before").textContent=pair.before==null?"Unavailable":size(pair.before);
    $("space-after").textContent=pair.after==null?"Unavailable":size(pair.after);
  }
}
function applyTheme(value){
  themePreference=["system","light","dark"].includes(value)?value:"system";
  document.documentElement.dataset.theme=themePreference==="system"?(systemDark.matches?"dark":"light"):themePreference;
  $("theme-select").value=themePreference;
}
systemDark.addEventListener("change",()=>{if(themePreference==="system")applyTheme("system")});
function makeRows(){
  $("category-list").replaceChildren();
  rows.clear();lastRowsKey="";
  for(const c of categories){
    const button=document.createElement("button");
    button.type="button"; button.className="category-row";
    button.setAttribute("role","checkbox");button.setAttribute("aria-checked","false");
    button.setAttribute("aria-label",c.title);
    button.innerHTML=`<span class="toggle">${svg("check")}</span>
      <span class="category-copy"><span class="category-title"></span><span class="category-description"></span></span>
      <span class="category-state"></span><span class="category-meta"></span>`;
    button.querySelector(".category-title").textContent=c.title;
    button.querySelector(".category-description").textContent=c.detail;
    button.classList.toggle("unavailable", !c.enabled);
    button.addEventListener("click",()=>{if(isBusy() || !c.enabled)return;
      if(selected.has(c.key)) selected.delete(c.key); else selected.add(c.key);
      invalidate(); render();
    });
    $("category-list").append(button);rows.set(c.key,button);
  }
}

function invalidate(){
  if(isBusy()) return;
  stage="idle";report=null;lastMetric="";
  if(api()) pendingInvalidate=pendingInvalidate.catch(()=>null).then(()=>api().invalidate()).catch(()=>null);
}

function renderRows(){
  // Progress polls do not re-render an unchanged selection or rebuild result text.
  const key=stage+"|"+[...selected].sort().join(",")+"|"+categories.length;
  if(key===lastRowsKey)return;
  lastRowsKey=key;
  for(const c of categories){
    const row=rows.get(c.key); if(!row)continue;
    const checked=selected.has(c.key);
    row.setAttribute("aria-checked",String(checked));
    row.disabled = isBusy() || !c.enabled;
    row.classList.toggle("busy",isBusy());
    const meta=row.querySelector(".category-meta");
    const status=row.querySelector(".category-state");
    const data=report?.categories?.[c.key];
    let label=!c.enabled?"Admin required":!checked?"Not selected":c.key==="recycle"?"Permanent deletion":c.key==="browser"?"Closed browsers only":"Ready";
    let value="—", tone="";
    row.title=c.detail;
    if(data && ["scanned","scan_cancelled"].includes(stage)){
      value=size(data.bytes);
      const notes=data.notes||[];
      const running=notes.find(n=>n.toLowerCase().includes("running browsers skipped"));
      const other=notes.find(n=>n.toLowerCase().includes("unavailable")||n.toLowerCase().includes("inaccessible")||n.toLowerCase().includes("required"));
      if(running){label="Browser running";tone="warn";}
      else if(other){label="Partially unavailable";tone="warn";}
      else {const count=c.key==="recycle"?data.binItems:data.files;label=count?number(count)+(c.key==="recycle"?" items":" files"):"Nothing to remove";}
      row.title=[c.detail,...notes].join("\n");
    } else if(data && ["cleaned","clean_cancelled"].includes(stage)){
      value=size(data.bytes);
      label=number(data.deleted)+" removed"+(data.skipped?" · "+number(data.skipped)+" skipped":"");
      tone=data.skipped?"warn":"done";
      row.title=Object.entries(data.reasons || {}).map(([r,n])=>n+" "+r).join("\n");
    } else if(c.key==="recycle" && ["cleaned","clean_cancelled"].includes(stage)&&report?.bins?.length){
      label="See results";tone="";
    }
    status.textContent=label;
    status.className="category-state"+(tone?" "+tone:"");
    meta.textContent=value;
    meta.classList.toggle("empty",value==="—");
  }
  $("selected-count").textContent=selected.size+" of "+categories.length+" selected";
}

function setMetric(amount, label, description, files, binItems, fileLabel="Eligible files", binLabel="Recycle Bin items"){
  const key=[amount,label,description,files,binItems].join("|");
  if(key!==lastMetric){
    lastMetric=key;
    const f=amount===null?{value:"—",unit:""}:format(amount);
    $("amount").textContent=f.value;$("unit").textContent=f.unit;
    $("metric-label").textContent=label;$("metric-description").textContent=description;
    $("file-count").textContent=files===null?"—":number(files);
    $("bin-count").textContent=binItems===null?"—":number(binItems);
    if(amount!==null && !reducedMotion.matches){
      $("amount").animate([{opacity:.3,transform:"translateY(5px)"},{opacity:1,transform:"translateY(0)"}],{duration:260,easing:"cubic-bezier(.2,.8,.2,1)"});
    }
  }
  $("file-label").textContent=fileLabel;$("bin-label").textContent=binLabel;
}

function renderActivity(){
  const key=activity.map(a=>a.id).join(","); if(key===lastActivity)return;lastActivity=key;
  const panel=$("activity-list");panel.replaceChildren();
  const entries=activity.length?activity.slice(-8).reverse():[{message:"Ready for your first scan.",level:"info"}];
  for(const a of entries){
    const row=document.createElement("div");row.className="activity-item"+(a.level==="warning"?" warning":a.level==="success"?" success":"");
    const dot=document.createElement("span");dot.className="activity-dot";
    const label=document.createElement("span");label.textContent=a.message;
    row.append(dot,label);panel.append(row);
  }
}

function render(progress={label:statusLabels[stage]||"Ready",done:0,total:1}){
  renderRows();
  const busy=isBusy(), hasPlan=stage==="scanned" && report?.token && (report.files>0||report.binItems>0);
  $("defaults").disabled=busy||stage==="boot";$("clear").disabled=busy||!selected.size||stage==="boot";
  $("scan-button").disabled=busy||!selected.size||stage==="boot";
  $("clean-button").disabled=busy||!hasPlan;
  $("cancel-button").hidden=!busy;$("cancel-button").disabled=["stopping","starting"].includes(stage);
  document.body.classList.toggle("ready-to-clean",Boolean(hasPlan));
  $("active-progress").hidden=!busy;
  $("storage").disabled=busy||stage==="boot";
  const summary=$("summary-status");
  if($("status-text").textContent!==(statusLabels[stage]||"Ready")) $("status-text").textContent=statusLabels[stage]||"Ready";
  summary.classList.toggle("warning",["error","scan_cancelled","clean_cancelled","stopping"].includes(stage));
  summary.classList.toggle("success",["scanned","cleaned"].includes(stage));
  $("theme-select").disabled=stage==="boot";
  const percent=busy?Math.round(100*progress.done/Math.max(progress.total,1)):(["scanned","cleaned"].includes(stage)?100:0);
  $("progress-label").textContent=progress.label || "Working...";
  $("progress-percent").textContent=Math.max(0,Math.min(100,percent))+"%";
  $("progress-fill").style.width=Math.max(0,Math.min(100,percent))+"%";
  $("footer-status").hidden=busy;
  $("footer-status").textContent=stage==="error"?"Operation stopped — see activity":stage==="scanned"?"Review estimates before deleting permanently":stage==="cleaned"?"Scan again to continue":"Choose categories to scan";
  if(["scanned","scan_cancelled"].includes(stage)&&report){
    setMetric(report.total,"Recoverable storage",report.cancelled?"Partial estimate — scan again":"Estimated logical data",report.files,report.binItems);
  } else if(["cleaned","clean_cancelled"].includes(stage)&&report){
    const pairs=(report.driveSpace||[]).filter(d=>d.delta!=null);
    const delta=pairs.length?pairs.reduce((sum,d)=>sum+d.delta,0):null;
    const partial=pairs.length!==(report.driveSpace||[]).length;
    const description=delta==null?"Drive-space change unavailable":signedSize(delta)+" observed free-space change"+(partial?" (partial)":"");
    setMetric(report.removed,"File data removed · excl. Bin",description,report.deleted,report.skipped,"Files deleted","Files skipped");
  } else {
    setMetric(null,"Recoverable storage",busy?(stage==="cleaning"?"Removing reviewed files":"Inspecting selected categories…"):"Scan selected categories to estimate",null,null);
  }
  renderComparison();
  renderActivity();
}

function toast(message){
  const t=$("toast");t.textContent=message;t.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>t.hidden=true,3900);
}

async function call(method,...args){
  if(!api()) throw new Error("Desktop connection not ready");
  return api()[method](...args);
}

async function poll(){
  try{
    const data=await call("status");
    stage=data.stage;report=data.report;activity=data.activity||[];
    if(report?.disk)renderDisk(report.disk);
    render(data.progress);
    if(isBusy())pollTimer=setTimeout(poll,250);
    else if(closeAfterStop){closeAfterStop=false;awaitingCleanupResult=false;await call("close");}
    else if(awaitingCleanupResult){
      awaitingCleanupResult=false;
      if(["cleaned","clean_cancelled"].includes(stage)&&report)cleanupSummary(report);
      else if(stage==="error")cleanupInterrupted(report?.message);
    }
  }catch(error){
    stage="error";report=null;toast("Connection lost: "+error.message);render();
    if(awaitingCleanupResult){awaitingCleanupResult=false;cleanupInterrupted("Connection lost; the final cleanup result is unavailable.");}
  }
}

async function startScan(){
  if(isBusy()||!selected.size)return;
  stage="starting";report=null;render({label:"Preparing scan",done:0,total:1});
  try{
    await pendingInvalidate;
    const res=await call("scan",[...selected]);
    if(!res.ok)throw new Error(res.error);
    clearTimeout(pollTimer);await poll();
  }catch(error){stage="error";render();toast(error.message);}
}

function modalBackground(inert){
  for(const node of document.querySelectorAll(".titlebar,.main-scroll,.command-dock")) node.inert=inert;
}
function openDialog(content,wide=false){
  if($("dialog-overlay").hidden)lastFocus=document.activeElement;
  $("dialog-content").replaceChildren(content);
  $("dialog-overlay").querySelector(".dialog").classList.toggle("wide",wide);
  const heading=content.querySelector("h2");if(heading)heading.id="dialog-title";
  $("dialog-overlay").hidden=false;modalBackground(true);
  const first=content.querySelector("input:not(:disabled),button:not(:disabled),select:not(:disabled)");
  (first||$("dialog-close")).focus();
}
function closeDialog(){
  $("dialog-overlay").hidden=true;$("dialog-content").replaceChildren();
  modalBackground(false);
  if(lastFocus?.isConnected&&!lastFocus.disabled)lastFocus.focus();
  else $("scan-button").focus();
  lastFocus=null;
}
function elem(tag,cls,textValue){
  const e=document.createElement(tag);if(cls)e.className=cls;
  if(textValue!==undefined)e.textContent=textValue;return e;
}

function confirmation(){
  if($("clean-button").disabled||!report?.token)return;
  const token=report.token, snapshot=report;
  const content=elem("div");
  content.append(elem("h2","","Confirm permanent cleanup"));
  content.append(elem("p","","Eligible reviewed files will be permanently deleted. Close applications and save your work before proceeding."));
  if(snapshot.binItems)content.append(elem("p","","Warning: selected Recycle Bin items will also be permanently removed."));
  const summary=elem("div","dialog-summary");
  for(const [label,value] of [["Estimated data",size(snapshot.total)],["Reviewed files",number(snapshot.files)],["Recycle Bin items",number(snapshot.binItems)]]){
    const group=elem("div","",label);group.append(elem("b","",value));summary.append(group);
  }
  content.append(summary);
  const review=elem("button","review-trigger");
  review.type="button";
  review.append(elem("span","","Review files"),elem("span","review-trigger-count",number(snapshot.files)+" files"+(snapshot.binItems?" · "+number(snapshot.binItems)+" Bin items":"")+"  →"));
  review.addEventListener("click",()=>reviewDialog(snapshot));
  content.append(review);
  const label=elem("label","confirm-label","Type CLEAN to proceed");label.htmlFor="confirm-value";
  const input=elem("input","confirm-input");input.id="confirm-value";input.autocomplete="off";input.spellcheck=false;input.placeholder="CLEAN";
  const actions=elem("div","dialog-actions");
  const cancel=elem("button","dialog-btn","Cancel");cancel.type="button";cancel.addEventListener("click",closeDialog);
  const confirm=elem("button","dialog-btn danger","Permanently clean");confirm.type="button";confirm.disabled=true;
  input.addEventListener("input",()=>confirm.disabled=input.value!=="CLEAN");
  input.addEventListener("keydown",e=>{if(e.key==="Enter"&&!confirm.disabled)confirm.click()});
  confirm.addEventListener("click",async()=>{
    const answer=input.value;closeDialog();stage="starting";render({label:"Preparing cleanup",done:0,total:1});
    try{
      const res=await call("clean",token,snapshot.selected,answer);
      if(!res.ok)throw new Error(res.error);
      awaitingCleanupResult=true;clearTimeout(pollTimer);await poll();
    }catch(error){stage="error";report=null;render();toast(error.message);}
  });
  actions.append(cancel,confirm);content.append(label,input,actions);openDialog(content);input.focus();
}

function reviewDialog(snapshot){
  const content=elem("div","review-dialog");
  content.append(elem("h2","","Review files before cleanup"));
  content.append(elem("p","","The exact regular-file candidates from your scan. Files that change, become inaccessible or fail safety checks will be skipped."));
  const filters=elem("form","review-filters");
  const query=elem("input","review-input");query.type="search";query.placeholder="Search file or path";query.maxLength=200;query.setAttribute("aria-label","Search reviewed files");
  const category=elem("select","review-select");category.setAttribute("aria-label","Filter category");
  const all=elem("option","","All file categories");all.value="all";category.append(all);
  for(const cat of categories){
    if(cat.key==="recycle"||!snapshot.selected.includes(cat.key))continue;
    const option=elem("option","",cat.title);option.value=cat.key;category.append(option);
  }
  const search=elem("button","dialog-btn","Search");search.type="submit";
  filters.append(query,category,search);content.append(filters);
  const info=elem("div","review-info","Loading reviewed files…");info.setAttribute("aria-live","polite");
  const list=elem("div","review-list");list.setAttribute("role","list");list.setAttribute("aria-label","Reviewed regular files");
  const pageNav=elem("div","review-pagination");
  const prev=elem("button","dialog-btn","Previous");prev.type="button";prev.disabled=true;
  const counter=elem("span","","—");
  const next=elem("button","dialog-btn","Next");next.type="button";next.disabled=true;
  pageNav.append(prev,counter,next);content.append(info,list,pageNav);
  const binPanel=elem("div","review-bins");binPanel.hidden=!snapshot.selected.includes("recycle");content.append(binPanel);
  const actions=elem("div","dialog-actions");
  const back=elem("button","dialog-btn danger","Back to confirmation");back.type="button";back.addEventListener("click",confirmation);
  actions.append(back);content.append(actions);
  let page=1, request=0;
  async function load(wanted){
    const seq=++request;prev.disabled=next.disabled=true;
    info.textContent="Loading reviewed files…";list.replaceChildren();counter.textContent="—";
    try{
      const data=await call("review_files",snapshot.token,wanted,category.value,query.value);
      if(!content.isConnected||seq!==request)return;
      if(!data.ok)throw new Error(data.error);
      page=data.page;
      const pages=Math.max(1,Math.ceil(data.total/data.pageSize));
      info.textContent=number(data.total)+" matching / "+number(data.allFiles)+" reviewed regular files";
      counter.textContent="Page "+number(page)+" of "+number(pages);prev.disabled=page<=1;next.disabled=page>=pages;
      if(!data.items.length)list.append(elem("div","review-empty","No matching regular files."));
      for(const item of data.items){
        const row=elem("div","review-file");row.setAttribute("role","listitem");
        const path=elem("span","review-path",item.path);path.title=item.path;
        const detail=elem("span","review-file-detail",(categories.find(c=>c.key===item.category)?.title||item.category)+" · "+size(item.bytes));
        row.append(path,detail);list.append(row);
      }
      list.scrollTop=0;
      if(!binPanel.hidden){
        const heading=elem("strong","","Recycle Bin — separate Windows operation");
        const note=elem("p","","Windows supplies the reviewed item count and size per drive, not individual file names. Open the Recycle Bin to inspect its current contents. Do not modify it during review; if it changes, scan again.");
        const entries=elem("div","bin-review-rows");
        if(!data.bins.length)entries.append(elem("span","","No readable fixed-drive bins"));
        for(const bin of data.bins){
          entries.append(elem("div","bin-review-row",bin.drive+" · "+(bin.error?"Unavailable: "+bin.error:number(bin.items)+" items · "+size(bin.bytes))));
        }
        const open=elem("button","dialog-btn","Open Recycle Bin");open.type="button";
        open.addEventListener("click",async()=>{try{const res=await call("open_recycle_bin",snapshot.token);if(!res.ok)toast(res.error)}catch(error){toast(error.message)}});
        binPanel.replaceChildren(heading,note,entries,open);
      }
    }catch(error){
      if(!content.isConnected||seq!==request)return;
      list.replaceChildren(elem("div","review-empty",error.message));info.textContent="Review unavailable";binPanel.hidden=true;
    }
  }
  filters.addEventListener("submit",event=>{event.preventDefault();load(1)});
  category.addEventListener("change",()=>load(1));
  prev.addEventListener("click",()=>load(page-1));next.addEventListener("click",()=>load(page+1));
  openDialog(content,true);load(1);
}

function cleanupSummary(result){
  const content=elem("div","cleanup-result");
  const stopped=Boolean(result.cancelled);
  const skipped=result.skipped||0, pending=result.notAttempted||0;
  const binWarning=(result.bins||[]).some(text=>/skipped|unavailable|cannot inspect|not cleared|not fully cleared|remain|not attempted/i.test(text));
  const warning=stopped||skipped>0||pending>0||binWarning;
  const marker=elem("div","result-mark"+(warning?" warning":""));
  marker.innerHTML=svg(stopped?"stop":"check");content.append(marker);
  content.append(elem("h2","",stopped?"Cleanup stopped":warning?"Cleanup finished with warnings":"Cleanup complete"));
  content.append(elem("p","",stopped?"The operation was stopped. Files already removed cannot be restored.":"Here is the result of your reviewed cleanup."));
  const metrics=elem("div","dialog-summary result-metrics");
  for(const [label,value] of [["Regular-file data removed",size(result.removed)],["Files deleted",number(result.deleted)],["Files skipped",number(skipped)]]){
    const metric=elem("div","",label);metric.append(elem("b","",value));metrics.append(metric);
  }
  content.append(metrics);
  if(pending)content.append(elem("p","result-notice",number(pending)+" reviewed files were not attempted."));
  const detail=elem("div","result-category-list");
  for(const cat of categories){
    const row=result.categories?.[cat.key];if(!row)continue;
    const line=elem("div","result-category");
    const label=elem("div","result-category-label");label.append(elem("strong","",cat.title),elem("span","",number(row.deleted)+" removed"+(row.skipped?" · "+number(row.skipped)+" skipped":"")+(row.notAttempted?" · "+number(row.notAttempted)+" not attempted":"")));
    line.append(label,elem("strong","result-category-size",size(row.bytes)));detail.append(line);
  }
  if(detail.childElementCount)content.append(detail);
  if(result.bins?.length){
    const bins=elem("div","result-bin-list");bins.append(elem("strong","","Recycle Bin"));
    for(const text of result.bins)bins.append(elem("p","",text));
    content.append(bins);
  }
  const known=(result.driveSpace||[]).filter(d=>d.delta!=null);
  if(known.length){
    const change=known.reduce((sum,row)=>sum+row.delta,0);
    content.append(elem("p","result-space","Observed free-space change: "+signedSize(change)+(known.length!==result.driveSpace.length?" (partial)":"")+". Includes other activity; Recycle Bin data is not counted in regular-file bytes."));
  }else content.append(elem("p","result-space","Actual free-space change unavailable."));
  if(result.message)content.append(elem("p","result-notice",result.message));
  const actions=elem("div","dialog-actions");
  const details=elem("button","dialog-btn","View details");details.type="button";details.addEventListener("click",reportDialog);
  const done=elem("button","dialog-btn danger","Done");done.type="button";done.addEventListener("click",closeDialog);
  actions.append(details,done);content.append(actions);openDialog(content);done.focus();
}
function cleanupInterrupted(message){
  const content=elem("div");
  content.append(elem("h2","","Cleanup result unavailable"),elem("p","","The operation was interrupted or the connection was lost. Some files may already have been deleted. Do not assume the cleanup completed."),elem("p","",message||"See Activity & results."));
  const actions=elem("div","dialog-actions");
  const done=elem("button","dialog-btn danger","Close");done.type="button";done.addEventListener("click",closeDialog);
  actions.append(done);content.append(actions);openDialog(content);
}

function reportDialog(){
  const c=elem("div");c.append(elem("h2","","Activity & results"));
  c.append(elem("p","","Detailed scan and cleanup information. Review any error details before sharing this report."));
  const lines=[];
  if(report?.categories){
    for(const cat of categories){
      const r=report.categories[cat.key];if(!r)continue;
      lines.push(cat.title);
      if("files" in r)lines.push("  "+size(r.bytes)+" · "+number(r.files)+" files"+(r.binItems?" · "+number(r.binItems)+" bin items":""));
      else lines.push("  "+size(r.bytes)+" · "+number(r.deleted)+" deleted · "+number(r.skipped)+" skipped"+(r.notAttempted?" · "+number(r.notAttempted)+" not attempted":""));
      for(const note of r.notes||[])lines.push("  "+note);
      for(const [reason,count] of Object.entries(r.reasons||{}))lines.push("  "+number(count)+" × "+reason);
    }
    if(report.bins?.length)lines.push("Recycle Bin",...report.bins.map(x=>"  "+x));
    if(report.driveSpace?.length){
      lines.push("","FREE DISK SPACE");
      for(const d of report.driveSpace){
        lines.push(d.drive+"  "+(d.before==null?"Unavailable":size(d.before))+" → "+(d.after==null?"Unavailable":size(d.after))+"  ("+signedSize(d.delta)+")");
      }
      lines.push("Observed free-space change includes other system activity. File data removed excludes Recycle Bin data.");
    }
  }
  if(report?.message)lines.push(report.message);
  if(activity.length)lines.push("", "Session activity", ...activity.map(a=>"  "+a.message));
  c.append(elem("div","report-lines",lines.join("\n")||"No operations completed yet."));
  openDialog(c);
}

function aboutDialog(){
  const c=elem("div");c.append(elem("h2","","Q-Clean "+$("version").textContent));
  c.append(elem("p","","By TWARDY · Windows cleanup utility"));
  c.append(elem("p","","Local-only processing. No remote requests, telemetry, automatic elevation, registry changes or forced file unlocks. Files are permanently deleted after confirmation."));
  c.append(elem("p","","Caches may rebuild. Storage cleanup is not an FPS booster. Use Windows Storage for system-managed updates."));
  openDialog(c);
}

function closeWindow(){
  if(!isBusy()){call("close").catch(e=>toast(e.message));return;}
  const c=elem("div");c.append(elem("h2","","Stop and close?"));
  c.append(elem("p","","Q-Clean will finish the current operation and stop. Already deleted files cannot be recovered."));
  const actions=elem("div","dialog-actions");
  const back=elem("button","dialog-btn","Keep open");back.addEventListener("click",closeDialog);
  const stop=elem("button","dialog-btn danger","Stop and close");stop.addEventListener("click",async()=>{closeDialog();closeAfterStop=true;await call("cancel");});
  actions.append(back,stop);c.append(actions);openDialog(c);
}

function magnet(){
  // Low-amplitude transform; no perpetual animation or pointer-tracking outside buttons.
  for(const shell of document.querySelectorAll(".magnet-shell")){
    const button=shell.querySelector(".magnetic");let pending=0;let lastEvent;
    shell.addEventListener("pointermove",e=>{
      if(button.disabled||reducedMotion.matches||e.pointerType==="touch")return;
      lastEvent=e;if(pending)return;
      pending=requestAnimationFrame(()=>{
        pending=0;const rect=shell.getBoundingClientRect();if(!lastEvent)return;
        const x=Math.max(-3,Math.min(3,(lastEvent.clientX-rect.left-rect.width/2)*.035));
        const y=Math.max(-2,Math.min(2,(lastEvent.clientY-rect.top-rect.height/2)*.12));
        button.style.setProperty("--mx",x+"px");button.style.setProperty("--my",y+"px");
      });
    });
    shell.addEventListener("pointerleave",()=>{if(pending)cancelAnimationFrame(pending);pending=0;lastEvent=null;button.style.setProperty("--mx","0px");button.style.setProperty("--my","0px");});
  }
}

async function bootstrap(){
  if(booted||!api())return;booted=true;
  try{
    const data=await call("bootstrap");categories=data.categories;selected=new Set(categories.filter(c=>c.enabled&&c.default).map(c=>c.key));
    $("mode").textContent=data.admin?"Administrator":"Standard user";$("version").textContent="v"+data.version;
    applyTheme(data.theme);makeRows();renderDisk(data.disk);stage="idle";render();await poll();
  }catch(error){stage="error";render();toast("Could not initialize: "+error.message);}
}

$("theme-select").addEventListener("change",async()=>{
  const value=$("theme-select").value;applyTheme(value);
  try{const res=await call("set_theme",value);if(!res.ok)toast(res.error)}catch(error){toast("Theme changed for this session only.")}
});
$("defaults").addEventListener("click",()=>{selected=new Set(categories.filter(c=>c.enabled&&c.default).map(c=>c.key));invalidate();render()});
$("clear").addEventListener("click",()=>{selected.clear();invalidate();render()});
$("scan-button").addEventListener("click",startScan);
$("clean-button").addEventListener("click",confirmation);
$("cancel-button").addEventListener("click",async()=>{try{await call("cancel");}catch(e){toast(e.message)}});
$("report").addEventListener("click",reportDialog);
$("info").addEventListener("click",aboutDialog);
$("dialog-close").addEventListener("click",closeDialog);
$("dialog-overlay").addEventListener("click",e=>{if(e.target===$("dialog-overlay"))closeDialog()});
document.addEventListener("keydown",e=>{
  if($("dialog-overlay").hidden)return;
  if(e.key==="Escape"){closeDialog();return;}
  if(e.key==="Tab"){
    const nodes=[...$("dialog-overlay").querySelectorAll("button:not(:disabled),input:not(:disabled),select:not(:disabled),[tabindex='0']")];
    if(!nodes.length)return;
    const first=nodes[0],last=nodes[nodes.length-1];if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}
  }
});
$("storage").addEventListener("click",async()=>{try{const res=await call("open_storage");if(!res.ok)throw new Error(res.error)}catch(e){toast("Open Settings → System → Storage manually.")}});
document.querySelectorAll("[data-window]").forEach(btn=>btn.addEventListener("click",()=>{if(btn.dataset.window==="close")closeWindow();else call(btn.dataset.window==="minimize"?"minimize":"toggle_maximize").catch(e=>toast(e.message))}));
applyTheme("system");magnet();render();
window.addEventListener("pywebviewready",bootstrap);
if(api())bootstrap();
