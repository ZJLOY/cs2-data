from datetime import datetime
import unittest
from unittest.mock import patch
import night_patterns as night

class TestCloudNight(unittest.TestCase):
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

