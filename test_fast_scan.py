import json
import unittest
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
import sources, fast_scan, cf_trial, cfround

N="AK-47 | Redline (Field-Tested)"
CFG=dict(filters=dict(max_price=300),csfloat_liquid_search=True,csfloat_scan_min_usd=.5,
         float_buy_floor=.5,float_confirm_min_usd=2,float_confirm_min_roi=.048)
MR=dict(tag="most_recent",sort_by="most_recent",resume=True)
HD=dict(tag="highest_discount",sort_by="highest_discount",category=1)
def result(price=1900,left=100):
    row=dict(id=12,price=price,item=dict(market_hash_name=N,float_value=.21,paint_seed=111))
    return json.dumps(dict(data=[row],cursor='next')),{'x-ratelimit-remaining':str(left)}

class TestFast(unittest.TestCase):
    def setUp(self):
        self.fast=fast_scan.Scan({},10)
        self.enterContext(patch('time.sleep'))
    def run_plan(self,jobs,replies):
        with patch.object(sources,'http_get',side_effect=replies) as get:
            lots,info=sources.csfloat_lots(jobs,'test',reserve=40,max_requests=len(jobs),
                                          fast=self.fast,require_quota=True,log=lambda *_:None)
        self.urls=[parse_qs(urlsplit(c.args[0]).query) for c in get.call_args_list]
        return lots,info
    def test_early_verification(self):
        self.fast.bands[N]=[(.20,.22,2000)]
        lots,info=self.run_plan([MR,HD,MR],[result(),result(1800),result()])
        self.assertEqual([q["sort_by"][0] for q in self.urls],["most_recent","lowest_price","highest_discount"])
        self.assertEqual(lots[N][0][0],18)
        p=info["pages_audit"]
        self.assertEqual((p[1]["actual"],p[1]["expected"]),(1800,1900))
        self.assertEqual(p[0]["shortlist"],["12"])
        self.assertEqual(p[1]["method"],"fast_verify")
        self.assertEqual(p[2]["new_ids"],["12"])
    def test_changes(self):
        _,info=self.run_plan([HD]*4,[result(),result(),result(1800),result(1900)])
        p=info["pages_audit"]
        self.assertEqual([a["new_ids"] for a in p],[["12"],[],[],[]])
        self.assertEqual([a["dropped_from"] for a in p],[{},{},{"12":1900},{}])
        self.assertEqual(self.fast.summary(info)["drops"],1)
    def test_retry(self):
        _,info=self.run_plan([MR,HD,MR,MR],[result(),TimeoutError(),result(),result()])
        self.assertEqual(len(self.urls),4)
        self.assertEqual(info["attempted"],4)
        self.assertEqual(info["requests"],3)
        self.assertEqual(info["request_errors"][0]["status"],"retry")
        self.assertTrue(info["pages_audit"][0]["first"])
        self.assertFalse(info["pages_audit"][-1]["first"])
        self.assertEqual(self.urls[1],self.urls[2])
    def test_limits(self):
        for left,error in [(41,TimeoutError()),(100,sources.RateLimited())]:
            _,info=self.run_plan([MR,HD,MR],[result(left=left),error])
            self.assertEqual(len(self.urls),2)
            self.assertEqual(info["requests"],1)
            self.assertFalse(self.fast.retries)
    def test_precomputed_and_wide(self):
        t=1800000000
        rows=[[t-i*10000-5,40,.199+i/100000,i,0] for i in range(100)]
        rows += [[t-i*11000-6,30,.31+i/100000,i+400,0] for i in range(90)]
        plan=cf_trial.liquid_plan(CFG,{N},{},{N:rows},{},t,8,0,fast=self.fast)
        self.assertTrue(any(lo<.21<hi for lo,hi,c in self.fast.bands[N]))
        self.assertTrue(any(lo<.31<hi for lo,hi,c in self.fast.bands[N]))
        wide=plan[3]
        base=cf_trial.liquid_plan(CFG,{N},{},{N:rows},{},t,4,1,fast=self.fast)[3]
        self.assertEqual(wide["max_price"],base["max_price"])
        self.assertLess(wide["min_float"],wide["_window"][0])
        self.assertGreater(wide["max_float"],wide["_window"][1])
        self.assertNotIn("min_float",base)
        _,info=self.run_plan([wide,base],[result(),result()])
        self.assertEqual([p["method"] for p in info["pages_audit"]],["float_target_wide","float_target_price"])
        self.assertFalse(any("_window" in q for q in self.urls))
        self.assertEqual(info["pages_audit"][0]["window"],wide["_window"])
        self.assertEqual(info["pages_audit"][1]["cap"],base["max_price"])
    def test_refresh_budget(self):
        import day,day_clock,time
        quota=day_clock.Quota(40)
        self.fast.refresh=True
        state={}
        with patch.object(sources,"http_get",side_effect=[result(left=120-i) for i in range(16)]) as get:
            lots,info=cfround.run(CFG,"",set(),set(),{},lambda _:1,{},90,state,log=lambda *_:None,
                                  max_requests=16,reserve=quota,fast=self.fast)
            self.assertEqual(get.call_count,15)
            day.refresh_front(CFG,lots,info,quota,16,time.time()+60,self.fast)
            self.assertEqual(get.call_count,16)
            self.assertNotIn('cursor=',get.call_args.args[0])
            day.keep_scan(state,info,lots,CFG,self.fast)
            self.assertEqual(info["fast_scan"]["first"],2)
            self.assertEqual(len(state["fast_pages"]),1)
            self.assertEqual(info["liquid_scan"]["actual"]["most_recent"],16)
