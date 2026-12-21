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

    def test_steam_additions(self):
        catalog = forky.linked({}, {})
        pairs = []
        for base, (guide, author, styles) in forky.STEAM_GUIDES.items():
            groups = [g for g in catalog[base] if g['url'].endswith(f'?id={guide}')]
            self.assertEqual(len(styles), len(groups))
            self.assertTrue(all(g["publisher"] == "Steam · " + author for g in groups))
            seeds = [n for g in groups for n in g["seeds"]]
            self.assertTrue(all(type(n) is int and 0 <= n <= 1000 for n in seeds))
            self.assertEqual(len(set(seeds)), len(seeds))
            self.assertFalse(set(seeds).intersection(
                n for g in catalog[base] if g not in groups for n in g["seeds"]))
            pairs.extend((base, n) for n in seeds)
        self.assertEqual(1964, len(set(pairs)))
        self.assertIn(("Desert Eagle | Sputnik", 0), pairs)
        self.assertIsNone(catalog["P2000 | Acid Etched"][0]["guide_tier"])
        self.assertEqual(1.5, next(g["guide_tier"] for g in catalog["USP-S | Alpine Camo"]
                                   if 772 in g["seeds"]))

    def test_knife_variants_and_rank(self):
        base = "★ Navaja Knife | Case Hardened"
        sales = {"★ StatTrak™ Navaja Knife | Case Hardened (Field-Tested)":
                 [[1800000000, 100, .2, 398, 0], [1800000001, 100, .2, 839, 5]]}
        catalog = forky.linked({}, {"sales": {"sales": sales}})
        best = next(g for g in catalog[base] if 398 in g["seeds"])
        self.assertIsNone(best["guide_tier"])
        self.assertEqual("st", best["sales"][0][2])
        self.assertEqual([], next(g["sales"] for g in catalog[base] if 839 in g["seeds"]))
        self.assertIn(412, catalog["★ Karambit | Fade"][0]["seeds"])
        self.assertNotIn(412, catalog["★ Navaja Knife | Fade"][0]["seeds"])
        self.assertEqual([1], [g["guide_tier"] for g in catalog["Glock-18 | Teal Graf"]
                               if 449 in g["seeds"]])

    def test_additional_guides(self):
        db = forky.linked({}, {})
        pairs = set()
        for base, (guide, author, styles) in forky.ADDITIONAL_GUIDES.items():
            url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={guide}"
            groups = [g for g in db[base] if g["url"] == url]
            self.assertEqual(len(styles), len(groups), base)
            previous = {n for g in db[base] if g["url"] != url for n in g["seeds"]}
            for g in groups:
                self.assertEqual("Steam · " + author, g["publisher"])
                self.assertTrue(g["seeds"])
                for n in g["seeds"]:
                    self.assertTrue(type(n) is int and 0 <= n <= 1000)
                    self.assertNotIn(n, previous, base)
                    self.assertNotIn((base, n), pairs)
                    pairs.add((base, n))
        self.assertEqual(1306, len(pairs))
        self.assertIn(("★ Gut Knife | Marble Fade", 673), pairs)
        self.assertIn(("★ Gut Knife | Marble Fade", 743), pairs)

    def test_same_finish_different_sources(self):
        base = "MAC-10 | Case Hardened"
        name = base + " (Field-Tested)"
        archive = {"sales": {"sales": {name: [[1800000000, 25, .2, 87, 0]]}}}
        db = forky.linked({}, {})
        db[base] = [g for g in db[base] if 87 not in g["seeds"]]
        merged = forky.linked(db, archive)
        by_seed = {n: g for g in merged[base] for n in g["seeds"]}
        self.assertTrue(by_seed[87]["url"].endswith("id=3313951742"))
        self.assertEqual(1, len(by_seed[87]["sales"]))
        self.assertEqual(forky.GUIDE_URLS[base], by_seed[667]["url"])
        self.assertEqual(forky.BUBBA_URL, by_seed[890]["url"])
        self.assertIs(merged, forky.linked(merged, {}))

    def test_partial_catalog_and_old_guide(self):
        base = "Galil AR | Phoenix Blacklight"
        catalog = forky.linked({}, {})
        old = next(g for g in catalog[base] if 775 in g["seeds"])
        self.assertTrue(old["url"].startswith(forky.GUIDE + "#"))
        self.assertEqual("Forky", old["publisher"])
        catalog[base] = [g for g in catalog[base] if 755 not in g["seeds"]]
        sales = [[1800000000, 10, .2, 755, 0], [1800000001, 10, .2, 755, .50]]
        fixed = forky.linked(catalog, {"sales": {"sales": {base+" (Field-Tested)": sales}}})
        group = next(g for g in fixed[base] if 755 in g["seeds"])
        self.assertEqual(1, len(group["sales"]))
        self.assertEqual(1, group["guide_tier"])
        self.assertIn(old, fixed[base])
        self.assertIs(fixed, forky.linked(fixed, {}))

    def test_one_weekly_sale_short(self):
        now = 1800000000
        cfg = {"filters":{"max_price":100},"_queue_recheck":True,"float_deal_min_sales":3}
        sales = [[now-d*86400,30,.20,i,0] for i,d in enumerate([1,2,9])]
        pending = list(cf_trial.pending_lots(cfg,"AK-47 | Slate (Field-Tested)",[(15,.20,22)],sales,set(),{},now))
        self.assertEqual("weekly",pending[0][0][-1])
