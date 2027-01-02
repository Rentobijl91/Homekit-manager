import sys
import unittest
import tempfile
import json
from urllib.error import URLError
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import filter_config, matches_filter, snapshot, demo_data, load_live, InventoryError

class FilterTests(unittest.TestCase):
    def f(self, eid, hidden=False, **filters):
        return matches_filter(eid,filter_config(filters),hidden)
    def test_empty(self):
        self.assertTrue(self.f("light.a"))
        self.assertFalse(self.f("light.a", True))
    def test_inclusion(self):
        self.assertTrue(self.f("light.a",include_domains=["light"]))
        self.assertFalse(self.f("switch.a",include_domains=["light"]))
        self.assertTrue(self.f("sensor.a",True,include_entities=["sensor.a"]))
        self.assertTrue(self.f("sensor.a",True,include_entity_globs=["sensor.*"]))
    def test_exclude_priority(self):
        self.assertFalse(self.f("light.a",include_domains=["light"],exclude_entities=["light.a"]))
        self.assertTrue(self.f("light.a",include_domains=["light"],exclude_entities=["light.a"],include_entities=["light.a"]))
        self.assertFalse(self.f("light.a",exclude_domains=["light"]))
        self.assertTrue(self.f("light.a",exclude_domains=["light"],include_entities=["light.a"]))
        self.assertFalse(self.f("light.a",include_domains=["light"],exclude_entity_globs=["light.*"]))
        self.assertTrue(self.f("light.a",include_entity_globs=["light.*"],exclude_domains=["light"]))
    def test_demo(self):
        d=demo_data()
        self.assertTrue(d["demo"])
        self.assertEqual(len(d["bridges"]),3)
        self.assertTrue(any(e["id"]=="camera.reolink_deurbel" and e["bridges"]==["demo-camera"] for e in d["entities"]))
    def test_privacy_and_registry(self):
        entries=[{"domain":"homekit","entry_id":"b","source":"user","data":{"name":"Woning","secret":"SECRET","exclude_accessory_mode":True},"options":{"mode":"bridge","filter":{"include_domains":["light"]},"entity_config":{"light.a":{"code":"SECRET"}}}},
                 {"domain":"unrelated","entry_id":"c","data":{"password":"SECRET"}}]
        states=[{"entity_id":"light.a","state":"on","attributes":{"friendly_name":"Keuken","secret":"SECRET"}}]
        d=snapshot(entries,states,[{"entity_id":"light.a","device_id":"d","platform":"hue"}],[{"id":"d","area_id":"a"}],[{"id":"a","name":"Keuken"}])
        self.assertEqual(d["entities"][0]["area"],"Keuken")
        self.assertEqual(d["entities"][0]["bridges"],["b"])
        self.assertNotIn("SECRET",str(d))
        self.assertNotIn("state",d["entities"][0])
    def test_missing_and_accessory(self):
        entries=[{"domain":"homekit","entry_id":"b","data":{"name":"Woning","exclude_accessory_mode":True},"options":{"mode":"bridge","filter":{"include_domains":["camera","light"],"include_entities":["light.missing"]}}}]
        states=[{"entity_id":"camera.a","state":"on","attributes":{}}]
        d=snapshot(entries,states,[],[],[])
        self.assertEqual(d["entities"][0]["bridges"],[])
        self.assertFalse(d["entities"][1]["has_state"])
        self.assertEqual(d["entities"][1]["bridges"],["b"])
class LiveInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        (self.root/".storage").mkdir()
        self.write("core.config_entries","entries",[{"domain":"homekit","entry_id":"bridge","data":{"name":"Test","filter":{"include_entities":["light.a"]}}}])
        self.write("core.entity_registry","entities",[{"entity_id":"light.a","name":"Lamp","platform":"hue","area_id":"a"}])
    def tearDown(self):
        self.temp.cleanup()
    def write(self, file, key, value):
        (self.root/".storage"/file).write_text(json.dumps({"data":{key:value}}))
    def test_optional_registries_missing(self):
        result=load_live(self.root,lambda:[{"entity_id":"light.a","state":"on","attributes":{"friendly_name":"Lamp"}}])
        self.assertEqual(len(result["bridges"]),1)
        self.assertEqual(result["entities"][0]["bridges"],["bridge"])
        self.assertEqual(len(result["warnings"]),2)
        self.assertTrue(result["states_complete"])
    def test_state_api_failure_falls_back_to_registry(self):
        def fail():raise URLError("internal test message")
        result=load_live(self.root,fail)
        self.assertFalse(result["states_complete"])
        self.assertEqual(result["entities"][0]["name"],"Lamp")
        self.assertEqual(result["entities"][0]["bridges"],["bridge"])
        self.assertIn("HA-STATES-VERBINDING",str(result["warnings"]))
        self.assertNotIn("internal test message",str(result))
    def test_status_distinctions(self):
        for value, expected in [(None,None),("unknown",None),("unavailable",False),("off",True)]:
            with self.subTest(value=value):
                states=[] if value is None else [{"entity_id":"light.a","state":value}]
                data=snapshot([{"domain":"homekit","data":{"filter":{"include_entities":["light.a"]}}}],states,[],[],[])
                self.assertIs(data["entities"][0]["available"],expected)

    def test_readable_fallback(self):
        data=snapshot([], [{"entity_id":"binary_sensor.garage_door","state":"off"}], [], [], [])
        self.assertEqual(data["entities"][0]["name"],"Garage door")

    def test_retry(self):
        attempts=[]
        def transient():
            attempts.append(1)
            if len(attempts)==1: raise TimeoutError()
            return [{"entity_id":"light.a","state":"on"}]
        self.assertTrue(load_live(self.root,transient)["states_complete"])
        self.assertEqual(len(attempts),2)

    def test_missing_config_is_diagnostic(self):
        (self.root/".storage"/"core.config_entries").unlink()
        with self.assertRaises(InventoryError) as err:
            load_live(self.root,lambda:[])
        self.assertEqual(err.exception.code,"HK-CONFIG-BESTAND-ONTBREEKT")
    def test_nonstring_names_and_device_classes(self):
        result=load_live(self.root,lambda:[{"entity_id":"light.a","state":"on","attributes":{"friendly_name":123}},{"entity_id":"sensor.test","state":"on","attributes":{"device_class":["unexpected"]}}])
        self.assertEqual(result["entities"][0]["name"],"123")
class DemoAssetsTests(unittest.TestCase):
    def test_icon_and_versioned_web_assets(self):
        import threading
        from http.server import HTTPServer
        from urllib.request import urlopen
        from server import Handler, VERSION

        class DemoHandler(Handler):
            demo = True

        with HTTPServer(("127.0.0.1", 0), DemoHandler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                with urlopen(base + "/") as response:
                    html = response.read().decode()
                    for asset in ("icon.png", "style.css", "app.js"):
                        self.assertIn(asset + "?v=" + VERSION, html)
                with urlopen(base + "/icon.png?v=" + VERSION) as response:
                    self.assertEqual(response.headers.get_content_type(), "image/png")
                    self.assertTrue(response.read().startswith(b"\x89PNG\r\n\x1a\n"))
                with urlopen(base + "/api/inventory") as response:
                    self.assertEqual(json.load(response)["version"], VERSION)
            finally:
                server.shutdown()
                thread.join(timeout=3)

if __name__=="__main__":unittest.main()
