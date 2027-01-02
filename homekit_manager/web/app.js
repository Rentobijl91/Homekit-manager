"use strict";
const $=id=>document.getElementById(id);
const labels={light:"Verlichting",climate:"Verwarming",cover:"Gordijnen",camera:"Camera's",alarm_control_panel:"Alarm",media_player:"Media",binary_sensor:"Binaire sensoren",sensor:"Sensoren",scene:"Scènes",switch:"Schakelaars",input_boolean:"Helpers",script:"Scripts",automation:"Automatiseringen"};
// Original line icons: one consistent, recognisable visual vocabulary.
const iconPaths={
  light:"M9 18h6M10 21h4M8 15c0-2-2-3-2-6a6 6 0 0 1 12 0c0 3-2 4-2 6H8z",
  climate:"M10 14V5a2 2 0 1 1 4 0v9a4 4 0 1 1-4 0zM12 9v8",
  cover:"M3 4h18M5 6v14m14-14v14M5 6h7l-4 11H5m14-11h-7l4 11h3M3 20h18",
  camera:"M4 6h12a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2zM18 10l4-3v10l-4-3M8 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  alarm_control_panel:"M12 3l8 3v6c0 4-4 8-8 9-4-1-8-5-8-9V6l8-3zM9 12l2 2 4-4",
  media_player:"M3 5h18v13H3zM9 21h6M12 18v3M10 9l5 3-5 3z",
  binary_sensor:"M4 4h8v16H4zM16 4h4v16h-4zM9 12h1",
  sensor:"M4 16h3l3-7 4 10 3-7h3M3 5h18v16H3z",
  scene:"M12 3l2.7 6.3L21 12l-6.3 2.7L12 21l-2.7-6.3L3 12l6.3-2.7L12 3z",
  switch:"M7 3h10v18H7zM12 7v4M9 11a3 3 0 1 0 6 0",
  input_boolean:"M6 8h12a4 4 0 0 1 0 8H6a4 4 0 0 1 0-8zM15 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  script:"M5 4h14v16H5zM8 8h8M8 12h8M8 16h4",
  automation:"M4 10a8 8 0 0 1 14-4l2 3M20 4v5h-5M20 14a8 8 0 0 1-14 4l-2-3M4 20v-5h5",
  lock:"M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3",
  fallback:"M12 3l9 9-9 9-9-9zM12 9v6"
};
function entityIcon(domain){
  const wrapper=node("span","entity-icon");
  wrapper.setAttribute("aria-hidden","true");
  const ns="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(ns,"svg");
  svg.setAttribute("viewBox","0 0 24 24");
  svg.setAttribute("fill","none");
  svg.setAttribute("stroke","currentColor");
  svg.setAttribute("stroke-width","1.7");
  svg.setAttribute("stroke-linecap","round");
  svg.setAttribute("stroke-linejoin","round");
  const path=document.createElementNS(ns,"path");
  path.setAttribute("d",Object.prototype.hasOwnProperty.call(iconPaths,domain)?iconPaths[domain]:iconPaths.fallback);
  svg.append(path);wrapper.append(svg);
  return wrapper;
}
let inventory=null, selectedBridge=null, filter="selected", room="", tab="devices", drafts=new Map(), baseline=new Set(), allowed=new Set();
function node(tag,cls,text){const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n;}
function current(){return inventory?.bridges.find(b=>b.id===selectedBridge);}
function isSelected(id){return drafts.has(id)?drafts.get(id):baseline.has(id);}
function changes(){return [...drafts].filter(([id,on])=>on!==baseline.has(id));}
function status(text,error=false){$("status").hidden=!text;$("status").textContent=text;$("status").classList.toggle("error",error);}
function duplicate(e){return e.bridges.some(id=>id!==selectedBridge);}
async function load(){
  if(changes().length&&!confirm("Conceptwijzigingen wissen en opnieuw uitlezen?"))return;
  $("refresh").disabled=true;
  $("loading").hidden=false;
  $("loadError").hidden=true;
  $("inventoryWarning").hidden=true;
  $("dashboard").hidden=true;
  $("changes").hidden=true;
  status("Home Assistant uitlezen…");
  let stage="APP-VERBINDING", timer;
  try{
    const controller=new AbortController();
    timer=setTimeout(()=>controller.abort(),22000);
    const res=await fetch("./api/inventory",{cache:"no-store",signal:controller.signal});
    stage="APP-ANTWOORD-"+res.status;
    let d;
    try{d=await res.json();}catch{throw Error("Geen geldig JSON-antwoord van de app.");}
    if(!res.ok){
      stage=typeof d.code==="string"?d.code:stage;
      throw Error(typeof d.error==="string"?d.error:"Verbinding mislukt.");
    }
    if(!Array.isArray(d.bridges)||!Array.isArray(d.entities)){stage="APP-DATA";throw Error("Onverwacht gegevensformaat.");}
    stage="APP-WEERGAVE";
    // Use safe text values for entities whose integrations supply an unusual friendly name.
    d.entities=d.entities.filter(e=>e&&typeof e.id==="string").map(e=>({...e,name:String(e.name||e.id),area:String(e.area||"Zonder ruimte"),domain:String(e.domain||"onbekend"),integration:String(e.integration||"onbekend"),bridges:Array.isArray(e.bridges)?e.bridges:[]}));
    inventory=d; drafts.clear(); baseline.clear(); allowed.clear();
    status(d.demo?"Demomodus · Fictieve voorbeeldgegevens. Niets is gekoppeld.":"");
    $("checkpoint").hidden=!d.checkpoint;
    $("inventoryWarning").hidden=!d.warnings?.length;
    $("inventoryWarning").textContent=Array.isArray(d.warnings)?d.warnings.join(" "):"";
    $("bridgecount").textContent=d.bridges.length+" gevonden";
    $("empty").hidden=d.bridges.length>0;
    if(d.bridges.length) choose(d.bridges.some(b=>b.id===selectedBridge)?selectedBridge:d.bridges[0].id,true);
    else {$("workspace").hidden=true;$("bridges").replaceChildren();$("bridges").disabled=true;}
    $("dashboard").hidden=false;
    showTab(d.bridges.length?tab:"settings");
  }catch(error){
    status("Uitlezen mislukt ("+stage+").",true);
    const detail=stage==="APP-WEERGAVE"?"De inventaris is ontvangen, maar de app kon deze niet weergeven.":error.name==="AbortError"?"De app antwoordt niet op tijd.":stage==="APP-VERBINDING"?"De verbinding via Home Assistant Ingress is mislukt.":String(error.message||"Onbekende fout.");
    $("errorDetail").textContent=detail;
    $("loadError").hidden=false;
  }finally{clearTimeout(timer);$("loading").hidden=true;$("refresh").disabled=false;}
}
const openRooms=new Set();
function choose(id,force=false){
  if(!force&&id===selectedBridge)return;
  if(!force&&changes().length&&!confirm("Conceptwijzigingen voor deze bridge wissen?")){$("bridges").value=selectedBridge;return;}
  openRooms.clear();
  selectedBridge=id;drafts.clear();baseline=new Set();allowed=new Set();filter="selected";room="";
  $("query").value="";$("domain").value="";$("technical").checked=false;
  const b=current();
  if(!b)return;
  $("workspace").hidden=false;
  const writable=!inventory.demo&&inventory.states_complete&&!inventory.warnings?.length&&!inventory.pending&&b.mode==="bridge"&&b.source==="ui"&&!b.disabled;
  document.querySelector(".readonly").textContent=writable?"Selectie beheren":"Alleen-lezen";
  for(const e of inventory.entities){
    if(e.bridges.includes(id))baseline.add(e.id);
    const normal=e.has_state&&e.candidate&&!e.hidden;
    const explicitlyShared=b.filter.include_entities.includes(e.id);
    // Removing a saved selection is allowed even after the entity disappears.
    if(writable&&!e.dedicated&&((baseline.has(e.id)&&(normal||explicitlyShared))||
      (normal&&!e.bridges.length&&e.available===true)))allowed.add(e.id);
  }
  $("bridgeTitle").textContent=b.name;
  $("bridgeMeta").textContent=(b.mode==="accessory"?"Los accessoire":"HomeKit Bridge")+(b.port?" · Poort "+b.port:"")+" · "+(b.source==="yaml"?"YAML":"Via Home Assistant ingesteld")+(b.disabled?" · Uitgeschakeld":"");
  $("recheck").hidden=!inventory.pending;
  const points=(inventory.history||[]).filter(point=>point.bridge===id).sort((a,b)=>b.date-a.date);
  $("history").hidden=!points.length;
  $("historyList").replaceChildren();
  for(const point of points){
    const row=node("div","entity");
    const info=node("div","entity-main");
    info.append(node("strong","",point.count+" entiteiten · "+point.label),node("div","entity-id",new Date(point.date*1000).toLocaleString("nl-NL")));
    const button=node("button","secondary","Herstel bekijken");
    button.disabled=!writable;
    button.onclick=()=>review(point.id);
    row.append(info,button);$("historyList").append(row);
  }
  const warnings=[];
  if(inventory.pending)warnings.push("Vorige wijziging niet bevestigd. Controleer de selectie in Home Assistant. Verdere wijzigingen zijn geblokkeerd.");
  $("bridgeWarning").hidden=!warnings.length;$("bridgeWarning").textContent=warnings.join(" ");
  $("domain").replaceChildren(new Option("Alle typen",""));
  [...new Set(inventory.entities.map(e=>e.domain))].sort((a,b)=>(labels[a]||a).localeCompare(labels[b]||b,"nl")).forEach(d=>$("domain").append(new Option(labels[d]||d,d)));
  renderBridges();render();renderRooms();renderSettings();
}
function renderBridges(){
  const picker=$("bridges");
  picker.replaceChildren();
  picker.disabled=!inventory.bridges.length;
  for(const b of inventory.bridges){
    const type=b.mode==="accessory"?"Accessoire":"Bridge";
    picker.append(new Option(b.name+" · "+type+(b.disabled?" · Uitgeschakeld":""),b.id));
  }
  picker.value=selectedBridge;
  $("rooms").replaceChildren(new Option("Alle ruimtes",""));
  const areas=new Set(inventory.entities.filter(e=>current().mode!=="accessory"||baseline.has(e.id)).map(e=>e.area));
  for(const area of [...areas].sort((a,b)=>a.localeCompare(b,"nl")))$("rooms").append(new Option(area,area));
}
function filtered(ignoreRoom=false){
  const q=$("query").value.trim().toLowerCase(), domain=$("domain").value;
  return inventory.entities.filter(e=>{
    const selected=isSelected(e.id);
    if(current().mode==="accessory"&&!baseline.has(e.id))return false;
    if(!ignoreRoom&&room&&e.area!==room)return false;
    if(!$("technical").checked&&e.hidden&&!selected&&!drafts.has(e.id))return false;
    if(domain&&e.domain!==domain)return false;
    if(q&&![e.name,e.id,e.area,e.integration,labels[e.domain]].filter(Boolean).join(" ").toLowerCase().includes(q))return false;
    if(filter==="selected"&&!baseline.has(e.id))return false;
    if(filter==="unselected"&&baseline.has(e.id))return false;
    if(filter==="duplicate"&&(!selected||!duplicate(e)))return false;
    return true;
  });
}
function render(){
  const b=current(); if(!b)return;
  const total=inventory.entities.filter(e=>isSelected(e.id)).length, cap=b.mode==="accessory"?1:150, diff=changes(), added=diff.filter(x=>x[1]).length;
  $("selectedCount").textContent=total;$("maxCount").textContent=" / "+cap;
  $("capacityFill").style.width=Math.min(100,total/cap*100)+"%";$("capacityTrack").classList.toggle("over",total>cap);
  $("capacityNote").textContent=total>cap?"Boven de HomeKit-limiet":"Geschat";
  $("duplicates").textContent=inventory.entities.filter(e=>isSelected(e.id)&&duplicate(e)).length;
  $("pendingCount").textContent=diff.length;$("changeSummary").textContent=diff.length?("+"+added+" / −"+(diff.length-added)):"";
  $("changes").hidden=!diff.length;$("changeTitle").textContent=diff.length+" conceptwijziging"+(diff.length===1?"":"en");
  document.querySelectorAll("[data-filter]").forEach(n=>n.setAttribute("aria-pressed",String(n.dataset.filter===filter)));
  const visible=filtered();
  $("resultsLabel").textContent=visible.length+" entiteit"+(visible.length===1?"":"en");
  const groups=new Map();
  for(const e of visible){if(!groups.has(e.area))groups.set(e.area,[]);groups.get(e.area).push(e);}
  const autoOpen=!!(room||$("query").value.trim()||$("domain").value||filter==="duplicate"||groups.size===1);
  $("expand").hidden=!groups.size;
  $("resultsLabel").textContent=groups.size+" ruimte"+(groups.size===1?"":"s")+" · "+$("resultsLabel").textContent;
  $("entities").replaceChildren();
  if(!visible.length){$("entities").append(node("div","empty","Geen entiteiten die aan deze filters voldoen."));return;}
  for(const [area,rows] of [...groups].sort(([a],[b])=>a.localeCompare(b,"nl"))){
    const detail=node("details","room-group");detail.dataset.area=area;detail.open=autoOpen||openRooms.has(area);
    detail.addEventListener("toggle",()=>{
      if(!detail.isConnected)return;
      if(!autoOpen){if(detail.open)openRooms.add(area);else openRooms.delete(area);}
      updateExpand();
    });
    const summary=node("summary");summary.append(node("span","",area),node("span","room-count",rows.filter(e=>isSelected(e.id)).length+" / "+rows.length+" gedeeld"));detail.append(summary);
    for(const e of rows.sort((a,b)=>a.name.localeCompare(b.name,"nl"))){
      const on=isSelected(e.id), row=node("div","entity");
      const icon=entityIcon(e.domain);
      const main=node("div","entity-main");main.append(node("div","entity-name",e.name));
      const info=node("div","entity-id",e.id+" · "+e.integration);
      info.hidden=!$("ids").checked;main.append(info);
      const flags=node("div","entity-flags");
      if(drafts.has(e.id)&&on!==baseline.has(e.id))flags.append(node("span","flag changed",on?"Concept: toevoegen":"Concept: verwijderen"));
      if(on&&duplicate(e))flags.append(node("span","flag","Ook in andere bridge"));
      if(e.dedicated&&!baseline.has(e.id))flags.append(node("span","flag","Los accessoire"));
      if(e.available===false&&$("technical").checked)flags.append(node("span","flag","Niet beschikbaar"));
      if(!e.candidate&&$("technical").checked)flags.append(node("span","flag","Ondersteuning onbekend"));
      if(e.hidden)flags.append(node("span","flag","Technisch"));
      if(flags.children.length)main.append(flags);
      const toggle=node("button","switch");toggle.type="button";toggle.setAttribute("role","switch");toggle.setAttribute("aria-label",e.name+" delen met HomeKit (concept)");toggle.setAttribute("aria-checked",String(on));toggle.disabled=!allowed.has(e.id);
      toggle.addEventListener("click",()=>{const next=!isSelected(e.id);if(next===baseline.has(e.id))drafts.delete(e.id);else drafts.set(e.id,next);render();const item=[...$("entities").querySelectorAll("button[role=switch]")].find(btn=>btn.getAttribute("aria-label")===toggle.getAttribute("aria-label"));item?.focus({preventScroll:true});});
      row.append(icon,main,toggle);detail.append(row);
    }
    $("entities").append(detail);
  }
  updateExpand();
}
function updateExpand(){
  $("expand").textContent=$("entities").querySelector("details:not([open])")?"Alles uitklappen":"Alles inklappen";
}
$("expand").addEventListener("click",()=>{
  const open=!!$("entities").querySelector("details:not([open])");
  for(const detail of $("entities").querySelectorAll("details"))detail.open=open;
  updateExpand();
});
$("bridges").addEventListener("change",()=>choose($("bridges").value));
$("rooms").addEventListener("change",()=>{room=$("rooms").value;render()});
$("ids").addEventListener("change",()=>{for(const n of $("entities").querySelectorAll(".entity-id"))n.hidden=!$("ids").checked});
$("refresh").addEventListener("click",load);
$("retry").addEventListener("click",load);
$("query").addEventListener("input",render);
$("domain").addEventListener("change",render);
$("technical").addEventListener("change",render);
$("filters").addEventListener("click",e=>{const target=e.target.closest("[data-filter]");if(target){filter=target.dataset.filter;render()}});
$("reset").addEventListener("click",()=>{drafts.clear();render()});
$("export").onclick=()=>{
  const plan={bridge:current().name,add:reviewed.changes.filter(c=>c.operation==="add").map(c=>c.entity),remove:reviewed.changes.filter(c=>c.operation==="remove").map(c=>c.entity),created_at:new Date().toISOString()};
  const url=URL.createObjectURL(new Blob([JSON.stringify(plan,null,2)],{type:"application/json"}));
  const link=node("a");link.href=url;link.download="homekit-wijzigingsplan.json";link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
};
$("recheck").onclick=async()=>{
  $("recheck").disabled=true;
  try{const result=await requestChange("recheck",{});await load();status(result.message);}
  catch(e){$("bridgeWarning").hidden=false;$("bridgeWarning").textContent=e.message;}
  finally{$("recheck").disabled=false;}
};
let ticket=null, busy=false, reviewed=null;
async function requestChange(route,body){
  const res=await fetch("./api/"+route,{method:"POST",headers:{"Content-Type":"application/json","X-HomeKit-Manager":"review"},body:JSON.stringify(body)});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||"Controle mislukt.");
  return data;
}
function lockDialog(value){
  busy=value;
  $("closeDialog").disabled=value;
  $("apply").disabled=value||!ticket;
}
$("dialog").addEventListener("cancel",e=>{if(busy)e.preventDefault()});
$("closeDialog").onclick=()=>$("dialog").close();
$("review").onclick=()=>review(null);
async function review(restore){
  if(busy||(!restore&&!changes().length))return;
  if(restore&&changes().length){status("Reset eerst de openstaande wijziging.",true);return;}
  $("export").hidden=true;
  reviewed=null;ticket=null;$("confirmPanel").hidden=true;
  $("diff").textContent="Selectie controleren…";$("dialog").showModal();lockDialog(true);
  try{
    const body={bridge:selectedBridge,existing:[...baseline].sort()};
    if(restore)body.restore=restore;
    else body.changes=changes().map(([entity,on])=>({entity,operation:on?"add":"remove"}));
    const d=await requestChange("preview",body);
    const removes=d.changes.filter(c=>c.operation==="remove").length, adds=d.changes.length-removes;
    reviewed=d;ticket=d.token;
    $("risk").hidden=!removes;
    $("apply").textContent=removes?"Toepassen · "+removes+" verwijderen":restore?"Selectie herstellen":"Wijzigingen toepassen";
    $("apply").classList.toggle("danger",!!removes);
    $("diff").replaceChildren(node("strong","",(restore?"Herstel · ":"")+d.bridge+" · "+d.count+" → "+d.target_count),
      node("p","",(d.count-removes)+" behouden · "+adds+" toegevoegd · "+removes+" verwijderd"));
    const list=node("div","review-list");
    for(const c of d.changes){
      const entity=inventory.entities.find(e=>e.id===c.entity);
      list.append(node("div",c.operation==="remove"?"diff-remove":"diff-add",(c.operation==="remove"?"− ":"+ ")+c.label+" · "+(entity?.area||c.entity)));
    }
    $("diff").append(list);
    $("confirmPanel").hidden=false;$("export").hidden=false;
  }catch(e){$("diff").textContent=e.message;}
  finally{lockDialog(false);}
}
$("apply").onclick=async()=>{
  if(!ticket||busy||$("apply").disabled)return;
  $("export").hidden=true;
  const token=ticket;ticket=null;lockDialog(true);$("confirmPanel").hidden=true;
  $("diff").textContent="Selectie controleren, opslaan en opnieuw uitlezen…";
  try{
    const result=await requestChange("apply",{token,confirmed:true,confirm_remove:reviewed.changes.filter(c=>c.operation==="remove").map(c=>c.entity).sort()});
    $("diff").textContent=result.message;
  }catch(e){$("diff").textContent=e.message+" Controleer de actuele selectie voordat je verdergaat.";}
  finally{drafts.clear();await load();lockDialog(false);}
};
// A room suggestion is not an Apple Home room assignment. Completion is local to this browser.
let doneRooms=new Set();
try{doneRooms=new Set(JSON.parse(localStorage.getItem("homekit-manager-room-checklist")||"[]"));}catch{}
function saveRooms(){try{localStorage.setItem("homekit-manager-room-checklist",JSON.stringify([...doneRooms]));}catch{}}
function showTab(next){
  tab=next;
  for(const name of ["devices","rooms","settings"]){
    const button=$("tab"+name[0].toUpperCase()+name.slice(1));
    button.classList.toggle("active",name===next);button.setAttribute("aria-pressed",String(name===next));
  }
  $("devicePanel").hidden=next!=="devices";
  $("roomPanel").hidden=next!=="rooms";
  $("settingsPanel").hidden=next!=="settings";
  $("createBridge").hidden=next!=="settings"&&!!inventory?.bridges.length;
}
for(const name of ["Devices","Rooms","Settings"])$("tab"+name).onclick=()=>showTab(name.toLowerCase());
function renderRooms(){
  const tasks=(inventory.room_suggestions||[]).filter(t=>t.bridge===selectedBridge);
  const remaining=tasks.filter(t=>!doneRooms.has(t.key)).length;
  $("roomBadge").textContent=remaining?"("+remaining+")":"";
  $("roomRemaining").textContent=remaining+" te verplaatsen";
  $("roomTasks").replaceChildren();
  if(!tasks.length)$("roomTasks").append(node("div","empty","Nieuwe apparaten verschijnen hier na het toepassen."));
  const groups=new Map();
  for(const t of tasks){if(!groups.has(t.area))groups.set(t.area,[]);groups.get(t.area).push(t);}
  for(const [area,rows] of [...groups].sort(([a],[b])=>a.localeCompare(b,"nl"))){
    const section=node("section","room-group");section.append(node("div","suggested-room",area));
    for(const t of rows){
      const label=node("label","entity room-task");const check=node("input");check.type="checkbox";check.checked=doneRooms.has(t.key);
      check.onchange=()=>{if(check.checked)doneRooms.add(t.key);else doneRooms.delete(t.key);saveRooms();renderRooms();};
      label.append(check,node("span","entity-name",t.name));section.append(label);
    }
    $("roomTasks").append(section);
  }
  $("roomOverview").replaceChildren();
  const areas=new Map();
  for(const e of inventory.entities.filter(e=>baseline.has(e.id))){if(!areas.has(e.area))areas.set(e.area,[]);areas.get(e.area).push(e);}
  for(const [area,rows] of [...areas].sort(([a],[b])=>a.localeCompare(b,"nl"))){
    $("roomOverview").append(node("div","suggested-room",area));
    for(const e of rows.sort((a,b)=>a.name.localeCompare(b.name,"nl")))$("roomOverview").append(node("div","entity",e.name));
  }
}
function renderSettings(){
  const b=current();if(!b)return;
  const settings=$("settingsInfo");settings.replaceChildren();
  function line(label,value){const row=node("div","setting-line");row.append(node("strong","",label),node("span","",String(value)));settings.append(row);}
  line("Naam",b.name);line("Type",b.mode==="bridge"?"Bridge":"Accessoire");line("Poort",b.port||"—");line("Configuratie",b.source==="yaml"?"YAML":"Home Assistant");
  line("Apparaattriggers",b.device_triggers);
  for(const [key,label] of Object.entries({include_domains:"Gedeelde typen",include_entities:"Expliciet gedeeld",exclude_entities:"Uitgesloten",exclude_domains:"Uitgesloten typen",include_entity_globs:"Inclusiepatronen",exclude_entity_globs:"Exclusiepatronen"})){
    const values=b.filter?.[key]||[];if(values.length)line(label,key.endsWith("_entities")?values.length:values.join(", "));
  }
}
load();
