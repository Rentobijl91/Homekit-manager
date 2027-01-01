"""Reviewed selection changes through the existing HomeKit options flow."""
import copy
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler

DATA = Path("/data/homekit-selection")
LOCK = threading.Lock()
PLANS = {}
ENDPOINT = "http://supervisor/core/api/config/config_entries/options/flow"

class Stop(Exception):
    pass

def check(ok, message="Onverwachte Home Assistant-instellingen. Wijziging geblokkeerd."):
    if not ok:
        raise Stop(message)

def domain(eid):
    return eid.split(".", 1)[0]

def selected(inv, bid):
    return sorted(e["id"] for e in inv["entities"] if bid in e["bridges"])

def plan(inv, bid, eid, operation="add"):
    check(not inv.get("demo") and inv.get("states_complete") and not inv.get("warnings"),
          "Volledige actuele gegevens vereist. Vernieuw eerst.")
    bridges = [b for b in inv["bridges"] if b["id"] == bid]
    check(len(bridges) == 1)
    b = bridges[0]
    check(b["source"] == "ui" and b["mode"] == "bridge" and not b["disabled"])
    items = [e for e in inv["entities"] if e["id"] == eid]
    check(len(items) == 1)
    e = items[0]
    check(operation in ("add","remove"))
    old = selected(inv,bid)
    check(not e["dedicated"])
    if operation=="add":
        check(e["candidate"] and e["has_state"] and not e["hidden"])
        check(e["available"] is True and not e["bridges"],"Kies een beschikbaar en nog nergens gedeeld apparaat.")
        check(len(old)+b["device_triggers"]+1<=150,"De geschatte capaciteit is bereikt.")
    else:
        check(eid in old and len(old)>1,"De laatste entiteit van een bridge kan niet worden verwijderd.")
        # An explicitly shared ID may remain in the config after its entity
        # is disabled or deleted. Removing it doesn't require a live state.
        check(eid in b["filter"]["include_entities"] or
              (e["candidate"] and e["has_state"] and not e["hidden"]))
    f = copy.deepcopy(b["filter"])
    check(not any(f[k] for k in ("exclude_domains","include_entity_globs","exclude_entity_globs")),
          "Deze filterregels kunnen niet veilig worden aangepast.")
    inc, exc, groups = f["include_entities"], f["exclude_entities"], f["include_domains"]
    check(not set(groups).intersection(map(domain, inc)) and "camera" not in groups)
    after = copy.deepcopy(f)
    if inc and not exc:
        mode="include"
        check(domain(eid) not in groups,"Dit type wordt als geheel gedeeld. Gebruik de HomeKit-integratie.")
        if operation=="add":
            check(eid not in inc)
            after["include_entities"].append(eid)
        else:
            check(eid in inc and len(inc)>1,"De laatste expliciete selectie blijft beschermd.")
            after["include_entities"].remove(eid)
    elif groups and not inc and domain(eid) in groups:
        mode="exclude"
        if operation=="add":
            check(eid in exc)
            after["exclude_entities"].remove(eid)
        else:
            check(eid not in exc)
            after["exclude_entities"].append(eid)
    else:
        raise Stop("Deze filtercombinatie kan niet veilig worden gewijzigd.")
    return dict(bridge=bid, name=b["name"], port=b["port"], entity=eid, label=e["name"],
                operation=operation, old=old, before=f, after=after, mode=mode, triggers=b["device_triggers"])

def change_list(p):
    return p.get("changes") or [dict(entity=p["entity"], label=p["label"], operation=p.get("operation","add"))]

def batch_plan(inv,bid,changes):
    check(isinstance(changes,list) and 1<=len(changes)<=150)
    check(all(isinstance(c,dict) and set(c)=={"entity","operation"} and isinstance(c["entity"],str)
              and c["operation"] in ("add","remove") for c in changes))
    check(len({c["entity"] for c in changes})==len(changes),"Dubbele wijziging.")
    # Each operation passes the existing conservative per-entity checks.
    plans=[plan(inv,bid,c["entity"],c["operation"]) for c in changes]
    if len(plans)==1:
        return plans[0]
    p=copy.deepcopy(plans[0])
    p["changes"]=[dict(entity=q["entity"],label=q["label"],operation=q["operation"]) for q in plans]
    p["label"]=str(len(plans))+" wijzigingen"
    p["operation"]="batch"
    p["after"]=copy.deepcopy(p["before"])
    for q in plans:
        check(q["mode"]==p["mode"] and q["before"]==p["before"])
        key=p["mode"]+"_entities"
        removed=set(q["before"][key])-set(q["after"][key])
        added=set(q["after"][key])-set(q["before"][key])
        p["after"][key]=[eid for eid in p["after"][key] if eid not in removed]+sorted(added)
    check(target_ids(p),"De laatste entiteit blijft beschermd.")
    check(len(target_ids(p))+p["triggers"]<=150,"De geschatte capaciteit is bereikt.")
    if p["mode"]=="include":
        check(p["after"]["include_entities"],"De laatste expliciete selectie blijft beschermd.")
    return p

def target_ids(p):
    target=set(p["old"])
    for c in change_list(p):
        if c["operation"]=="remove":
            target.discard(c["entity"])
        else:
            target.add(c["entity"])
    return sorted(target)

def current_plan(inv,p):
    return batch_plan(inv,p["bridge"],[dict(entity=c["entity"],operation=c["operation"]) for c in change_list(p)])

def complete(p,tag):
    """Only verified checkpoints become suggestions for Apple Woning."""
    marker=DATA/(tag+".verified")
    marker.touch(mode=0o600,exist_ok=True)

def room_suggestions(inv):
    # Latest verified operation per entity/bridge wins; never report unverified changes.
    current={(b["id"],e["id"]):e for e in inv["entities"] for b in inv["bridges"] if b["id"] in e["bridges"]}
    seen=set()
    result=[]
    for marker in sorted(DATA.glob("*.verified"),key=lambda path:(path.stat().st_mtime_ns,path.name),reverse=True):
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",marker.stem):
            continue
        try:
            p=json.loads(marker.with_suffix(".json").read_text())
            for c in change_list(p):
                pair=(p["bridge"],c["entity"])
                if pair in seen:continue
                seen.add(pair)
                if c["operation"]=="add" and pair in current:
                    e=current[pair]
                    result.append(dict(bridge=pair[0],entity=pair[1],name=e["name"],area=e["area"],key=marker.stem+":"+pair[1]))
        except (ValueError,TypeError,KeyError,OSError):
            continue
    return result

def history():
    result=[]
    for path in sorted(DATA.glob("[0-9]*.json"),reverse=True):
        if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",path.stem):
            continue
        try:
            item=json.loads(path.read_text())
            result.append(dict(id=path.stem,bridge=item["bridge"],count=len(item["old"]),
                               date=int(path.stat().st_mtime),label=item["label"]))
        except (ValueError,TypeError,KeyError,OSError):
            continue
    return result

def restore_plan(inv,bid,tag):
    check(isinstance(tag,str) and re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",tag))
    saved=json.loads((DATA/(tag+".json")).read_text())
    check(saved["bridge"]==bid)
    old=set(selected(inv,bid))
    desired=set(saved["old"])
    diff=old^desired
    check(diff,"Deze selectie is al actief.")
    check(len(diff)==1 or saved.get("changes"),"Kies een recenter herstelpunt.")
    # A batch restore must undo exactly the saved batch, not unrelated subsequent edits.
    if saved.get("changes"):
        check(old==set(target_ids(saved)),"Kies een recenter herstelpunt.")
        bridge=next((b for b in inv["bridges"] if b["id"]==bid),None)
        check(bridge and {k:sorted(v) for k,v in bridge["filter"].items()}==
              {k:sorted(v) for k,v in saved["after"].items()},"Filterregels zijn intussen gewijzigd.")
        # Reverse order restores deterministic filter list order where possible.
        ordered=[c["entity"] for c in reversed(change_list(saved)) if c["entity"] in diff]
        check(set(ordered)==diff)
    else:
        ordered=sorted(diff)
    p=batch_plan(inv,bid,[dict(entity=eid,operation="remove" if eid in old else "add") for eid in ordered])
    check(saved["port"]==p["port"] and saved["triggers"]==p["triggers"]
          and {k:sorted(v) for k,v in saved["before"].items()}=={k:sorted(v) for k,v in p["after"].items()}
          and target_ids(p)==sorted(desired),"Filterregels of bridge-instellingen zijn gewijzigd. Herstel gestopt.")
    return p

def entry(bid):
    path = Path("/homeassistant/.storage/core.config_entries")
    with path.open() as handle:
        rows = json.load(handle)["data"]["entries"]
    matches = [r for r in rows if r.get("entry_id")==bid and r.get("domain")=="homekit"]
    check(len(matches)==1 and matches[0].get("source")=="user" and not matches[0].get("disabled_by"))
    return matches[0]

def validate_entry(row, p):
    opts = row["options"]
    check(opts.get("mode","bridge")=="bridge" and row["data"].get("port")==p["port"])
    raw = opts["filter"]
    check(set(raw)<=set(p["before"]))
    check(all(raw.get(k,[])==v for k,v in p["before"].items()), "De selectie is intussen gewijzigd.")
    check(len(opts.get("devices",[]))==p["triggers"])

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def post(flow, payload):
    check(not flow or re.fullmatch(r"[a-zA-Z0-9_-]+",flow))
    req = Request(ENDPOINT + ("/"+flow if flow else ""), data=json.dumps(payload).encode(),
                  headers={"Authorization":"Bearer "+os.environ["SUPERVISOR_TOKEN"],"Content-Type":"application/json"})
    with build_opener(NoRedirect()).open(req, timeout=16) as res:
        return json.load(res)

def fields(response, step):
    check(response.get("type")=="form" and response.get("step_id")==step and not response.get("errors"),
          "Home Assistant toont een afwijkende configuratiestap. Controleer de bridge.")
    return {f["name"]:f for f in response["data_schema"]}

def prepare_flow(p, row, send):
    start = send("", {"handler":p["bridge"]})
    flow = start["flow_id"]
    init = fields(start,"init")
    check(set(init)=={"mode","domains","include_exclude_mode"})
    old = p["before"]
    domains = set(old["include_domains"]) | set(map(domain,old["include_entities"]))
    # HA omits missing entities (and sometimes their domains) from the
    # options form. Only tolerate omissions explicitly requested for removal.
    removed = set(old["include_entities"]) - set(p["after"]["include_entities"])
    required_domains = set(old["include_domains"]) | set(map(domain,set(old["include_entities"])-removed))
    check(init["mode"]["default"]=="bridge" and init["include_exclude_mode"]["default"]==p["mode"]
          and required_domains <= set(init["domains"]["default"]) <= domains,
          "Actuele bridge-instellingen wijken af. Vernieuw eerst.")
    domains=set(p["after"]["include_domains"]) | set(map(domain,p["after"]["include_entities"]))
    check(domains)
    response = send(flow,dict(mode="bridge",domains=sorted(domains),include_exclude_mode=p["mode"]))
    schema = fields(response,p["mode"])
    key = p["mode"]+"_entities"
    check(set(schema)=={"entities"})
    expected_defaults = {e for e in old[key] if domain(e) in domains}
    defaults = schema["entities"]["default"]
    check(isinstance(defaults,list) and len(defaults)==len(set(defaults)) and
          expected_defaults-removed <= set(defaults) <= expected_defaults,
          "Home Assistant zou andere bestaande entiteiten overslaan. Wijziging gestopt.")
    target = p["after"][key]
    if p["mode"]=="include":
        check(domains-set(map(domain,target))==set(old["include_domains"]))
    else:
        check(domains==set(old["include_domains"]))
    response = send(flow,{"entities":target})
    if response.get("step_id")=="climate":
        defaults = {k:v["default"] for k,v in fields(response,"climate").items()}
        check(defaults and all(v in ("automatic","thermostat","heater_cooler") for v in defaults.values()))
        response = send(flow,defaults)
    final = fields(response,"bridged_device_triggers")
    check(set(final)=={"devices"} and sorted(final["devices"]["default"])==sorted(row["options"].get("devices",[])),
          "Bestaande apparaattriggers zouden veranderen. Wijziging gestopt.")
    return flow, {"devices":final["devices"]["default"]}

def checkpoint(p):
    DATA.mkdir(mode=0o700,parents=True,exist_ok=True)
    tag = time.strftime("%Y%m%d-%H%M%S", time.gmtime())+"-"+secrets.token_hex(4)
    path = DATA/(tag+".json")
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"w") as file:
        json.dump(p,file,ensure_ascii=False)
        file.flush()
        os.fsync(file.fileno())
    check(json.loads(path.read_text())==p)
    return tag

def verify(p,original,row,inventory):
    bid=p["bridge"]
    opts=row["options"]
    check(row["data"]==original["data"] and opts.get("mode")=="bridge")
    check(all(sorted(opts["filter"].get(k,[]))==sorted(v) for k,v in p["after"].items()))
    check(set(opts["filter"])<=set(p["after"]))
    for key in ("devices","entity_config"):
        check((opts.get(key) or None)==(original["options"].get(key) or None))
    live=inventory()
    check(not live["warnings"] and live["states_complete"] and selected(live,bid)==target_ids(p))

def execute(p, original, inventory, read=entry, send=post, save=checkpoint):
    bid=p["bridge"]
    check(original==read(bid),"Configuratie gewijzigd. Vernieuw eerst.")
    validate_entry(original,p)
    flow,last = prepare_flow(p,original,send)
    check(current_plan(inventory(),p)==p and read(bid)==original,
          "De selectie is gewijzigd sinds de controle. Vernieuw eerst.")
    tag=save(p)
    pending=DATA/"pending.json"
    expected=copy.deepcopy(original["options"])
    expected["filter"]=p["after"]
    expected.setdefault("devices",[])
    pending.write_text(json.dumps({"checkpoint":tag,"bridge":bid,
        "expected":settings_digest(original["data"],expected)}))
    try:
        result=send(flow,last)
        check(result.get("type")=="create_entry")
        for _ in range(12):
            row=read(bid)
            if row!=original:
                break
            time.sleep(1)
        verify(p,original,row,inventory)
        complete(p,tag)
        pending.unlink()
        return {"message":"Selectie opgeslagen en gecontroleerd.","checkpoint":tag}
    except Exception:
        raise Stop("Uitkomst onzeker. Verdere wijzigingen zijn geblokkeerd. Controleer HomeKit Bridge en herstelpunt "+tag+".") from None

def settings_digest(data,opts):
    import hashlib
    value=copy.deepcopy(opts)
    value["filter"]={k:sorted(v) for k,v in value.get("filter",{}).items() if v}
    if not value.get("entity_config"):
        value.pop("entity_config",None)
    return hashlib.sha256(json.dumps([data,value],sort_keys=True).encode()).hexdigest()

def recheck(inventory):
    pending=DATA/"pending.json"
    info=json.loads(pending.read_text())
    check(re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-f0-9]{8}",info["checkpoint"]))
    p=json.loads((DATA/(info["checkpoint"]+".json")).read_text())
    row=entry(p["bridge"])
    check(settings_digest(row["data"],row["options"])==info["expected"],
          "De opgeslagen instellingen wijken af. Controleer het herstelpunt en de bridge handmatig.")
    live=inventory()
    check(live["states_complete"] and not live["warnings"] and selected(live,p["bridge"])==target_ids(p),
          "Selectie nog niet bevestigd. Controleer de bridge handmatig.")
    complete(p,info["checkpoint"])
    pending.unlink()
    return {"message":"De verwachte selectie is bevestigd."}

def action(route, body, user, inventory):
    with LOCK:
        if route=="/api/recheck":
            return recheck(inventory)
        check(not (DATA/"pending.json").exists(), "Vorige wijziging nog niet geverifieerd. Controleer de bridge voordat je verdergaat.")
        now=time.monotonic()
        for token in list(PLANS):
            if PLANS[token][0]<now:
                del PLANS[token]
        if route=="/api/preview":
            if set(body)=={"bridge","restore","existing"}:
                p=restore_plan(inventory(),body["bridge"],body["restore"])
            elif set(body)=={"bridge","changes","existing"}:
                p=batch_plan(inventory(),body["bridge"],body["changes"])
            else:
                check(set(body)=={"bridge","entity","existing","operation"} and isinstance(body["entity"],str))
                p=plan(inventory(),body["bridge"],body["entity"],body["operation"])
            check(p["old"]==body["existing"],"Selectie veranderd. Vernieuw eerst.")
            row=entry(p["bridge"])
            validate_entry(row,p)
            token=secrets.token_urlsafe(32)
            check(len(PLANS)<32)
            PLANS[token]=(now+120,user,p,row)
            return {"token":token,"operation":p["operation"],"count":len(p["old"]),"label":p["label"],"entity":p["entity"],"bridge":p["name"],"changes":change_list(p),"target_count":len(target_ids(p))}
        check(route=="/api/apply" and ((
            set(body)=={"token","confirmed","confirm_remove"} and body["confirmed"] is True
        ) or (set(body) in ({"token","backup"},{"token","backup","confirm_remove"}) and body["backup"] is True)))
        check(isinstance(body["token"],str))
        item=PLANS.pop(body["token"],None)
        check(item and item[1]==user,"Controle verlopen. Bekijk de wijziging opnieuw.")
        removals=sorted(c["entity"] for c in change_list(item[2]) if c["operation"]=="remove")
        if "confirmed" in body:
            check(body["confirm_remove"]==removals,"Verwijderen is niet bevestigd.")
        elif removals:
            check(len(removals)==1 and body.get("confirm_remove")==removals[0],"Verwijderen is niet bevestigd.")
        return execute(item[2],item[3],inventory)

def latest():
    return max(DATA.glob("[0-9]*.json"),key=lambda f:f.stat().st_mtime_ns,default=None)
