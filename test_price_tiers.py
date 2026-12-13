import unittest

import cf_trial
import float_rules as rules


class PriceTiers(unittest.TestCase):
    cfg = {"float_price_tiers": True, "filters": {"min_price": 1, "max_price": 100}}

    def test_brackets(self):
        for lo, hi, usd, roi in ((.5, 4.99, .5, .15), (5, 14.99, 1, .10), (15, 29.99, 2, .10),
                                 (30, 59.99, 3, .10), (60, 100, 3, .12)):
            for price in (lo, hi):
                self.assertEqual(rules.float_thresholds(price, self.cfg), (usd, roi))
        for price in (.49, 100.01):
            self.assertIsNone(rules.float_deal_profit(200, price, .0445, self.cfg))

    def test_strict_profit_inclusive_return(self):
        deal = lambda sell, buy: rules.float_deal_profit(sell, buy, 0, self.cfg)
        self.assertIsNone(deal(2.504, 2))
        self.assertIsNotNone(deal(2.51, 2))
        self.assertIsNone(deal(4.59, 4))
        self.assertIsNotNone(deal(4.6, 4))
        self.assertIsNone(deal(58, 55))
        self.assertIsNone(deal(63.01, 60))
        self.assertIsNotNone(deal(67.20, 60))

    def test_scan_cap(self):
        for sell in (1, 1.1, 6, 6.28, 17.12, 34, 66, 66.5, 150):
            valid = [i for i in range(50, 10001) if rules.float_deal_profit(sell, i/100, .0445, self.cfg) is not None]
            self.assertEqual(cf_trial.buy_cap(sell, .9555, self.cfg), max(valid, default=-1))

    def test_middle_slot(self):
        jobs = [dict(market_hash_name=str(i),min_price=50,max_price=v)
                for i,v in enumerate([4000,3000,499,500,2999])]
        self.assertEqual(cf_trial.rotate_targets(jobs,2,0)[0]["min_price"],500)
        self.assertEqual(cf_trial.rotate_targets(jobs,2,2)[0]["max_price"],2999)
        self.assertEqual(cf_trial.rotate_targets(jobs[:2],2,0),jobs[:2])
        self.assertEqual(len(cf_trial.rotate_targets(jobs[-1:],2,0)),1)
        self.assertEqual(jobs[-1]["min_price"],50)
