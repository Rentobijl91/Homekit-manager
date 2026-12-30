"""HomeKit Manager v0.1: read-only local inventory; no HA mutation routes."""
import argparse
import fnmatch
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
FILTER_KEYS = ("include_domains", "include_entity_globs", "include_entities",
               "exclude_domains", "exclude_entity_globs", "exclude_entities")
DOMAINS = set("alarm_control_panel automation binary_sensor button camera climate cover device_tracker fan humidifier input_boolean input_button input_select lawn_mower light lock media_player person remote scene script select sensor switch vacuum valve water_heater".split())
SENSOR_CLASSES = set("temperature humidity gas pm10 pm25 nitrogen_dioxide ozone sulphur_dioxide volatile_organic_compounds carbon_monoxide carbon_dioxide illuminance".split())

def strings(value):
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []

def mapping(value):
    return value if isinstance(value, dict) else {}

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
        return cls in SENSOR_CLASSES or any(k in eid for k in ("co2", "pm10", "pm25", "gas")) or attrs.get("unit_of_measurement") in ("lx", "lm")
    return True

def accessory_only(eid, attrs):
    domain = eid.split(".", 1)[0]
    return domain in ("camera", "lock") or (domain == "media_player" and attrs.get("device_class") in ("tv", "receiver")) or (domain == "remote" and bool(attrs.get("activity_list")))

def snapshot(entries, states, entities, devices, areas):
    area_map = {a["id"]: a.get("name", "Onbekende ruimte") for a in areas if "id" in a}
    device_map = {d["id"]: d for d in devices if "id" in d}
    registry = {e["entity_id"]: e for e in entities if "entity_id" in e}
    bridges = []
    explicit = set()
    for entry in entries:
        if entry.get("domain") != "homekit" or entry.get("source") == "ignore":
            continue
        data = mapping(entry.get("data"))
        opts = mapping(entry.get("options"))
        # Options override legacy data. Never serialize the raw config entry.
        conf = filter_config(opts.get("filter", data.get("filter", {})))
        explicit.update(conf["include_entities"])
        mode = opts.get("mode", data.get("mode", "bridge"))
        bridges.append({
            "id": entry.get("entry_id", ""),
            "name": data.get("name") or entry.get("title") or "HomeKit",
            "mode": mode,
            "source": "yaml" if entry.get("source") == "import" else "ui",
            "port": data.get("port"),
            "disabled": bool(entry.get("disabled_by")),
            "filter": conf,
            "exclude_accessory_mode": bool(data.get("exclude_accessory_mode", False)),
            "device_triggers": len(strings(opts.get("devices", data.get("devices", [])))),
        })
    state_map = {s["entity_id"]: s for s in states if isinstance(s.get("entity_id"), str)}
    result = []
    for eid in sorted(set(state_map) | explicit):
        state = state_map.get(eid, {})
        attrs = mapping(state.get("attributes"))
        reg = registry.get(eid, {})
        dev = device_map.get(reg.get("device_id"), {})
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
            "id": eid, "name": attrs.get("friendly_name") or reg.get("name") or reg.get("original_name") or eid,
            "domain": eid.split(".", 1)[0], "area": area_map.get(reg.get("area_id") or dev.get("area_id"), "Zonder ruimte"),
            "integration": reg.get("platform") or "onbekend",
            "hidden": hidden, "candidate": candidate, "dedicated": dedicated,
            "available": bool(state) and state.get("state") not in ("unavailable", "unknown"),
            "has_state": bool(state), "bridges": active,
        })
    return {"version": "0.1.0", "demo": False, "bridges": bridges, "entities": result}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def load_live():
    def read_storage(name, key):
        p = Path("/homeassistant/.storage") / name
        with p.open(encoding="utf-8") as f:
            return json.load(f)["data"][key]
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        raise RuntimeError("Geen Supervisor-verbinding beschikbaar.")
    req = Request("http://supervisor/core/api/states", headers={"Authorization": f"Bearer {token}"})
    with build_opener(NoRedirect()).open(req, timeout=12) as res:
        states = json.load(res)
    return snapshot(read_storage("core.config_entries", "entries"), states,
                    read_storage("core.entity_registry", "entities"),
                    read_storage("core.device_registry", "devices"),
                    read_storage("core.area_registry", "areas"))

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
                self.json_reply(demo_data() if self.demo else load_live())
            except Exception:
                # Exceptions may contain internal configuration detail: never disclose it.
                self.json_reply({"error":"Uitlezen mislukt. Controleer of Home Assistant actief is en de app toegang heeft tot de configuratiemap. Probeer opnieuw."}, 503)
            return
        if path == "/health":
            self.json_reply({"status":"ok"})
            return
        files = {"/":("index.html","text/html"),"/index.html":("index.html","text/html"),
                 "/style.css":("style.css","text/css"),"/app.js":("app.js","text/javascript")}
        if path not in files:
            self.json_reply({"error":"Niet gevonden"}, 404)
            return
        name, typ = files[path]
        self.reply((ROOT / "web" / name).read_bytes(), typ + "; charset=utf-8")
    def do_POST(self):
        self.json_reply({"error":"Deze versie wijzigt niets."}, 405)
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
    print(f"HomeKit Manager v0.1.0: {'demo' if args.demo else 'read-only ingress'} listening on {args.port}", flush=True)
    ThreadingHTTPServer((bind, args.port), Handler).serve_forever()
