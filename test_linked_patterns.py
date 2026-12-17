import unittest

import cf_trial
import forky


class LinkedTests(unittest.TestCase):
    def test_catalog(self):
        for base, number, size in [("AWP | POP AWP", 87, 181), ("MAC-10 | Case Hardened", 80, 271)]:
            sales = {base+" (Field-Tested)": [[1700000000, 10, .2, number, 0],
                                             [1700000010, 10, .2, number, 1]]}
            old = {"label":"external","seeds":[number],"sales":[]}
            db = forky.merge({base:[old]}, sales)
            self.assertEqual(db, forky.merge(db,sales))
            groups = [g for g in db[base][:-1] if g["url"] == forky.GUIDE_URLS[base]]
            self.assertEqual(old, db[base][-1])
            self.assertEqual(size,len({s for g in groups for s in g["seeds"]}))
            group = next(g for g in groups if number in g["seeds"])
            self.assertEqual(1,len(group["sales"]))
            self.assertEqual(forky.GUIDE_URLS[base],group["url"])

    def test_blu_and_bubba(self):
        new = forky.linked({}, {})
        self.assertEqual(13, len(forky.BLU))
        self.assertEqual(80, sum(len(g["seeds"]) for k in forky.BLU for g in new[k]))
        self.assertEqual(33, sum(len(g["seeds"]) for groups in new.values()
                                 for g in groups if g["url"] == forky.BUBBA_URL))
        self.assertEqual(1, next(g["tier"] for g in new["MAC-10 | Case Hardened"] if 890 in g["seeds"]))
        self.assertIsNone(new["MP9 | Cobalt Paisley"][0]["guide_tier"])
        self.assertIs(new, forky.linked(new, {}))
        self.assertTrue(all(0 <= n <= 1000 for k in forky.BLU for g in new[k] for n in g["seeds"]))

    def test_one_weekly_sale_short(self):
        now = 1800000000
        cfg = {"filters":{"max_price":100},"_queue_recheck":True,"float_deal_min_sales":3}
        sales = [[now-d*86400,30,.20,i,0] for i,d in enumerate([1,2,9])]
        pending = list(cf_trial.pending_lots(cfg,"AK-47 | Slate (Field-Tested)",[(15,.20,22)],sales,set(),{},now))
        self.assertEqual("weekly",pending[0][0][-1])
