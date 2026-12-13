import unittest
from unittest.mock import patch
import sale_audit as audit
import harvest

class Coverage(unittest.TestCase):
    def test_exact(self):
        raw=[dict(id=str(i),price=250,sold_at="2026-12-13T10:01:00.001234Z",created_at=1) for i in range(40)]
        t=audit.seconds(raw[0]["sold_at"])
        d={}
        with patch.object(harvest,"get_json",return_value=(raw,{})):
            page=harvest.csfloat_sales("a")[0]
            audit.record(d,"a",page,t-.01,1,("old","p"),t+1)
            audit.record(d,"a",page,t,0,("urgent","p"),t+2)
            j=d["sale_journal"]["a"]
            self.assertEqual(len(j["events"]),40)
            self.assertEqual(j["events"]["1"][1],raw[1]["sold_at"])
            self.assertEqual(audit.stats(d)["old"]["gap_pct"],100)
            self.assertEqual(audit.stats(d)["urgent"]["gap_pct"],0)
            del raw[0]["sold_at"]
            page=harvest.csfloat_sales("a")[0]
            self.assertEqual(len(page),39)
            audit.record(d,"b",page,t-1,39,("old","unmatched"),t+4)
            self.assertIsNone(d["sale_journal"]["b"]["checks"][0]["gap"])
            self.assertEqual(audit.stats(d)["old"]["requests"],1)

    def test_protected(self):
        names=list("abcdefgh")
        order,arms=audit.trial({"fetched":dict.fromkeys(names,1)},names,{"b","f"},123)
        self.assertEqual((order[1],order[5]),("b","f"))
        self.assertEqual(sorted(order),names)
        self.assertEqual(sum(a=="urgent" for a,p in arms.values()),3)
