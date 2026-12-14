import unittest
import day,cf_trial

class QueueTests(unittest.TestCase):
    def test_only_positive(self):
        items={'bad':[((2,1,1,-1,0),[25,.2])],'both':[((2,1,1,-1,0),[25,.2]),((1,1,1,5,0),[25,.21])]}
        kept=day.positive_checks(items)
        self.assertEqual(list(kept),['both'])
        self.assertEqual(kept['both'][0][0][3],5)
        self.assertEqual(len(items['both']),2)

    def test_windows(self):
        n='M4A1-S | Fade (Factory New)'
        a=[((1,1,1,p,0),[20,f]) for p,f in [(6,.010),(5,.011),(4,.025),(3,.040),(2,.060)]]
        self.assertEqual(day.request_value(n,a),26)
        q=day.insert_external_history(['one','rare',n],{}, {'rare'}, {'one':a[:1],n:a},values={'one':12,n:26})
        self.assertEqual(q,[n,'rare','one'])

    def test_recheck(self):
        now=1800000000
        cfg=dict(filters={'min_price':1,'max_price':100})
        def run(prices,enabled=True):
            rows=[[now-i-1,p,.21+i*.0001,i] for i,p in enumerate(prices)]
            return list(cf_trial.pending_lots(dict(cfg,_queue_recheck=enabled),'AK-47 | Redline (Field-Tested)',[[25,.21,77,[],'1']],rows,[],{},now))
        self.assertFalse(run([20,31,32],False))
        self.assertEqual(run([20,31,32])[0][0][-1],'unstable')
        self.assertFalse(run([30,31,32]))
        self.assertFalse(run([20,21,22]))
