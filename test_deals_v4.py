import unittest
from day import reserve_external

class QueueTests(unittest.TestCase):
    def test_reserved_names(self):
        now=20000000
        cfg={"fees":{"csfloat":.02},"withdraw_fees":{"csfloat":.025},
             "filters":{"max_price":100},"float_confirm_min_usd":2}
        items=[f"Item {i} (Field-Tested)" for i in range(6)]
        checks={n:[((2,True,2,4,0),[6,.17,500,[],"id"])] for n in items}
        rows=[[now-12*86400,10,.23,i] for i in range(80)]
        sales={n:rows+[[now-j*86400,10,.17,j+100] for j in (1,2)] for n in items}
        sales[items[0]][-1][0]=now-86400
        sales[items[1]][-1][3]=500
        due=["pattern"]+items
        actual,pins=reserve_external(due,items,checks,sales,{},now,{items[2]:now+5},cfg)
        self.assertEqual(pins,items[3:5])
        self.assertEqual([actual[0],actual[5]],pins)
        self.assertEqual(actual[1],"pattern")
        self.assertCountEqual(due,actual)

    def test_external_retry_and_quota_order(self):
        names = ["retry","b","a","unstable"]
        checks = {n:[((2 if n=="a" else 1,True,0,3,7,"unstable" if n=="unstable" else "weekly"),
                      [10,.17,22,[],1,"Market.CSGO"])] for n in names}
        original = ["pattern"]+list("cdef")+names
        order,pins = reserve_external(original,names,checks,{}, {},10,{"retry":11},{})
        self.assertEqual(pins,["a","b"])
        self.assertEqual(order[:6],["a","pattern","c","d","e","b"])
        self.assertCountEqual(original,order)

    def test_observations(self):
        import external_audit as audit
        state={}
        audit.record(state,100,{"lis":5})
        self.assertEqual(audit.record(state,220,{"lis":0})["lis"]["age_seconds"],120)
        item=dict(attempted=True,updated=True,offers=[[10,.17,22,"1",key] for key in ("Lis-Skins","Market.CSGO")])
        for now in (100,200,604901):
            audit.measure(state,now,{"x":item}, {}, {}, {}, {}, ["x"], ["x","pattern"], {"pattern","other"},["pattern","other","x"])
        week=state["external_week"]
        self.assertEqual(week["rounds"],2)
        self.assertEqual(week["totals"]["queue"]["displaced_patterns"],2)
        self.assertEqual(week["per100"]["Lis-Skins"]["new_prices"],0)
        for key in ("Lis-Skins","Market.CSGO"):
            self.assertEqual(week["totals"][key]["requests"],2)
