import unittest

import cf_trial
import float_rules as rules


class PriceTiers(unittest.TestCase):
    cfg = {"float_price_tiers": True, "filters": {"min_price": 1, "max_price": 100}}

    def test_brackets(self):
        for lo, hi, usd, roi in ((.5, 4.99, .5, .15), (5, 14.99, 1, .10), (15, 29.99, 2, .10),
                                 (30, 59.99, 3, .07), (60, 100, 3, .05)):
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
        self.assertIsNotNone(deal(63.01, 60))

    def test_scan_cap(self):
        for sell in (1, 1.1, 6, 6.28, 17.12, 34, 66, 66.5, 150):
            valid = [i for i in range(50, 10001) if rules.float_deal_profit(sell, i/100, .0445, self.cfg) is not None]
            self.assertEqual(cf_trial.buy_cap(sell, .9555, self.cfg), max(valid, default=-1))
