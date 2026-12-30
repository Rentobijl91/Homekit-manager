"use strict";
const $=id=>document.getElementById(id);
const labels={light:"Verlichting",climate:"Verwarming",cover:"Gordijnen",camera:"Camera's",alarm_control_panel:"Alarm",media_player:"Media",binary_sensor:"Binaire sensoren",sensor:"Sensoren",scene:"Scènes",switch:"Schakelaars",input_boolean:"Helpers",script:"Scripts",automation:"Automatiseringen"};
const glyphs={light:"☀",climate:"◉",cover:"▥",camera:"◉",alarm_control_panel:"⬡",media_player:"▣",binary_sensor:"◈",sensor:"◈",scene:"✧",switch:"⏻",input_boolean:"⏻",script:"≡",automation:"↻",lock:"▣"};
let inventory=null, selectedBridge=null, filter="all", room="", drafts=new Map(), baseline=new Set(), allowed=new Set();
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
    document.querySelector(".readonly").textContent=d.states_complete===false?"Alleen-lezen":"Conceptmodus";
    $("inventoryWarning").hidden=!d.warnings?.length;
    $("inventoryWarning").textContent=Array.isArray(d.warnings)?d.warnings.join(" "):"";
    $("bridgecount").textContent=d.bridges.length+" gevonden";
    $("empty").hidden=d.bridges.length>0;
    if(d.bridges.length) choose(d.bridges.some(b=>b.id===selectedBridge)?selectedBridge:d.bridges[0].id,true);
    else {$("workspace").hidden=true;$("bridges").replaceChildren();$("bridges").disabled=true;}
    $("dashboard").hidden=false;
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
  selectedBridge=id;drafts.clear();baseline=new Set();allowed=new Set();filter="all";room="";
  $("query").value="";$("domain").value="";$("technical").checked=false;
  const b=current();
  if(!b)return;
  $("workspace").hidden=false;
  for(const e of inventory.entities){
    if(e.bridges.includes(id))baseline.add(e.id);
    if(inventory.states_complete!==false&&b.mode==="bridge"&&!b.disabled&&(baseline.has(e.id)||(e.candidate&&e.has_state&&!e.dedicated)))allowed.add(e.id);
  }
  $("bridgeTitle").textContent=b.name;
  $("bridgeMeta").textContent=(b.mode==="accessory"?"Los accessoire":"HomeKit Bridge")+(b.port?" · Poort "+b.port:"")+" · "+(b.source==="yaml"?"YAML":"Via Home Assistant ingesteld")+(b.disabled?" · Uitgeschakeld":"");
  const warnings=[];
  if(b.mode==="accessory")warnings.push("Losse accessoires (camera's, tv's en sloten) zijn in deze versie alleen te bekijken.");
  if(b.source==="yaml")warnings.push("Deze bridge is met YAML ingesteld. Pas conceptwijzigingen later uitsluitend toe in de bestaande YAML-configuratie.");
  if(b.disabled)warnings.push("Deze integratie is uitgeschakeld; selectie voor deze bridge wordt niet als actief getoond.");
  if(b.device_triggers)warnings.push(b.device_triggers+" apparaat-triggerselectie(s) tellen mogelijk extra accessoires mee.");
  $("bridgeWarning").hidden=!warnings.length;$("bridgeWarning").textContent=warnings.join(" ");
  $("domain").replaceChildren(new Option("Alle typen",""));
  [...new Set(inventory.entities.map(e=>e.domain))].sort((a,b)=>(labels[a]||a).localeCompare(labels[b]||b,"nl")).forEach(d=>$("domain").append(new Option(labels[d]||d,d)));
  renderBridges();render();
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
    if(filter==="selected"&&!selected)return false;
    if(filter==="unselected"&&selected)return false;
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
      const icon=node("span","entity-icon",glyphs[e.domain]||"◇");icon.setAttribute("aria-hidden","true");
      const main=node("div","entity-main");main.append(node("div","entity-name",e.name));
      const info=node("div","entity-id",e.id+" · "+e.integration);
      info.hidden=!$("ids").checked;main.append(info);
      const flags=node("div","entity-flags");
      if(drafts.has(e.id)&&on!==baseline.has(e.id))flags.append(node("span","flag changed",on?"Concept: toevoegen":"Concept: verwijderen"));
      if(on&&duplicate(e))flags.append(node("span","flag warning","Ook in andere bridge"));
      if(e.dedicated&&!baseline.has(e.id))flags.append(node("span","flag","Los accessoire"));
      if(e.available===false)flags.append(node("span","flag warning","Niet beschikbaar"));
      if(!e.candidate)flags.append(node("span","flag warning","Ondersteuning onbekend"));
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
$("review").addEventListener("click",()=>{
  $("diff").replaceChildren();
  for(const [id,on] of changes()){
    const item=node("div","diff-row");item.append(node("span",on?"diff-add":"diff-remove",on?"+":"−"),node("span","",id));$("diff").append(item);
  }
  $("dialog").showModal();
});
$("closeDialog").addEventListener("click",()=>$("dialog").close());
$("export").addEventListener("click",()=>{
  const b=current(), diff=changes();
  const plan={version:inventory.version, demo:inventory.demo, bridge:b.name,source:b.source,mode:b.mode,created_at:new Date().toISOString(),note:"Concept; pas niets automatisch toe. Dit is geen importbestand.",add:diff.filter(x=>x[1]).map(x=>x[0]),remove:diff.filter(x=>!x[1]).map(x=>x[0])};
  const url=URL.createObjectURL(new Blob([JSON.stringify(plan,null,2)],{type:"application/json"}));
  const link=node("a");link.href=url;link.download="homekit-wijzigingsplan.json";link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
});
load();
