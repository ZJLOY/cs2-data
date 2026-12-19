import time
from unittest import TestCase
from unittest.mock import patch
from datetime import datetime, timedelta

import day
import day_clock as clock
import harvest
import sources


class Continuous(TestCase):
    def test_week_without_user_settings(self):
        cfg={"continuous":True}
        monday=datetime(2026,12,14,tzinfo=clock.MSK)
        for k in range(7*48):
            now=monday+timedelta(minutes=k*30)
            self.assertEqual(clock.route(now,cfg),"day")
            self.assertTrue(clock.due(now,cfg,{"day_started":now.timestamp()-1800}))
            self.assertFalse(clock.due(now,cfg,{"day_started":now.timestamp()-100}))
            self.assertTrue(clock.night_due(now,cfg,{"night_started":1}))

    def test_live_config_before_14(self):
        now=datetime(2026,12,17,13,5,tzinfo=clock.MSK)
        self.assertEqual(clock.route(now,day.CFG),"day")
        self.assertTrue(day.CFG["continuous"])
        self.assertTrue(harvest.allowed(now)[0])

    def test_reset_and_auxiliary_share(self):
        for reset,limit in [(1500,160),(2800,160),(2801,80),(4600,80),(None,80),("?",80),(999,80)]:
            q=clock.Quota(40)
            q.observe(199,reset,1000)
            self.assertEqual(q.limit,limit)
            self.assertEqual(q.floor,200-limit)
        q=clock.Quota(40,auxiliary=True)
        q.observe(199,1500,1000)
        self.assertEqual(q.limit,40)

    def test_stops_on_competing_calls_or_missing_header(self):
        for left in (None,40,41):
            q=clock.Quota(40)
            q.observe(199,None,1000)
            q.observe(left,None,1001)
            self.assertTrue(q.exhausted())

    def test_live_drop_resizes_share(self):
        q=clock.Quota(40)
        q.observe(498,1797586761,1797502000)
        q.observe(461,1797586761,1797502001)
        self.assertFalse(q.exhausted())
        self.assertEqual(q.limit,8)
        self.assertEqual(q.floor,455)

    def test_extra_listings_distinct_resets(self):
        now=int(time.time())
        sales,offers=clock.Quota(40),clock.Quota(30)
        sales.observe(461,now+83000,now)
        offers.observe(193,now+900,now)
        info=dict(left=108,requests=86,pattern_phase_complete=True)
        args=(info,461,161,86,sales,offers,now+90)
        self.assertEqual(day.surplus(*args)[0],78)
        sales.reset=offers.reset
        self.assertEqual(day.surplus(*args)[0],0)
        sales.reset=0
        self.assertEqual(day.surplus(*args)[0],0)

    def test_updated_reset_recomputes_horizon(self):
        q=clock.Quota(40)
        q.observe(462,1000+85000,1000)
        q.observe(84,1000+600,1001)
        self.assertEqual((q.limit,q.reset),(8,1600))
        q.observe(83,1000+85000,1002)
        self.assertTrue(q.exhausted())
        self.assertEqual(q.limit,q.used)

    def test_listing_share_enforced_with_stale_headers(self):
        q=clock.Quota(54)
        response=(b'{"data":[]}',{"x-ratelimit-remaining":"59"})
        with patch.object(sources,"http_get",return_value=response) as get,patch.object(sources.time,"sleep"):
            sources.csfloat_lots([("A","lowest_price")]*12,"fake",reserve=q)
            self.assertEqual(get.call_count,3)

    def test_history_and_extra_share_budget(self):
        q=clock.Quota(40)
        deadline=time.time()+300
        names=["a","b","c","d"]
        data={"sales":{}}
        used=set()
        with patch.object(harvest,"csfloat_sales",return_value=([],43,None)) as get,patch.object(harvest.time,"sleep"):
            done,_,left=harvest.collect_sales(data,names,deadline,100,quota=q,attempted=used)
            self.assertEqual(done,2)
            self.assertEqual(harvest.coverage(data,names,used,left,deadline,quota=q)["requests"],0)
            self.assertEqual(get.call_count,2)

    def test_history_missing_balance_is_not_unlimited(self):
        with patch.object(harvest,"csfloat_sales",return_value=([],None,None)),patch.object(harvest.time,"sleep"):
            done,_,_=harvest.collect_sales({"sales":{}},["a","b"],time.time()+300,200,
                                         use_remaining=True,quota=clock.Quota(40))
            self.assertEqual(done,1)


class TestListingStatus(TestCase):
    def test_limit_and_recovery(self):
        state = {}
        self.assertEqual(clock.listing_result({"requests":0},state)["listing_skip"],"no_response")
        for _ in range(5):
            r=clock.listing_result({"requests":0,"rate_limited":True},state)
            self.assertEqual(r["listing_skip"],"rate_limit")
        self.assertEqual(state["listing_margin"],30)
        self.assertFalse(clock.listing_result({"requests":1,"rate_limited":True},state)["listing_skip"])
        for _ in range(20):
            clock.listing_result({"requests":3},state)
        self.assertEqual(state["listing_margin"],0)
