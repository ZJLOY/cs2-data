import unittest
from unittest.mock import patch
import liquidity_queue as q


class TestQueue(unittest.TestCase):
    def test_mix(self):
        names=[str(i) for i in range(60)]
        names.insert(2,'pattern')
        labels={}
        with patch.object(q,'tier',side_effect=lambda n,*a:int(n)//20):
            result=q.mix(names,{}, {}, {'pattern'}, 0, {},labels)
        self.assertEqual(result[2],'pattern')
        self.assertCountEqual(result,names)
        self.assertEqual([labels[n] for n in result[:21] if n in labels],list(q.CYCLE))

    def test_demand(self):
        name='AK-47 | Redline (Field-Tested)'
        now=100*q.DAY
        rows=[[now-1-i*9000,25,.2,i,0] for i in range(200)]
        self.assertEqual(q.tier(name,rows,{},now,[]),0)
        self.assertNotEqual(q.tier(name,rows,{},now,[((),(20,.35))]),0)
        for r in rows:r[0]=now-1
        self.assertNotEqual(q.tier(name,rows,{},now,[]),0)
