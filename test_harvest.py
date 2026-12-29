import time
import unittest
from unittest.mock import patch

import harvest
from day import bonus_listing_budget, external_history, expand_listings, insert_external_history
import sources
from cf_trial import has_wear, history_priority


class HarvestTest(unittest.TestCase):
    def test_stat_trak_knife_uses_catalog_name(self):
        self.assertEqual("★ Gut Knife | Case Hardened",
                         harvest.pattern_base("★ StatTrak™ Gut Knife | Case Hardened (Minimal Wear)"))

    def test_seed_yield_needs_three_close_ordinary_sales_for_premium(self):
        day = 20000 * 86400
        name = "AK-47 | Redline (Field-Tested)"
        catalog = {"AK-47 | Redline": [{"seeds": [17]}]}
        sales = [[day-100*i, 10, .20, i] for i in (1, 2, 3)]
        sales += [[day+1, 12, .20, 17], [day+2, 50, .33, 17], [day+3, 10, .20, 17]]
        result = harvest.exact_seed_yield(catalog, {}, {name: sales}, {name})
        self.assertEqual((3, 2, 1), (result["new_sales"], result["with_benchmark"], result["with_premium"]))

    def test_night_hunt_reserves_history_and_rotates(self):
        items = {"targets": {"A": [1], "B": [2], "C": [3]}}
        index = {"A": [1, 1], "B": [1, 2], "C": [1, 3]}
        rotation = {}
        with patch.object(harvest, "get_json", return_value=([], {"x-ratelimit-remaining": "80"})) as api, \
                patch.object(harvest.time, "sleep"):
            harvest.hunt(items, index, 10, rotation=rotation, reserve=80)
            self.assertEqual(api.call_count, 1)
            self.assertIn("paint_seed=1", api.call_args.args[0])
            self.assertEqual(rotation["hunt_cursor"], 1)
            self.assertEqual(rotation["hunt_succeeded"], 1)
            harvest.hunt(items, index, 10, rotation=rotation, reserve=80)
            self.assertEqual(api.call_count, 2)
            self.assertIn("paint_seed=2", api.call_args.args[0])
            self.assertEqual(rotation["hunt_cursor"], 2)

    def test_appraisal_limits_only_priority_profit(self):
        from day import rank_appraisals
        lots = {"A": [((2, True, 1, 10, 5), [10, .2, 1, [], "1"]),
                      ((2, True, 1, 5, 5), [10, .2, 2, [], "2"]),
                      ((1, True, 1, 20, 5), [10, .2, 3, [], "3"])]}
        self.assertEqual(1, rank_appraisals(lots, {"1": 11, "2": 100}, {}))
        self.assertEqual(["2","1","3"], [row[4] for score,row in lots["A"]])
        self.assertEqual(5, lots["A"][0][0][3])
        self.assertAlmostEqual(11*.9555-10, lots["A"][1][0][3])

    def test_demand_priority_and_souvenir_exclusion(self):
        from cfround import wanted_names
        now = 1800000000
        names = ["slow", "medium", "fast", "Souvenir A (Factory New)"]
        rows = [[now - i, 10, i / 1000, i] for i in range(220)]
        data = {"sales": dict(zip(names, [rows[:30], rows[:50], rows, rows])),
                "fetched": dict.fromkeys(names, now - 90000)}
        self.assertEqual(["fast", "medium", "slow"], harvest.history_due(data, dict.fromkeys(names, 6), now))
        self.assertFalse(has_wear(names[-1]))
        self.assertFalse(wanted_names({"filters": {"min_price": 1, "max_price": 100, "min_volume_30d": 30}},
                                      {names[-1]: {"m7": 20, "v30": 1000}}))
        data["fetched"]["fast"] = now
        self.assertNotIn("fast", harvest.history_due(data, dict.fromkeys(names, 6), now))


    def test_paired_window_trial_requires_two_responses_and_deduplicates(self):
        from cf_trial import paired_targets
        from day import record_window_trial, window_summary
        now = 1800000000
        name = "Test (Field-Tested)"
        cfg = {"filters": {"min_price": 1, "max_price": 100}, "float_confirm_min_usd": 3}
        history = {name: [[now-1, 20, .2 + i*.0001, i] for i in range(3)]}
        args = (cfg, {name}, {}, history, {name: {"float_ask": 12}}, now)
        jobs = paired_targets(*args, 0)
        self.assertEqual(jobs[::-1], paired_targets(*args, 1))
        self.assertGreater(jobs[1]["max_float"], jobs[0]["max_float"])
        trial = {job["tag"]: {"requests": 1, "lots": ["1"]} for job in jobs}
        info = {"trial": trial, "window_jobs": jobs}
        runs = []
        params = (runs, info, {name: [[10, .2, 8, [], "1", ""]]}, history, {}, cfg, now)
        trial["float_target"]["requests"] = 0
        record_window_trial(*params)
        self.assertEqual([], runs)
        trial["float_target"]["requests"] = 1
        record_window_trial(*params)
        record_window_trial(*params)
        self.assertEqual(1, window_summary(runs)["float_adaptive"]["confirmed"])
        self.assertEqual(1, window_summary(runs)["float_target"]["confirmed"])

    def test_ready_float_candidate_precedes_lower_priority_external_lots(self):
        external = {"lis": {"priority": (1, True)}, "mc": {"priority": (0, False)}}
        active = {"cf": [((2, True), [])], "lis": [((0, False), [])]}
        due = insert_external_history(["cf", "rare", "other", "lis"], external, {"rare"}, active)
        self.assertEqual(["cf", "rare", "lis", "mc", "other"], due)

    def test_float_queue_uses_skin_bounds_and_distinct_copies_across_two_weeks(self):
        now = 1800000000
        cfg = {"filters": {"min_price": 1, "max_price": 100}, "float_deal_min_sales": 3,
               "float_confirm_min_sales": 5, "float_confirm_min_usd": 2}
        a, b = "A (Field-Tested)", "B (Field-Tested)"
        edge = "AWP | Safari Mesh (Factory New)"
        lots = {a: [[10, .20, 1]], b: [[5, .20, 2]], edge: [[5, .061, 3]]}
        history = {a: [[now-1, 16, .217, 8], [now-2, 15, .217, 8], [now-8*86400, 17, .216, 7]],
                   b: [[now-1, 30, .20, 6]], edge: [[now-1, 20, .0601, 9]]}

        def ranked():
            return history_priority(cfg, lots, set(lots), {}, history, {}, now, 3600, near_first=True)

        self.assertEqual([a, b], ranked())
        history[a].append([now-10*86400, 14, .202, 5])
        self.assertEqual([b], ranked())

    def test_rare_queue_prioritizes_one_comparable_premium_sale(self):
        from day import priority_sales
        day = 20000 * 86400
        a, b = "A (Field-Tested)", "B (Field-Tested)"
        db = {"A": [{"seeds": [11]}], "B": [{"seeds": [12]}]}
        offers = {a: [[3, .2, 11]], b: [[7, .2, 12]]}
        rows = [[day-i*86400, 5, .201, i] for i in range(1, 4)]
        rows.append([day, 10, .2, 12])
        self.assertEqual([b], priority_sales(offers, {}, db, {}, day+86400, 3600, 100,
                                             limit=1, history={b: rows}))
        fetched = {a:day+86400-3700, b:day+86400-3700}
        self.assertEqual([b],priority_sales(offers,{},db,fetched,day+86400,21600,100,history={b:rows}))
        self.assertEqual([],priority_sales(offers,{},db,fetched,day+86400-300,21600,100,history={b:rows}))
        rows.append([day+2, 10, .2, 12])
        self.assertEqual([a], priority_sales(offers, {}, db, {}, day+86400, 3600, 100,
                                             limit=1, history={b: rows}))
        offers[a][0][0] = 2.99
        self.assertEqual([b], priority_sales(offers, {}, db, {}, day+86400, 3600, 100,
                                             limit=1, history={b: rows}))

    def test_listing_bonus_waits_for_history_and_patterns_and_preserves_reserves(self):
        deadline = time.time() + 30
        base = {"requests": 86, "left": 52, "pattern_phase_complete": True}
        self.assertEqual(18, bonus_listing_budget(base, 58, 0, 86, 40, deadline)[0])
        self.assertEqual(42, bonus_listing_budget(base, 100, 0, 86, 40, deadline)[0])
        for info, left, pending, cutoff in [
            (base, 40, 0, deadline), (base, 80, 1, deadline), (base, None, 0, deadline),
            ({**base, "pattern_phase_complete": False}, 80, 0, deadline),
            ({**base, "left": None}, 80, 0, deadline), ({**base, "requests": 85}, 80, 0, deadline),
            (base, 80, 0, time.time() - 1),
        ]:
            with self.subTest(info=info, left=left, pending=pending, cutoff=cutoff):
                self.assertEqual(0, bonus_listing_budget(info, left, pending, 86, 40, cutoff)[0])

    def test_listing_bonus_stops_if_quota_header_disappears_and_leaves_existing_books(self):
        done = {"Already (Field-Tested)"}
        patterns = {"Rare (Field-Tested)"}
        fresh = "New (Field-Tested)"
        wanted = done | patterns | {fresh, "Another (Field-Tested)", "Clutch Case"}
        lots = {"Already (Field-Tested)": [[1, 0.2, 1, [], "1", ""]]}
        info = {"done": done.copy(), "idx": {}, "tags": {}, "details": {}, "pred": {}, "left": 70, "reset": "55"}
        with patch.object(sources, "http_get", return_value=(b'{"data":[]}', {})) as get, patch.object(sources.time, "sleep"):
            result = expand_listings("fake", lots, info, wanted, patterns, {fresh: 20}, {}, 2, time.time() + 30)
        self.assertEqual((1, 1), result)
        self.assertEqual(1, get.call_count)
        self.assertIn("Rare+%28Field-Tested%29", get.call_args.args[0])
        self.assertEqual(1, get.call_args.kwargs["retries"])
        self.assertEqual(done | patterns, info["done"])
        self.assertEqual(["Already (Field-Tested)"], list(lots))

    def test_external_history_combines_platforms_with_a_ten_title_cap(self):
        now = 1_800_000_000
        names = [f"Skin {i:02} (Field-Tested)" for i in range(13)]
        cfg = {"filters": {"min_price": 1, "max_price": 100}, "float_confirm_min_usd": 3,
               "external_float_confirm_min_usd": 2}
        lis = {name: [[10, 0.18, 5, [], n, ""]] for n, name in enumerate(names, 1)}
        market = {names[1]: [[10, 0.18, 5, [], "a", ""]]}
        data = {"sales": {}, "fetched": {}}
        stats = {name: {"m7": 13.15} for name in names}
        external = external_history(cfg, {"Lis-Skins": lis, "Market.CSGO": market}, stats,
                                    data, {}, {names[0]}, now, 3600)
        self.assertEqual(names[1:11], list(external))
        self.assertEqual(["Lis-Skins", "Market.CSGO"], [row[4] for row in external[names[1]]["offers"]])
        due = [names[0], "ordinary1", "rare2", names[1], "ordinary2"]
        updated = insert_external_history(due, external, {names[0], "rare2"})
        self.assertEqual([names[0], names[1], "rare2", names[2]], updated[:4])
        self.assertEqual(len(updated), len(set(updated)))
        self.assertTrue(set(due).issubset(updated))

    def test_history_queue_uses_page_span_and_preserves_old_archives(self):
        now = 1_800_000_000
        data = {"fetched": {n: now - 12 * 3600 for n in ("fast", "slow", "legacy")},
                "history_windows": {"fast": 18 * 3600, "slow": 9 * 86400}}
        intervals = {"fast": 44, "slow": 44, "legacy": 44, "new": 44}
        self.assertEqual(["new", "fast"], harvest.history_due(data, intervals, now, early=True))
        data["fetched"]["legacy"] = now - 35 * 3600
        self.assertEqual(["new", "fast", "legacy"], harvest.history_due(data, intervals, now, early=True))
        data["fetched"]["legacy"] = now - 12 * 3600
        data["sales"] = {"legacy": [[now - (40 - i) * 1200, 10, 0.1, 1, 0] for i in range(40)]}
        self.assertIn("legacy", harvest.history_due(data, intervals, now))
        data["history_windows"]["legacy"] = 0
        self.assertNotIn("legacy", harvest.history_due(data, intervals, now))

    def test_uses_remaining_quota_only_until_reserve_or_unknown_quota(self):
        names = ["one", "two", "three", "four"]
        rows = [[1000 + i * 60, 10, 0.1, 1, 0] for i in range(40)]
        for remaining, expected in ((None, 1), (100, 2)):
            data = {"sales": {}, "fetched": {}}
            replies = [(rows, remaining, None), (rows, harvest.CFG["reserve"], None)]
            with self.subTest(remaining=remaining), patch.object(harvest.time, "sleep"), \
                    patch.object(harvest, "csfloat_sales", side_effect=replies) as get:
                done, _, _ = harvest.collect_sales(data, names, time.time() + 30, 1, use_remaining=True)
            self.assertEqual(expected, done)
            self.assertEqual(expected, get.call_count)
            self.assertEqual(39 * 60, data["history_windows"]["one"])

    def test_candidate_closer_to_float_confirmation_takes_priority(self):
        now = 1_800_000_000
        names = {"A (Minimal Wear)", "B (Minimal Wear)"}
        offers = {name: [[10 if name.startswith("A") else 8, 0.08]] for name in names}
        history = {name: [[now - i - 1, 20, 0.08, i] for i in range(4 if name.startswith("A") else 1)]
                   for name in names}
        cfg = {"filters": {"min_price": 1, "max_price": 100}, "float_confirm_min_sales": 5}
        self.assertEqual(["A (Minimal Wear)", "B (Minimal Wear)"],
                         history_priority(cfg, offers, names, {}, history, {}, now, 3600, near_first=True))

    def test_float_candidates_exclude_nonwear_and_leave_rare_seeds_to_pattern_queue(self):
        now = 1_800_000_000
        ordinary, rare, case = "A (Field-Tested)", "B (Field-Tested)", "Clutch Case"
        offers = {name: [[10, 0.18, seed]] for name, seed in ((ordinary, 5), (rare, 7), (case, 5))}
        market = {name: {"m7": 20} for name in offers}
        cfg = {"filters": {"min_price": 1, "max_price": 100}}
        allowed = {name for name in offers if has_wear(name)}
        self.assertFalse(has_wear("Music Kit | Something (StatTrak™)"))
        self.assertTrue(has_wear("★ StatTrak™ Karambit | Doppler (Factory New)"))
        result = history_priority(cfg, offers, allowed, market, {}, {}, now, 3600, limit=None,
                                  near_first=True, rare_seeds={rare: {7}})
        self.assertEqual([ordinary], result)

    def test_distinct_sales_and_retry(self):
        data = {"sales": {"x": [[10, 5, 0.15, 1, 0]]}, "fetched": {}}
        batch = [[10, 5, 0.15, 1, 0], [10, 5, None, None, 0]]
        with patch.object(harvest.time, "sleep"), patch.object(harvest, "csfloat_sales") as get:
            get.side_effect = [TimeoutError(), (batch + batch, None, None), (batch, None, None)]
            deadline = time.time() + 30
            harvest.collect_sales(data, ["y", "x"], deadline, 1)
            self.assertNotIn("y", data["fetched"])
            for _ in range(2):
                harvest.collect_sales(data, ["y", "x"], deadline, 1)
            self.assertEqual(data["sales"]["x"], batch)
            self.assertEqual([call.args[0] for call in get.call_args_list], ["y", "x", "x"])


class PatternBudgetTests(unittest.TestCase):
    def test_production_mix(self):
        import json, cfround
        from pathlib import Path
        cfg=json.loads(Path(__file__).with_name('deal.json').read_text(encoding='utf8'))
        names={str(i)+' (Factory New)' for i in range(60)}
        patterns={'Rare '+str(i)+' (Factory New)' for i in range(40)}
        with patch.object(sources,'csfloat_lots',return_value=({},dict(requests=0,left=45,done=set()))) as get:
            cfround.run(cfg,'test',names,patterns,{},lambda n:3,{},85,{},log=lambda msg:None)
        jobs=get.call_args.args[0]
        # No history in this fixture: missing targets fall back to Most Recent.
        self.assertTrue(cfg['csfloat_liquid_search'])
        self.assertEqual([j['sort_by'] for j in jobs[:3]],['most_recent','highest_discount','highest_discount'])
        self.assertEqual([j['category'] for j in jobs[1:3]], [1, 2])
        self.assertEqual(sum(isinstance(j,dict) and j['sort_by']=='most_recent' for j in jobs),61)
        self.assertTrue(all(isinstance(j,tuple) for j in jobs[13:36]))
        self.assertEqual(sum(isinstance(j,tuple) and j[0] in patterns for j in jobs),23)
        self.assertEqual(sum(j.get('pages',1) if isinstance(j,dict) else 1 for j in jobs),86)
        self.assertFalse(any(isinstance(j,tuple) and j[1]=='lowest_float' for j in jobs))

    def test_protected_slots(self):
        data=dict(fetched=dict.fromkeys('abcd',100),history_windows={'a':50,'c':10,'d':20})
        self.assertEqual(harvest.urgent_order(data,'abcdn',{'b'},200),list('cbdan'))

    def test_pattern_coverage_first(self):
        now=time.time()
        names=['Ordinary (Factory New)','Rare (Factory New)']
        data=dict(fetched=dict.fromkeys(names,now-6000),sales={},history_windows=dict(zip(names,[200,30000])))
        floor=harvest.CFG['reserve']
        with patch.object(harvest.time,'sleep'),patch.object(harvest,'csfloat_sales',return_value=([(now,5,.02,11)],floor,None)) as get:
            out=harvest.coverage(data,names,set(),floor+1,now+90,patterns={names[1]})
        self.assertEqual(get.call_args.args[0],names[1])
        self.assertEqual((out['requests'],out['pattern_requests'],out['pattern_added']),(1,1,1))
