import time
import json
import unittest
from unittest.mock import patch
import day
import sources


class ListingExperiment(unittest.TestCase):
    def test_assignment(self):
        t = day.AUDIT_START
        self.assertEqual({10,40},{day.experiment_reserve(t),day.experiment_reserve(t+86400)})
        self.assertEqual(day.experiment_reserve(t),day.experiment_reserve(t+500))
        self.assertEqual(day.experiment_reserve(day.AUDIT_END),10)
        info = dict(requests=86,left=107,pattern_phase_complete=True)
        for reserve in (10,40):
            self.assertEqual(day.bonus_listing_budget(info,467,0,86,40,time.time()+10,reserve)[0],107-reserve)

    def test_multiple_hits_and_empty(self):
        listing = dict(id=45,price=1000,item=dict(market_hash_name="A"),created_at=1700000000)
        data = [(json.dumps(dict(data=x)).encode(),{}) for x in [[listing],[listing],[]]]
        jobs = [dict(tag="most_recent",sort_by="most_recent"),("A","lowest_price"),("B","lowest_float")]
        with patch.object(sources,"http_get",side_effect=data),patch.object(sources.time,"sleep"):
            lots,info=sources.csfloat_lots(jobs,"fake")
        self.assertEqual(len(lots["A"]),1)
        self.assertEqual([x["ids"] for x in info["pages_audit"]],[["45"],["45"],[]])
        self.assertEqual(info["created"]["45"],1700000000)
        self.assertEqual(info["pages_audit"][1]["method"],"item_lowest_price")
