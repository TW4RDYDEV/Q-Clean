/* Only loaded by the standalone interactive preview. No native or filesystem access. */
(() => {
 const MiB=1024**2, GiB=1024**3;
 const cats=[
  ["user_temp","User temporary files","Files in your local Temp folder older than 24 hours.",184,142],
  ["system_temp","Windows temporary files","Windows Temp files older than 24 hours.",62,167],
  ["recycle","Recycle Bin","Items in the current user's fixed-drive Recycle Bins.",236,0],
  ["browser","Browser cache","Chrome, Edge, Brave and Firefox cache files.",442,437],
  ["shader","DirectX shader cache","Shader-cache files older than 7 days.",732,55],
  ["thumbnail","Thumbnail cache","Windows thumbnail databases older than 7 days.",26,14],
  ["crash","Archived crash reports","Windows Error Reporting archives older than 14 days.",1,16]
 ];
 let disk={drive:"C:\\",total:1024*GiB,free:331.91*GiB,used:692.09*GiB};
 const categories=cats.map(([key,title,detail])=>({key,title,detail,default:true,enabled:true}));
 let stage="scanned", progress={label:"Sample scan complete",done:1,total:1}, activity=[],job=0,id=0,theme="system",activePlan=null;
 const log=(message,level="info")=>activity.push({id:++id,message,level});
 function snapshot(sel){
  const map={};let total=0,files=0,binItems=0,binBytes=0;
  for(const [key,, ,mb,count] of cats){
   if(!sel.includes(key))continue;
   const bytes=mb*MiB;
   map[key]={bytes,files:count,binItems:key==="recycle"?8:0,ignored:0,notes:key==="browser"?["Running browsers skipped: Edge (sample)"]:[]};
   total+=bytes;files+=count;if(key==="recycle"){binItems=8;binBytes=bytes}
  }
  return {token:"preview-"+job,selected:sel,total,files,binItems,binBytes,cancelled:false,categories:map};
 }
 let report=snapshot(categories.map(c=>c.key)); log("Sample scan · no files accessed","success");
 window.pywebview={api:{
  bootstrap:async()=>({version:"1.0.0",admin:true,categories,disk,theme}),
  status:async()=>({stage,report,activity,progress}),
  set_theme:async value=>{theme=value;return {ok:true}},
  invalidate:async()=>{stage="idle";report=null;return {ok:true}},
  scan:async sel=>{
   let current=++job;stage="scanning";report=null;progress={label:"Simulated scan",done:0,total:5};
   for(let i=1;i<=5;i++) setTimeout(()=>{if(job!==current)return;progress.done=i;if(i===5){stage="scanned";report=snapshot(sel);log("Sample scan complete","success")}},i*210);
   return {ok:true};
  },
  review_files:async(token,page,category,query)=>{
   if(stage!=="scanned"||!report||token!==report.token)return {ok:false,error:"This sample scan has expired"};
   const items=[];
   for(const c of cats){
    const [key,,,mb,count]=c;if(key==="recycle"||!report.selected.includes(key))continue;
    const bytes=mb*MiB;
    for(let i=0;i<count;i++)items.push({path:"C:\\Sample\\"+key+"\\sample-"+String(i+1).padStart(4,"0")+".tmp",category:key,bytes:Math.floor(bytes/count)+(i<bytes%count?1:0)});
   }
   const matches=items.filter(item=>(category==="all"||item.category===category)&&item.path.toLowerCase().includes(query.trim().toLowerCase()));
   const pageSize=100;page=Math.min(Math.max(1,page),Math.max(1,Math.ceil(matches.length/pageSize)));
   return {ok:true,page,pageSize,total:matches.length,allFiles:items.length,items:matches.slice((page-1)*pageSize,page*pageSize),bins:report.selected.includes("recycle")?[{drive:"C:\\",items:8,bytes:236*MiB,error:""}]:[]};
  },
  open_recycle_bin:async()=>({ok:false,error:"Preview only — open the real Recycle Bin on Windows"}),
  clean:async(token,sel,confirm)=>{
   if(stage!=="scanned"||token!==report.token||confirm!=="CLEAN")return {ok:false,error:"Review the sample scan and type CLEAN"};
   const snapshotReport=report, current=++job;activePlan=snapshotReport;stage="cleaning";report=null;progress={label:"Simulated cleanup",done:0,total:5};
   for(let i=1;i<=5;i++) setTimeout(()=>{
    if(job!==current)return;
    progress.done=i;
    if(i===5){
     const before=disk.free,after=before+snapshotReport.total;
     disk={...disk,free:after,used:disk.total-after};
     const resultCats={};
     for(const [key,row] of Object.entries(snapshotReport.categories))
      if(key!=="recycle")resultCats[key]={deleted:row.files,skipped:0,bytes:row.bytes,planned:row.files,notAttempted:0,reasons:{}};
     report={removed:snapshotReport.total-snapshotReport.binBytes,deleted:snapshotReport.files,skipped:0,planned:snapshotReport.files,notAttempted:0,cancelled:false,categories:resultCats,
      bins:snapshotReport.binItems?["Sample only: Recycle Bin verified empty"]:[],
      driveSpace:[{drive:disk.drive,before,after,delta:after-before}],drives:{[disk.drive]:after-before},disk,
      message:"SIMULATION ONLY — no files accessed or deleted."};
     stage="cleaned";activePlan=null;log("Simulated cleanup complete — no files deleted","success");
    }
   },i*200);
   return {ok:true};
  },
  cancel:async()=>{
   job++;
   if(stage==="cleaning"&&activePlan){
    const resultCats={};
    for(const [key,row] of Object.entries(activePlan.categories))if(key!=="recycle")resultCats[key]={deleted:0,skipped:0,bytes:0,planned:row.files,notAttempted:row.files,reasons:{}};
    report={removed:0,deleted:0,skipped:0,planned:activePlan.files,notAttempted:activePlan.files,cancelled:true,categories:resultCats,bins:activePlan.binItems?["Sample only: Recycle Bin not attempted"]:[],driveSpace:[],disk,message:"SIMULATION ONLY — no files accessed or deleted."};
    stage="clean_cancelled";activePlan=null;
   }else{stage="scan_cancelled";report=null}
   log("Sample operation stopped","warning");return {ok:true}
  },
  open_storage:async()=>({ok:false,error:"Preview only"}),
  close:async()=>({ok:false}),minimize:async()=>({ok:false}),toggle_maximize:async()=>({ok:false})
 }};
})();
