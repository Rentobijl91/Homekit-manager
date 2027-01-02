"""HomeKit Manager: reviewed additions through Home Assistant."""
import additions
import argparse
import fnmatch
import json
import os
import time
from urllib.error import HTTPError, URLError
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
VERSION = "0.3.2"
FILTER_KEYS = ("include_domains", "include_entity_globs", "include_entities",
               "exclude_domains", "exclude_entity_globs", "exclude_entities")
DOMAINS = set("alarm_control_panel automation binary_sensor button camera climate cover device_tracker fan humidifier input_boolean input_button input_select lawn_mower light lock media_player person remote scene script select sensor switch vacuum valve water_heater".split())
SENSOR_CLASSES = set("temperature humidity gas pm10 pm25 nitrogen_dioxide ozone sulphur_dioxide volatile_organic_compounds carbon_monoxide carbon_dioxide illuminance".split())

def strings(value):
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []

def mapping(value):
    return value if isinstance(value, dict) else {}

def records(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []

def name_text(*values):
    return next((str(v) for v in values if isinstance(v, (str, int, float)) and str(v).strip()), "Onbekend")

def safe_key(value):
    return value if isinstance(value, str) else None

def filter_config(raw):
    raw = mapping(raw)
    return {key: strings(raw.get(key)) for key in FILTER_KEYS}

def matches_filter(entity_id, conf, hidden=False):
    """Match documented HA filter precedence, including explicit hidden overrides."""
    domain = entity_id.split(".", 1)[0]
    inc = entity_id in conf["include_entities"]
    exc = entity_id in conf["exclude_entities"]
    ig = any(fnmatch.fnmatchcase(entity_id, glob) for glob in conf["include_entity_globs"])
    eg = any(fnmatch.fnmatchcase(entity_id, glob) for glob in conf["exclude_entity_globs"])
    ide = domain in conf["include_domains"]
    ede = domain in conf["exclude_domains"]
    if hidden and not (inc or ig):
        return False
    if conf["include_domains"] or conf["include_entity_globs"]:
        return inc or (not exc and (ig or (not eg and ide and not ede)))
    if conf["exclude_domains"] or conf["exclude_entity_globs"]:
        return inc or (not exc and not ede and not eg)
    if conf["include_entities"]:
        return inc
    if conf["exclude_entities"]:
        return not exc
    return True

def compatibility(eid, attrs):
    domain = eid.split(".", 1)[0]
    cls = attrs.get("device_class")
    if domain not in DOMAINS:
        return False
    if domain == "sensor":
        return (isinstance(cls, str) and cls in SENSOR_CLASSES) or any(k in eid for k in ("co2", "pm10", "pm25", "gas")) or attrs.get("unit_of_measurement") in ("lx", "lm")
    return True

def accessory_only(eid, attrs):
    domain = eid.split(".", 1)[0]
    return domain in ("camera", "lock") or (domain == "media_player" and attrs.get("device_class") in ("tv", "receiver")) or (domain == "remote" and bool(attrs.get("activity_list")))

def display_name(eid, attrs, reg, dev):
    for value in (attrs.get("friendly_name"), reg.get("name"), reg.get("original_name")):
        if isinstance(value, (str, int, float)) and str(value).strip() and value != eid:
            return str(value).strip()
    label = eid.partition(".")[2].replace("_", " ").strip()
    device = dev.get("name_by_user")
    if device and eid.startswith(("binary_sensor.", "light.", "cover.", "climate.")):
        return name_text(device, label)
    return label[:1].upper() + label[1:] if label else eid

def snapshot(entries, states, entities, devices, areas, states_complete=True, warnings=None):
    area_map = {a["id"]: name_text(a.get("name"), "Onbekende ruimte") for a in records(areas) if isinstance(a.get("id"), str)}
    device_map = {d["id"]: d for d in records(devices) if isinstance(d.get("id"), str)}
    registry = {e["entity_id"]: e for e in records(entities) if isinstance(e.get("entity_id"), str)}
    bridges = []
    explicit = set()
    for entry in records(entries):
        if entry.get("domain") != "homekit" or entry.get("source") == "ignore":
            continue
        data = mapping(entry.get("data"))
        opts = mapping(entry.get("options"))
        # Options override legacy data. Never serialize the raw config entry.
        conf = filter_config(opts.get("filter", data.get("filter", {})))
        explicit.update(conf["include_entities"])
        mode = opts.get("mode", data.get("mode", "bridge"))
        bridges.append({
            "id": name_text(entry.get("entry_id"), "homekit"),
            "name": name_text(data.get("name"), entry.get("title"), "HomeKit"),
            "mode": mode,
            "source": "yaml" if entry.get("source") == "import" else "ui",
            "port": data.get("port"),
            "disabled": bool(entry.get("disabled_by")),
            "filter": conf,
            "exclude_accessory_mode": bool(data.get("exclude_accessory_mode", False)),
            "device_triggers": len(strings(opts.get("devices", data.get("devices", [])))),
        })
    state_map = {s["entity_id"]: s for s in records(states) if isinstance(s.get("entity_id"), str)}
    result = []
    registry_only = {eid for eid, rec in registry.items() if not rec.get("disabled_by")} if not states_complete else set()
    for eid in sorted(set(state_map) | explicit | registry_only):
        state = state_map.get(eid, {})
        attrs = mapping(state.get("attributes"))
        reg = registry.get(eid, {})
        dev = device_map.get(safe_key(reg.get("device_id")), {})
        if not state:
            attrs = {"device_class": reg.get("device_class") or reg.get("original_device_class")}
        hidden = bool(reg.get("hidden_by") or reg.get("entity_category"))
        candidate = compatibility(eid, attrs)
        if not candidate and eid not in explicit:
            continue
        dedicated = accessory_only(eid, attrs)
        active = []
        for b in bridges:
            if b["disabled"]:
                continue
            if matches_filter(eid, b["filter"], hidden) and (candidate or eid in b["filter"]["include_entities"]):
                if b["mode"] == "bridge" and b["exclude_accessory_mode"] and dedicated:
                    continue
                active.append(b["id"])
        result.append({
            "id": eid, "name": display_name(eid, attrs, reg, dev),
            "domain": eid.split(".", 1)[0], "area": area_map.get(safe_key(reg.get("area_id")) or safe_key(dev.get("area_id")), "Zonder ruimte"),
            "integration": name_text(reg.get("platform"), "onbekend"),
            "hidden": hidden, "candidate": candidate, "dedicated": dedicated,
            "available": None if state.get("state") in (None, "unknown", "") else state["state"] != "unavailable",
            "has_state": bool(state), "bridges": active,
        })
    return {"version": VERSION, "demo": False, "bridges": bridges, "entities": result, "states_complete": states_complete, "warnings": warnings or []}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class InventoryError(Exception):
    """Public-safe error: fixed stage and error code, no registry data or token."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message

def read_storage(root, name, key):
    # Atomic HA storage writes are normally safe; retry briefly if a file is being replaced.
    p = root / ".storage" / name
    for attempt in range(2):
        try:
            with p.open(encoding="utf-8") as f:
                data = json.load(f)
            result = data["data"][key]
            if not isinstance(result, list):
                raise ValueError("unexpected registry schema")
            return result
        except (FileNotFoundError, json.JSONDecodeError):
            if attempt:
                raise
            time.sleep(.15)

def error_code(exc):
    if isinstance(exc, HTTPError):
        return "HTTP-" + str(exc.code)
    if isinstance(exc, FileNotFoundError):
        return "BESTAND-ONTBREEKT"
    if isinstance(exc, PermissionError):
        return "GEEN-TOEGANG"
    if isinstance(exc, (TimeoutError, URLError)):
        return "VERBINDING"
    if isinstance(exc, (ValueError, KeyError, TypeError)):
        return "FORMAAT"
    return "ONBEKEND"

def load_states():
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise InventoryError("HA-TOKEN", "Geen Supervisor-token beschikbaar.")
    req = Request("http://supervisor/core/api/states", headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"})
    with build_opener(NoRedirect()).open(req, timeout=8) as res:
        states = json.load(res)
    if not isinstance(states, list) or not any(isinstance(s, dict) and s.get("entity_id") for s in states):
        raise ValueError("unexpected states schema")
    return states

def load_live(root=None, states_loader=load_states):
    # The supported mount defaults to /homeassistant. A legacy /config mount
    # is accepted only if it actually contains the Core config entry registry.
    if root is None:
        candidates = [Path("/homeassistant"), Path("/config")]
        root = next((p for p in candidates if (p / ".storage" / "core.config_entries").is_file()), candidates[0])
    try:
        entries = read_storage(root, "core.config_entries", "entries")
    except Exception as exc:
        code = "HK-CONFIG-" + error_code(exc)
        raise InventoryError(code, "HomeKit-configuratie kon niet worden gelezen.") from None
    warnings = []
    def optional_registry(name, key, label):
        try:
            return read_storage(root, name, key)
        except Exception as exc:
            code = "HK-" + key.upper() + "-" + error_code(exc)
            warnings.append(f"{label} niet beschikbaar ({code}).")
            return []
    entities = optional_registry("core.entity_registry", "entities", "Entiteitsregister")
    devices = optional_registry("core.device_registry", "devices", "Apparaatregister")
    areas = optional_registry("core.area_registry", "areas", "Ruimteregister")
    states_complete = True
    try:
        for attempt in range(2):
            try:
                states = states_loader()
                break
            except (TimeoutError, URLError) as exc:
                if attempt or isinstance(exc, HTTPError) and exc.code < 500:
                    raise
                time.sleep(.4)
    except Exception as exc:
        code = exc.code if isinstance(exc, InventoryError) else "HA-STATES-" + error_code(exc)
        warnings.append(f"Geen actuele statussen ({code}). Je ziet de opgeslagen selectie. Vernieuw om opnieuw te verbinden.")
        states, states_complete = [], False
    if not states_complete and not entities:
        raise InventoryError("HK-INVENTARIS", "Zowel actuele entiteiten als het entiteitsregister zijn niet beschikbaar. " + " ".join(warnings))
    try:
        result = snapshot(entries, states, entities, devices, areas, states_complete, warnings)
    except Exception as exc:
        raise InventoryError("HK-VERWERKING-" + error_code(exc), "HomeKit-inventaris kon niet worden verwerkt.") from None
    for warning in warnings:
        print("HomeKit Manager:", warning, flush=True)
    print(f"HomeKit Manager: {len(result['bridges'])} bridges, {len(result['entities'])} entiteiten geladen.", flush=True)
    return result

def demo_data():
    rows = [
        ("light.woonkamer", "Woonkamerverlichting", "Woonkamer", "hue"),
        ("climate.woonkamer", "Thermostaat woonkamer", "Woonkamer", "tado"),
        ("scene.tv_kijken", "TV kijken", "Woonkamer", "homeassistant"),
        ("media_player.samsung_frame", "Samsung Frame", "Woonkamer", "samsungtv"),
        ("light.logeerkamer", "Logeerkamer", "Logeerkamer", "hue"),
        ("cover.slaapkamer", "Vouwgordijn slaapkamer", "Slaapkamer", "zha"),
        ("light.slaapkamer", "Slaapkamerverlichting", "Slaapkamer", "hue"),
        ("climate.slaapkamer", "Thermostaat slaapkamer", "Slaapkamer", "tado"),
        ("alarm_control_panel.alarmo", "Alarmo", "Hal", "alarmo"),
        ("camera.reolink_deurbel", "Reolink deurbel", "Hal", "reolink"),
        ("input_boolean.vakantiemodus", "Vakantiemodus", "Hal", "input_boolean"),
        ("light.veranda", "Verandaverlichting", "Tuin", "hue"),
        ("light.tuinspot", "Tuinspot", "Tuin", "shelly"),
        ("light.tuin", "Tuinverlichting", "Tuin", "hue"),
        ("sensor.buitentemperatuur", "Buitentemperatuur", "Garage", "intergas"),
    ]
    first = [r[0] for i,r in enumerate(rows) if i not in (2,3,7,9,10,12,14)]
    entries = [
        {"domain":"homekit","entry_id":"demo-bridge","source":"user","data":{"name":"Woning","port":21063,"exclude_accessory_mode":True},"options":{"mode":"bridge","filter":{"include_entities":first}}},
        {"domain":"homekit","entry_id":"demo-camera","source":"user","data":{"name":"Reolink deurbel","port":21064},"options":{"mode":"accessory","filter":{"include_entities":[rows[9][0]]}}},
        {"domain":"homekit","entry_id":"demo-tv","source":"user","data":{"name":"Samsung Frame","port":21065},"options":{"mode":"accessory","filter":{"include_entities":[rows[3][0]]}}},
    ]
    states = [{"entity_id": eid, "state":"on","attributes":{"friendly_name":name, "device_class":"tv" if eid.startswith("media_player.") else "temperature" if eid.startswith("sensor.") else ""}} for eid,name,area,platform in rows]
    registry = [{"entity_id": eid,"area_id":area,"platform":platform} for eid,name,area,platform in rows]
    areas = [{"id": area,"name":area} for area in sorted({r[2] for r in rows})]
    result = snapshot(entries, states, registry, [], areas)
    result["demo"] = True
    return result

class Handler(BaseHTTPRequestHandler):
    demo = False
    def allowed(self):
        return self.client_address[0] == ("127.0.0.1" if self.demo else "172.30.32.2")
    def reply(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)
    def json_reply(self, payload, status=200):
        self.reply(json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)
    def do_GET(self):
        if not self.allowed():
            self.json_reply({"error":"Alleen via Home Assistant Ingress."}, 403)
            return
        path = urlsplit(self.path).path
        if path == "/api/inventory":
            try:
                data=demo_data() if self.demo else load_live()
                data["history"]=[] if self.demo else additions.history()
                data["checkpoint"]=not self.demo and bool(additions.latest())
                data["pending"]=not self.demo and (additions.DATA/"pending.json").exists()
                data["room_suggestions"]=[] if self.demo else additions.room_suggestions(data)
                self.json_reply(data)
            except InventoryError as exc:
                print(f"HomeKit Manager: {exc.code} - {exc.message}", flush=True)
                self.json_reply({"error": exc.message, "code": exc.code}, 503)
            except Exception as exc:
                code = "HK-ALGEMEEN-" + error_code(exc)
                print("HomeKit Manager: " + code, flush=True)
                self.json_reply({"error": "Onverwachte fout bij het uitlezen.", "code": code}, 503)
            return
        if path == "/api/checkpoint" and not self.demo and self.headers.get("X-Remote-User-Id"):
            latest=additions.latest()
            if latest:
                self.json_reply(json.loads(latest.read_text()))
                return
        if path == "/health":
            self.json_reply({"status":"ok"})
            return
        if path == "/icon.png":
            self.reply((ROOT / "icon.png").read_bytes(), "image/png")
            return
        files = {"/":("index.html","text/html"),"/index.html":("index.html","text/html"),
                 "/style.css":("style.css","text/css"),"/app.js":("app.js","text/javascript")}
        if path not in files:
            self.json_reply({"error":"Niet gevonden"}, 404)
            return
        name, typ = files[path]
        self.reply((ROOT / "web" / name).read_bytes(), typ + "; charset=utf-8")
    def do_POST(self):
        user=self.headers.get("X-Remote-User-Id")
        if (self.demo or not self.allowed() or not user or self.path not in ("/api/preview","/api/apply","/api/recheck")
            or self.headers.get("X-HomeKit-Manager")!="review" or self.headers.get_content_type()!="application/json"
            or self.headers.get("Sec-Fetch-Site","same-origin")!="same-origin"):
            self.json_reply({"error":"Alleen via aangemelde Home Assistant Ingress."},403)
            return
        try:
            length=int(self.headers.get("Content-Length","0"))
            additions.check(0<length<=65536)
            body=json.loads(self.rfile.read(length))
            additions.check(isinstance(body,dict))
            result=additions.action(self.path,body,user,load_live)
        except additions.Stop as exc:
            self.json_reply({"error":str(exc)},409)
        except Exception as exc:
            code=error_code(exc)
            print("Controle mislukt:",code,flush=True)
            self.json_reply({"error":"Controle afgebroken ("+code+"). Vernieuw de inventaris."},503)
        else:
            self.json_reply(result)
    def log_message(self, fmt, *args):
        # Do not log request paths/headers, tokens, or entity information.
        pass

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="Local demonstration with fictional data, no HA access")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()
    Handler.demo = args.demo
    bind = "127.0.0.1" if args.demo else "0.0.0.0"
    print(f"HomeKit Manager v{VERSION}: {'demo' if args.demo else 'ingress'} listening on {args.port}", flush=True)
    ThreadingHTTPServer((bind, args.port), Handler).serve_forever()
