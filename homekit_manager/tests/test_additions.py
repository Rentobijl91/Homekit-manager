import sys
import copy
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import additions as a
from server import snapshot

class AdditionTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        data=patch.object(a,"DATA",Path(temp.name))
        data.start()
        self.addCleanup(data.stop)
        self.row={"entry_id":"b","domain":"homekit","source":"user","data":{"port":21064},
                  "options":{"mode":"bridge","devices":["trigger"],"filter":{"include_entities":["light.old"]}}}
        self.calls=[]
        self.states=[{"entity_id":"light."+name,"state":"off"} for name in ("old","new","other")]

    def inv(self):
        return snapshot([self.row],self.states,[],[],[])

    def plan(self):
        return a.plan(self.inv(),"b","light.new")

    def send(self,flow,payload):
        self.calls.append(payload)
        def form(step,**fields):
            return dict(flow_id="test",type="form",step_id=step,data_schema=[dict(name=k,default=v) for k,v in fields.items()])
        if not flow:
            return form("init",mode="bridge",domains=["light"],include_exclude_mode="include")
        if "domains" in payload:
            return form("include",entities=["light.old"])
        if "entities" in payload:
            self.target=payload["entities"]
            return form("bridged_device_triggers",devices=["trigger"])
        self.assertTrue(a.latest().is_file())
        self.assertEqual(payload,{"devices":["trigger"]})
        self.row["options"]["filter"]["include_entities"]=self.target
        return {"type":"create_entry"}

    def run_change(self,send=None):
        return a.execute(self.plan(),copy.deepcopy(self.row),self.inv,lambda _:self.row,send or self.send)

    def test_exact_addition_and_checkpoint(self):
        self.run_change()
        self.assertEqual(self.target,["light.old","light.new"])
        self.assertFalse((a.DATA/"pending.json").exists())
        self.assertEqual(a.json.loads(a.latest().read_text())["old"],["light.old"])

    def test_reject_duplicate_missing_hidden(self):
        for eid in ["light.old","light.missing"]:
            with self.assertRaises(a.Stop):a.plan(self.inv(),"b",eid)
        for key in ["hidden","dedicated"]:
            inv=self.inv()
            next(e for e in inv["entities"] if e["id"]=="light.new")[key]=True
            with self.assertRaises(a.Stop):a.plan(inv,"b","light.new")

    def test_refuse_changed_defaults(self):
        def changed(flow,payload):
            result=self.send(flow,payload)
            if "domains" in payload:result["data_schema"][0]["default"]=[]
            return result
        with self.assertRaises(a.Stop):self.run_change(changed)
        self.assertEqual(len(self.calls),2)
        self.assertIsNone(a.latest())

    def test_exclusion(self):
        self.row["options"]["filter"]={"include_domains":["light"],"exclude_entities":["light.new","light.other"]}
        self.assertEqual(self.plan()["after"]["exclude_entities"],["light.other"])

    def test_failure_after_save_locks(self):
        def wrong(flow,payload):
            result=self.send(flow,payload)
            if "devices" in payload:self.target.append("light.other")
            return result
        with self.assertRaises(a.Stop):self.run_change(wrong)
        self.assertTrue((a.DATA/"pending.json").exists())
        with self.assertRaises(a.Stop):a.action("/api/preview",{},"who",self.inv)

    def test_conflict(self):
        def conflict(flow,payload):
            result=self.send(flow,payload)
            if "entities" in payload:self.row["options"]["devices"]=[]
            return result
        with self.assertRaises(a.Stop):self.run_change(conflict)
        self.assertIsNone(a.latest())

    def test_untrusted_or_expired(self):
        for body in [{"token":"bad","backup":True},{"token":"bad","backup":False},{"remove":["light.old"]}]:
            with self.assertRaises(a.Stop):a.action("/api/apply",body,"who",self.inv)

    def test_capacity(self):
        inv=self.inv()
        inv["bridges"][0]["device_triggers"]=149
        with self.assertRaises(a.Stop):a.plan(inv,"b","light.new")

    def test_delayed_confirmation(self):
        def late(flow,payload):
            result=self.send(flow,payload)
            if "devices" in payload:raise TimeoutError()
            return result
        with self.assertRaises(a.Stop):self.run_change(late)
        with patch.object(a,"entry",return_value=self.row):
            a.recheck(self.inv)
        self.assertFalse((a.DATA/"pending.json").exists())

    def test_climate_defaults_preserved(self):
        def climate(flow,payload):
            if "entities" in payload:
                self.target=payload["entities"]
                return dict(type="form",step_id="climate",data_schema=[dict(name="Room",default="thermostat")])
            if "Room" in payload:
                self.assertEqual(payload,{"Room":"thermostat"})
                return dict(type="form",step_id="bridged_device_triggers",data_schema=[dict(name="devices",default=["trigger"])])
            return self.send(flow,payload)
        self.run_change(climate)

    def test_roundtrip_legacy_point(self):
        self.run_change()
        path=a.latest()
        saved=a.json.loads(path.read_text())
        saved.pop("operation")
        path.write_text(a.json.dumps(saved))
        p=a.restore_plan(self.inv(),"b",path.stem)
        self.assertEqual(p["operation"],"remove")
        def remove(flow,payload):
            result=self.send(flow,payload)
            if "domains" in payload:result["data_schema"][0]["default"]=["light.old","light.new"]
            return result
        result=a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,remove)
        self.assertEqual(self.target,["light.old"])
        undo=a.restore_plan(self.inv(),"b",result["checkpoint"])
        self.assertEqual(undo["operation"],"add")
        a.execute(undo,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertEqual(self.target,["light.old","light.new"])

    def test_last_entity_and_unknown_action(self):
        for op in ("remove","delete"):
            with self.assertRaises(a.Stop):a.plan(self.inv(),"b","light.old",op)

    def test_refuse_wrong_bridge_and_multiple_changes(self):
        self.run_change()
        tag=a.latest().stem
        with self.assertRaises(a.Stop):a.restore_plan(self.inv(),"other",tag)
        self.target.append("light.other")
        with self.assertRaises(a.Stop):a.restore_plan(self.inv(),"b",tag)
        with self.assertRaises(a.Stop):a.restore_plan(self.inv(),"b","../pending")

    def test_remove_confirmation(self):
        self.run_change()
        with patch.object(a,"entry",return_value=self.row):
            preview=a.action("/api/preview",dict(bridge="b",entity="light.new",operation="remove",existing=["light.new","light.old"]),"user",self.inv)
            with self.assertRaises(a.Stop):a.action("/api/apply",dict(token=preview["token"],backup=True),"user",self.inv)

    def test_whole_domain_remove(self):
        self.row["options"]["filter"]={"include_domains":["light"]}
        p=a.plan(self.inv(),"b","light.new","remove")
        self.assertEqual(p["after"]["exclude_entities"],["light.new"])

    def test_last_of_type_does_not_expand_domain(self):
        self.row["options"]["filter"]["include_entities"].append("switch.a")
        self.states.append({"entity_id":"switch.a","state":"off"})
        p=a.plan(self.inv(),"b","switch.a","remove")
        def mixed(flow,payload):
            result=self.send(flow,payload)
            if not flow:result["data_schema"][1]["default"].append("switch")
            if "domains" in payload:self.assertEqual(payload["domains"],["light"])
            return result
        a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,mixed)
        self.assertEqual(self.target,["light.old"])

    def batch(self,*changes):
        return a.batch_plan(self.inv(),"b",[dict(entity="light."+eid,operation=op) for eid,op in changes])

    def test_batch_and_verified_room_suggestions(self):
        p=self.batch(("new","add"),("other","add"))
        self.assertEqual(a.target_ids(p),["light.new","light.old","light.other"])
        self.assertEqual(a.room_suggestions(self.inv()),[])
        result=a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertEqual(self.target,["light.old","light.new","light.other"])
        self.assertEqual({e["entity"] for e in a.room_suggestions(self.inv())},{"light.new","light.other"})
        undo=a.restore_plan(self.inv(),"b",result["checkpoint"])
        self.assertEqual(a.target_ids(undo),["light.old"])
        def remove(flow,payload):
            result=self.send(flow,payload)
            if "domains" in payload:result["data_schema"][0]["default"]=["light.old","light.new","light.other"]
            return result
        a.execute(undo,copy.deepcopy(self.row),self.inv,lambda _:self.row,remove)
        self.assertEqual(a.room_suggestions(self.inv()),[])

    def test_batch_mixed_same_bridge(self):
        self.row["options"]["filter"]["include_entities"]=["light.old","light.other"]
        p=self.batch(("new","add"),("old","remove"))
        self.assertEqual(p["after"]["include_entities"],["light.other","light.new"])
        self.assertEqual(a.target_ids(p),["light.new","light.other"])
        self.assertEqual(a.current_plan(self.inv(),p),p)

    def test_batch_refuses_empty_duplicates_capacity(self):
        self.row["options"]["filter"]["include_entities"]=["light.old","light.other"]
        for changes in [(("old","remove"),("other","remove")),(("new","add"),("new","add"))]:
            with self.assertRaises(a.Stop):self.batch(*changes)
        self.row["options"]["filter"]["include_entities"]=["light.old"]
        self.row["options"]["devices"]=[str(i) for i in range(148)]
        with self.assertRaises(a.Stop):self.batch(("new","add"),("other","add"))

    def test_batch_group_exclusions(self):
        self.row["options"]["filter"]={"include_domains":["light"],"exclude_entities":["light.new","light.other"]}
        p=self.batch(("new","add"),("other","add"))
        self.assertEqual(p["after"]["exclude_entities"],[])
        self.assertEqual(a.target_ids(p),["light.new","light.old","light.other"])

    def test_batch_removal_requires_exact_ack(self):
        self.row["options"]["filter"]["include_entities"]=["light.old","light.new","light.other"]
        with patch.object(a,"entry",return_value=self.row),patch.object(a,"execute") as execute:
            body=dict(bridge="b",existing=["light.new","light.old","light.other"],changes=[
                dict(entity="light.new",operation="remove"),dict(entity="light.other",operation="remove")])
            for ack in [[],["light.new"]]:
                review=a.action("/api/preview",body,"user",self.inv)
                with self.assertRaises(a.Stop):
                    a.action("/api/apply",dict(token=review["token"],confirmed=True,confirm_remove=ack),"user",self.inv)
            execute.assert_not_called()
            review=a.action("/api/preview",body,"user",self.inv)
            a.action("/api/apply",dict(token=review["token"],confirmed=True,confirm_remove=["light.new","light.other"]),"user",self.inv)
            execute.assert_called_once()

    def test_unverified_room_suggestions_are_not_shown(self):
        p=self.batch(("new","add"),("other","add"))
        tag=a.checkpoint(p)
        self.row["options"]["filter"]["include_entities"]=p["after"]["include_entities"]
        self.assertEqual(a.room_suggestions(self.inv()),[])
        a.complete(p,tag)
        self.assertEqual(len(a.room_suggestions(self.inv())),2)

    def test_remove_explicit_missing_entity(self):
        # Seasonal accessory disabled/deleted in HA but left in the bridge.
        self.row["options"]["filter"]["include_entities"].append("light.kerstboom")
        inv=self.inv()
        e=next(e for e in inv["entities"] if e["id"]=="light.kerstboom")
        self.assertFalse(e["has_state"])
        self.assertEqual(e["bridges"],["b"])
        p=a.plan(inv,"b","light.kerstboom","remove")
        result=a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertEqual(self.target,["light.old"])
        self.assertTrue((a.DATA/(result["checkpoint"]+".verified")).exists())
        self.assertNotIn("light.kerstboom",a.selected(self.inv(),"b"))

    def test_remove_missing_entity_last_of_domain(self):
        self.row["options"]["filter"]["include_entities"].append("switch.kerstboom")
        p=a.plan(self.inv(),"b","switch.kerstboom","remove")
        # Newer HA versions omit both the ID and its now-empty domain.
        # The mocked form contains only light.old and the light domain.
        a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertEqual(self.calls[1]["domains"],["light"])
        self.assertEqual(self.target,["light.old"])

    def test_remove_hidden_explicit_entity(self):
        self.row["options"]["filter"]["include_entities"].append("light.new")
        inv=snapshot([self.row],self.states,[{"entity_id":"light.new","hidden_by":"user"}],[],[])
        p=a.plan(inv,"b","light.new","remove")
        self.assertEqual(a.target_ids(p),["light.old"])

    def test_remove_missing_batch_does_not_remove_other_missing_entity(self):
        self.row["options"]["filter"]["include_entities"].extend(["light.kerstboom","light.other_missing"])
        p=a.plan(self.inv(),"b","light.kerstboom","remove")
        # HA drops both missing IDs in defaults, but only one was approved.
        with self.assertRaises(a.Stop):
            a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertIsNone(a.latest())
        self.assertEqual(self.row["options"]["filter"]["include_entities"],
                         ["light.old","light.kerstboom","light.other_missing"])
        self.assertEqual(len(self.calls),2)
        p=self.batch(("kerstboom","remove"),("other_missing","remove"))
        a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertEqual(self.target,["light.old"])

    def test_missing_retained_domain_still_protected(self):
        self.row["options"]["filter"]["include_entities"].extend(["switch.missing","light.new"])
        p=a.plan(self.inv(),"b","light.new","remove")
        with self.assertRaises(a.Stop):
            a.execute(p,copy.deepcopy(self.row),self.inv,lambda _:self.row,self.send)
        self.assertIsNone(a.latest())
        self.assertEqual(len(self.calls),1)

    def test_cannot_remove_last_missing_explicit_entity(self):
        self.row["options"]["filter"]["include_entities"]=["light.missing"]
        with self.assertRaises(a.Stop):
            a.plan(self.inv(),"b","light.missing","remove")

    def test_unavailable_can_remove_but_cannot_add(self):
        self.states[1]["state"]="unavailable"
        with self.assertRaises(a.Stop):
            a.plan(self.inv(),"b","light.new","add")
        self.row["options"]["filter"]["include_entities"].append("light.new")
        self.assertEqual(a.target_ids(a.plan(self.inv(),"b","light.new","remove")),["light.old"])

    def test_missing_group_selection_not_editable(self):
        self.row["options"]["filter"]={"include_domains":["light"]}
        inv=self.inv()
        e=next(e for e in inv["entities"] if e["id"]=="light.new")
        e["has_state"]=False
        with self.assertRaises(a.Stop):
            a.plan(inv,"b","light.new","remove")
