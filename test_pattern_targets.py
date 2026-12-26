import unittest
from pattern_targets import select
from night_patterns import jobs
from day import priority_sales

class Targets(unittest.TestCase):
    def test_exact_fallback_only_for_missing_second_sale(self):
        now=1800000000
        name='Example (Field-Tested)'
        cat={'Example':[dict(seeds=[1,2],sales=[])]}
        def cap(rows):
            return select(cat,{name:rows},now,{})[0].get(name,{}).get(1)
        first=(now-1,20,.20,1)
        far=(now-70*86400,22,.23,1)
        self.assertEqual(cap([first,far]),1611)
        self.assertIsNone(cap([first,(now-2,20,.237,1),(now-3,20,.23,2)]))
        self.assertEqual(cap([first,(now-80*86400,10,.201,1),far]),655)
        self.assertIsNone(cap([first,(now-80*86400,2,.201,1),far]))

    def test_priority_does_not_count_two_sales_as_one(self):
        from day import pattern_priority_scores
        now=20000*86400
        rows=[(now-i*86400,5,.215,10+i) for i in range(3,6)]
        rows.append((now-86400,20,.20,1))
        def scores():
            return list(pattern_priority_scores('Example (Field-Tested)',[(10,.20,1)],
                        [dict(seeds=[1])],rows,now,{}))
        self.assertEqual(len(scores()),1)
        rows.append((now-2*86400,20,.23,1))
        self.assertEqual(scores(),[])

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
