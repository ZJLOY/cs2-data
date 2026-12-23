from datetime import datetime
import unittest
from unittest.mock import patch
import night_patterns as night

class TestCloudNight(unittest.TestCase):
    def test_daytime(self):
        data = {"fetched":{"recent":99999,"old":1},"retry_after":{"later":200001}}
        names = ["old","old","new","recent","later","tried","Souvenir x"]
        self.assertEqual(night.daytime_names(data,names,100000,{"tried"}),["new","old"])
        with patch.object(night.harvest,"collect_sales",return_value=(2,4,0)) as collect:
            audit = {"listing_left":200}
            night.extra_history(data,{},[],100000,{"tried"},200000,"test",audit,daytime_due=names)
            self.assertEqual(collect.call_args.args[1],["new","old"])
            self.assertEqual(audit["added"],4)
        state = {}
        for hour in range(24):
            night.record_run(state,hour,night.enabled(datetime(2026,12,23,hour)))
        self.assertEqual(state["night_runs"],list(range(8)))
        self.assertEqual(state["day_secondary_runs"],list(range(8,24)))

    def test_hours(self):
        self.assertEqual([h for h in range(24) if night.enabled(datetime(2026,12,23,h,59))],list(range(8)))

    def test_matching(self):
        name='AK-47 | Redline (Field-Tested)'
        catalog={'AK-47 | Redline':[{'seeds':[7]}]}
        state={'cf_idx':{'AK-47 | Redline':[7,282]}}
        row=lambda i,s:[10,.2,s,[],str(i),'']
        lots={name:[row(1,7)]}
        info={}
        with patch.object(night.sources,'csfloat_lots',return_value=(
            {name:[row(1,7),row(2,7),row(3,8)]},{'requests':1,'tags':{'2':'hunt'}})):
            result=night.search(state,catalog,lots,info,100,'test',1)
        self.assertEqual(result['unique_lots'],1)
        self.assertEqual(len(lots[name]),2)
        self.assertEqual(info['tags'],{'2':'hunt'})
        self.assertEqual(night.history_names({'sales':{name:[]}},catalog,[],30000,set()),[name])
        self.assertEqual(night.history_names({'sales':{name:[]}},catalog,[],30000,{name}),[])
        self.assertFalse(night.search(state,catalog,lots,info,100,None,1)['available'])

    def test_quota(self):
        for value in [None,40,0]:
            quota=night.Reserve()
            quota.observe(value,None,10)
            self.assertTrue(quota.exhausted())


    def batch(self, balances, listing=400, limited=False):
        catalog = {f'Skin{i}':[] for i in range(14)}
        data = {'sales':{n:[] for n in catalog}, 'fetched':{'Skin1':29999}}
        excluded = {'Skin0'}
        audit = dict(listing_left=listing, limited=limited, history_requests=0)
        responses = [b if isinstance(b,Exception) else ([],b,None) for b in balances]
        with patch.object(night.harvest,'csfloat_sales',side_effect=responses) as fetch, patch('time.sleep'):
            night.extra_history(data,catalog,[],30000,excluded,float('inf'),'secondary',audit)
        self.assertEqual(fetch.call_count,audit['history_requests'])
        self.assertEqual(len(excluded),1+fetch.call_count)
        for call in fetch.call_args_list:
            self.assertNotIn(call.args[0],['Skin0','Skin1'])
            self.assertEqual(call.args[1],'secondary')
        return audit

    def test_adaptive_ceiling(self):
        for left, count in [(150,10),(149,5),(100,5),(99,3),(43,3),(41,2),(40,1),(None,1)]:
            with self.subTest(left=left):
                self.assertEqual(self.batch([left]*12)['history_requests'],count)
        self.assertEqual(self.batch([400,105,490,490,490,490])['history_requests'],5)
        self.assertEqual(self.batch([400]*6+[55,490])['history_requests'],7)

    def test_listing_gate(self):
        for left in [None,0,40]:
            self.assertEqual(self.batch([],left)['history_requests'],0)
        self.assertEqual(self.batch([],limited=True)['history_requests'],0)

    def test_stop_on_error(self):
        for err,reason in [(night.harvest.RateLimited(),'429'),(TimeoutError(),'unknown')]:
            audit=self.batch([490,err,490])
            self.assertEqual(audit['history_stop'],reason)
            self.assertEqual(audit['history_requests'],2)
            self.assertEqual(audit['history_updated'],1)

    def test_no_hidden_retries(self):
        with patch('urllib.request.urlopen',side_effect=TimeoutError()) as request, patch('time.sleep'):
            with self.assertRaises(TimeoutError):
                night.harvest.csfloat_sales('example','secondary')
            self.assertEqual(request.call_count,1)
