import unittest
from pattern_targets import select
from night_patterns import jobs
from day import priority_sales

class Targets(unittest.TestCase):
    def test_exact(self):
        name='Example (Field-Tested)'
        now=1800000000
        cat={'Example':[dict(seeds=list(range(8)),sales=[])]}
        events=[(now-10,20,.20,1),(now-20,21,.201,1),
                (now-10,2,.2,2),(now-20,2,.201,2),
                (now-50,10,.21,3),(now-40,20,.35,3),
                (now-90*86400,11,.2,4),(now-100*86400,12,.201,4),
                (now-1,15,.20,5),(now-2,15,.201,6)]
        caps,hunt=select(cat,{name:events,'StatTrak™ '+name:events[-1:]},now,{})
        self.assertEqual(caps,{name:{1:1611}})
        regular=[(now-5,16.12,.20,seed) for seed in [11,12,13]]
        self.assertEqual(select(cat,{name:events+regular},now,{}),({},{}))
        job,=jobs(hunt,{'Example':[1,2]},0,[],300)
        self.assertEqual((job['paint_seed'],job['max_price']),('1',1611))
        for seed,price,ok in [(1,16.11,True),(1,16.12,False),(2,1,False),(None,5,False)]:
            found=priority_sales({name:[(price,.20,seed)]},{},cat,{},now,3600,300,deal={'_pattern_caps':caps})
            self.assertEqual(bool(found),ok)
