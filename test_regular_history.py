import unittest
from unittest.mock import patch
import sources


class RegularHistory(unittest.TestCase):
    def test_no_request(self):
        with patch.object(sources, "get_json") as get:
            for name in ("StatTrak™ AK-47", "★ StatTrak™ Knife", "Souvenir AK-47"):
                self.assertFalse(sources.csfloat_sales(name))
            get.assert_not_called()

    def test_mixed_history(self):
        self.assertTrue(sources.regular_sale({"item":{}}))
        self.assertTrue(sources.regular_sale({"type":"buy_now"}))
        for row in ({"type":"auction"}, {"listing_type":"auction"}, {"auction_details":{"bids":1}},
                    {"item":{"is_stattrak":True}}, {"item":{"market_hash_name":"★ StatTrak™ Knife"}}):
            self.assertFalse(sources.regular_sale(row))

    def test_queue_keeps_archive(self):
        import harvest,time
        st="StatTrak™ A"
        archive={"sales":{st:[[1,2,.3,4,0]]}}
        with patch.object(harvest,"csfloat_sales",return_value=([],50,None)) as lookup:
            harvest.collect_sales(archive,[st,"★ StatTrak™ K","A"],time.time()+5,1)
            lookup.assert_called_once_with("A")
        self.assertEqual(archive["sales"][st],[[1,2,.3,4,0]])
