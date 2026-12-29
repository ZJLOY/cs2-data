import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs,urlsplit
from collections import Counter
import cf_trial as trial
import cfround
import sources


class TestLiquidSearch(unittest.TestCase):
    def setUp(self):
        self.now=1800000000
        self.name='AK-47 | Redline (Field-Tested)'
        self.cfg=dict(filters=dict(max_price=100),float_buy_floor=.5,float_confirm_min_usd=3,
                      float_confirm_min_roi=.05,csfloat_liquid_search=True)
        self.rows=[[self.now-i*43200-5,40 if i%4==0 else 24,
                    (.151 if i%4==0 else .28)+i/100000,i,0] for i in range(200)]

    def test_no_historical_premium(self):
        for row in self.rows:row[1]=40
        self.assertFalse(self.pick())

    def pick(self):
        return trial.liquid_targets(self.cfg,{self.name},{},{self.name:self.rows},{},self.now,1,0)

    def test_fee_and_bounds(self):
        job,=self.pick()
        self.assertEqual(job['min_float'],.15)
        self.assertEqual(job['max_price'],3521)
        self.assertEqual(job['sort_by'],'lowest_price')
        self.rows = self.rows[:80]
        self.assertTrue(self.pick())
        self.rows.pop()
        self.assertFalse(self.pick())

    def test_neo_noir(self):
        values = [47.5,50.07,56.28,57.58,60,54,59,59.33,61.1,61.23]
        rows = [(self.now-1-i*86400,p) for i,p in enumerate(values[:5])]
        rows += [(self.now-(8+i)*86400,p) for i,p in enumerate(values[5:])]
        self.assertEqual(trial.demand_price(rows,self.now),56.28)
        self.assertIsNotNone(trial.demand_price(rows[2:],self.now))
        self.assertIsNone(trial.demand_price(rows[3:],self.now))
        self.assertEqual(trial.demand_price(rows+[(rows[4][0],44)],self.now),50.07)

    def test_batched_sales_and_day(self):
        for row in self.rows:row[0]=self.now-1
        self.assertFalse(self.pick())
        for i,row in enumerate(self.rows):row[0]=self.now-i-1
        self.assertFalse(self.pick())

    def test_rotation(self):
        self.assertEqual(Counter(trial.LIQUID_CYCLE),dict(T=5,R=15))
        names=[f'Item {i} (Field-Tested)' for i in range(4)]
        sales=dict.fromkeys(names,self.rows)
        batches=[trial.liquid_targets(self.cfg,set(names),{},sales,{},self.now,2,i) for i in (0,2)]
        self.assertEqual(len({j['market_hash_name'] for b in batches for j in b}),4)

    def test_full_rotation(self):
        names = {f'Item {i:03d} (Field-Tested)' for i in range(320)}
        history = dict.fromkeys(names, self.rows)
        def batch(offset):
            jobs = trial.liquid_targets(self.cfg,names,{},history,{},self.now,2,offset)
            return [j["market_hash_name"] for j in jobs]
        self.assertEqual(batch(316), [sorted(names)[316], sorted(names)[0]])
        self.assertEqual(batch(317), batch(0))

    def test_round(self):
        names=[f'Item {i} (Field-Tested)' for i in range(50)]
        history=dict.fromkeys(names,self.rows)
        state={'cf_idx':{'Rare':[1,2]}}
        urls=[]
        def get(url,**kwargs):
            q=parse_qs(urlsplit(url).query)
            self.assertNotIn('resume',q)
            kind=q['sort_by'][0]
            if kind in ('most_recent','best_deal'):
                n=sum(x['sort_by']==[kind] for x in urls)
                self.assertEqual(q.get('cursor'),[str(n)] if n else None)
            urls.append(q)
            return json.dumps(dict(data=[],cursor=str(sum(x['sort_by']==[kind] for x in urls)))),{'x-ratelimit-remaining':'120'}
        with patch.object(sources,'http_get',get),patch('time.sleep'),patch('time.time',return_value=self.now):
            _,info=cfround.run(self.cfg,'',set(names),{'Rare (Field-Tested)'},
                {'Rare':[dict(tier=1,seeds=[1])]},lambda n:10,{},90,state,log=lambda msg:None,
                max_requests=42,history=history)
        self.assertEqual(len(urls),42)
        self.assertEqual(urls[13]['paint_seed'],['1'])
        self.assertEqual(urls[14]['market_hash_name'],['Rare (Field-Tested)'])
        self.assertEqual(info['liquid_scan']['actual'],dict(float_target_price=10,most_recent=30))
        self.assertEqual(state['cf_target_rot'],10)
        self.assertFalse(any('min_float' in u or 'max_float' in u for u in urls))
        self.assertEqual(len({u['market_hash_name'][0] for u in urls if 'market_hash_name' in u and 'max_price' in u}),10)
        self.assertTrue(info['pattern_phase_complete'])

    def test_no_replay_after_last_page(self):
        jobs=trial.liquid_plan(self.cfg,set(),{},{},{},self.now,20,0)
        with patch.object(sources,'http_get',return_value=('{"data":[]}',{'x-ratelimit-remaining':'100'})),patch('time.sleep'):
            _,info=sources.csfloat_lots(jobs,'')
        self.assertEqual(info['requests'],1)
