import unittest
from history_budget import HistoryBudget,plan,CYCLE,DAY
from collections import Counter

class Rotation(unittest.TestCase):
    def test_sizes(self):
        names=[f"{t}{i}" for t in "ELOP" for i in range(10)]
        d=dict(fetched={n:DAY if n.startswith('O') else 4*DAY for n in names},
               history_windows={n:3600 for n in names if n.startswith('L')})
        out,groups=plan(names,d,5*DAY,names[:10],names[-10:],[])
        self.assertEqual(''.join(groups[n] for n in out[:19]),CYCLE)
        self.assertEqual(len(set(out)),20)
        self.assertEqual(Counter(CYCLE),dict(O=8,L=4,P=4,E=3))
    def test_cooldown(self):
        d=dict(fetched={"a":DAY-100,"b":DAY-200},retry_after={"c":DAY+10})
        out,_=plan(["a","b","c","d","Souvenir x"],d,DAY,["a","c"],["b"],[])
        self.assertEqual(out,["d"])
    def test_cooldown_without_evidence(self):
        names=["stale","gap","fast"]
        data=dict(fetched=dict.fromkeys(names,DAY-4000),history_windows=dict.fromkeys(names,5000),
                  sale_journal={"gap":{"checks":[{"gap":True}]},"fast":{"checks":[{"added":31}]}})
        out,_=plan(names,data,DAY,names,[],[])
        self.assertCountEqual(out,["gap","fast"])

    def test_boost_and_drop(self):
        d={}
        q=HistoryBudget(40,d,10)
        q.observe(499,86410,10)
        self.assertEqual(q.limit,15)
        q.observe(460,86410,11)
        self.assertLessEqual(q.limit,9)
        q=HistoryBudget(40,d,1810)
        q.observe(497,88210,1810)
        self.assertEqual(q.limit,15)
        q.observe(496,88100,1811)
        self.assertFalse(q.exhausted())
        for i in range(3,21):
            self.assertFalse(q.exhausted())
            q.observe(497-i//2,88210 if i%2 else 88100,1810+i)
        self.assertTrue(q.exhausted())
        self.assertEqual(q.limit,20)
        q.observe(None,None,1811)
        self.assertTrue(q.exhausted())
    def test_reserve_and_stop(self):
        for value in [40,0,None]:
            q=HistoryBudget(40,{},1)
            q.observe(value,86400,1)
            self.assertTrue(q.exhausted())
        q=HistoryBudget(40,{},1)
        q.limited(1)
        self.assertTrue(q.exhausted())
    def test_mixed_resets(self):
        q=HistoryBudget(40,{},0)
        for i,(left,reset) in enumerate([(147,25463),(485,85768),(176,25463),(499,86400),(498,86400),(438,86200),(497,86400)]):
            q.observe(left,reset,i)
        self.assertFalse(q.exhausted())
        for i in range(5):q.observe(146-i,25463,8+i)
        self.assertTrue(q.exhausted())

    def test_auxiliary(self):
        q=HistoryBudget(40,{},1,True)
        q.observe(499,400,1)
        self.assertLessEqual(q.limit,9)

    def test_isolated_probe(self):
        for probe,expected in [(False,20),(True,50)]:
            q=HistoryBudget(40,{},0,probe=probe)
            for i in range(expected):
                self.assertFalse(q.exhausted())
                q.observe(499-i//5,86000+i%5,i)
            self.assertTrue(q.exhausted())
        q=HistoryBudget(40,{},0,probe=True)
        for i in range(10):
            q.observe(499-i,86000+i%3,i)
        q.observe(41,86004,10)
        self.assertTrue(q.exhausted())

    def test_single_window_manual_sample(self):
        for probe,n in ((True,50),(False,15)):
            q=HistoryBudget(40,{},0,probe=probe)
            for i in range(n):
                self.assertFalse(q.exhausted())
                q.observe(499-i,86000,i)
            self.assertTrue(q.exhausted())
        for balance in [99,40,None]:
            q=HistoryBudget(40,{},0,probe=True)
            q.observe(balance,86000,1)
            self.assertTrue(q.exhausted())

    def test_auto_range(self):
        for start,count in [(499,60),(248,50),(196,48),(99,1)]:
            q=HistoryBudget(40,{},0,automatic=True)
            for i in range(count):
                self.assertFalse(q.exhausted())
                q.observe(start-i,86000,i)
            self.assertTrue(q.exhausted())
        q=HistoryBudget(40,{},0,automatic=True)
        q.observe(300,86000,1)
        q.observe(None,None,2)
        self.assertTrue(q.exhausted())

    def test_daily_backlog(self):
        names=[str(i) for i in range(2400)]
        data=dict(fetched={n:i for i,n in enumerate(names)},retry_after={"0":3*DAY})
        out,_=plan(names,data,2*DAY,[],[],[],size=60,daily=True)
        self.assertEqual(len(set(out)),60)
        self.assertEqual(out[:9],names[1:10])
        self.assertNotIn("0",out)

    def test_no_starvation_during_backlog(self):
        names=[str(i) for i in range(2400)]
        extra=["external","pattern","gap"]
        data=dict(fetched={n:2*DAY-7*3600 for n in extra},
                  sale_journal={"gap":{"checks":[{"gap":True}]}})
        for offset in range(19):
            order,groups=plan(names+extra,data,2*DAY,extra[:1],extra[1:2],[],offset,size=60,daily=True)
            self.assertEqual([groups[order[i]] for i in (9,19,29)],["E","P","L"])
            self.assertEqual(len(set(order)),60)

    def test_seed_slots_within_budget(self):
        names=[str(i) for i in range(100)]
        data=dict(fetched={n:DAY for n in names},retry_after={"85":2*DAY+1})
        order,labels=plan(names,data,2*DAY,[],names[80:],names[80:],size=50,daily=True)
        self.assertEqual(len(set(order)),50)
        self.assertNotIn("85",order)
        self.assertGreater(sum(x=="P" for x in labels.values()),sum(CYCLE[i%19]=="P" for i in range(50)))
        order,_=plan(names,dict(fetched={'a':DAY}),2*DAY,[],['a','z'],[],size=0,daily=True)
        self.assertEqual(order,[])
