import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import cfround
import sources


class HighestDiscountTest(unittest.TestCase):
    cfg = dict(csfloat_scan={"highest_discount": 2}, csfloat_liquid_search=True,
               csfloat_scan_min_usd=.5, filters={"max_price": 300})

    def test_pc_and_short_rounds(self):
        feed = dict(sort_by="most_recent", tag="most_recent", resume=True, min_price=50, max_price=30000)
        target = dict(sort_by="lowest_price", tag="float_target_price", market_hash_name="A")
        jobs = [target] + [feed] * 10
        self.assertEqual(cfround.discount_pages({}, jobs), jobs)
        self.assertEqual(cfround.discount_pages(self.cfg, jobs[:2]), jobs[:2])
        self.assertEqual(cfround.discount_pages(self.cfg,jobs,rapid_index=1),jobs)
        for index in (0, 2):
            result = cfround.discount_pages(self.cfg, jobs, rapid_index=index)
            self.assertEqual(result[:2], jobs[:2])
            self.assertEqual(result[3:], jobs[3:])
            self.assertEqual(result[2]["category"], 1+index//2)
            self.assertEqual(result[2]["tag"], "highest_discount")
        self.assertTrue(all("category" not in j for j in jobs))

    def test_cloud_counts_cursors_and_budget(self):
        urls = []
        def fetch(url, **kwargs):
            q = parse_qs(urlsplit(url).query)
            urls.append(q)
            self.assertEqual(q['type'], ['buy_now'])
            self.assertEqual(q['limit'], ['50'])
            self.assertNotIn("tag", q)
            self.assertNotIn("resume", q)
            return json.dumps(dict(data=[], cursor=str(len(urls)))), {"x-ratelimit-remaining": "104"}
        state = {}
        with patch.object(sources, "http_get", fetch), patch.object(sources.time, "sleep"):
            _, info = cfround.run(self.cfg, '', set(), set(), {}, lambda n: 1, {}, 90, state,
                                  log=lambda *_: None, max_requests=6)
        self.assertEqual(len(urls), 6)
        self.assertEqual([u.get('category') for u in urls], [None,['1'],None,None,None,None])
        self.assertEqual([u.get('cursor') for u in urls], [None,None,['1'],['3'],['4'],['5']])
        for q in urls[1:2]:
            self.assertEqual(q["sort_by"], ["highest_discount"])
            self.assertEqual(q["min_price"], ["50"])
            self.assertEqual(q["max_price"], ["30000"])
            self.assertEqual(q["max_float"], ["0.99999999"])
        self.assertEqual(state["cf_scan_phase"], 6)
        self.assertEqual(info["liquid_scan"]["actual"], dict(most_recent=5,highest_discount=1,float_target_price=0))

    def test_named_recheck_updates_discount_without_duplicate(self):
        job = dict(sort_by="highest_discount", tag="highest_discount", category=1)
        listing = dict(id=123, price=500, item=dict(market_hash_name="A", float_value=.2, paint_seed=10))
        pages = [(json.dumps(dict(data=[dict(listing,price=x)])), {"x-ratelimit-remaining":"99"})
                 for x in [500, 500, 470]]
        with patch.object(sources, "http_get", side_effect=pages), patch.object(sources.time,"sleep"):
            lots, info = sources.csfloat_lots([job,dict(sort_by="most_recent",tag="most_recent"),("A","lowest_price")], "")
        self.assertEqual([r[0] for r in lots['A']], [4.70])
        self.assertNotIn("123", info["tags"])
        self.assertEqual(info['pages_audit'][0]['method'], 'highest_discount')
        self.assertEqual(info['pages_audit'][0]['prices'], {'123':500})

    def test_mixed_response(self):
        item = dict(market_hash_name="A", float_value=.2, paint_seed=10)
        a = dict(id=1, price=150, type="buy_now", item=item)
        rows = [a,dict(a,id=2,type="auction"),dict(a,id=3,item=dict(item,is_stattrak=True)),
                dict(a,id=4,item=dict(item,market_hash_name="★ StatTrak™ A")),
                dict(a,id=5,item=dict(item,is_souvenir=True))]
        with patch.object(sources, "http_get", return_value=(
                json.dumps(dict(data=rows)), {"x-ratelimit-remaining":"99"})) as fetch, patch.object(sources.time,"sleep"):
            lots,_ = sources.csfloat_lots([("StatTrak™ A","lowest_price"),("A","lowest_price")],"")
        self.assertEqual(fetch.call_count,2)
        self.assertIn("category=2",fetch.call_args_list[0].args[0])
        self.assertEqual(list(lots),["A"])
        self.assertEqual([r[4] for r in lots["A"]],["1"])

    def test_quota_and_untouched_tag(self):
        listing = dict(id=123, price=500, item=dict(market_hash_name="A", float_value=.2, paint_seed=10))
        job = dict(sort_by="highest_discount", tag="highest_discount", category=1)
        with patch.object(sources, "http_get", return_value=(
                json.dumps(dict(data=[listing])), {"x-ratelimit-remaining":"40"})), patch.object(sources.time,"sleep"):
            _, info = sources.csfloat_lots([job, ("A","lowest_price")], "", reserve=40,require_quota=True,log=lambda *_:None)
        self.assertEqual(info['tags'], {'123':'highest_discount'})
        self.assertEqual(info['requests'], 1)
        self.assertFalse(info['done'])
