import unittest,day
class Clock(unittest.TestCase):
    def test_exact_shadow(self):
        D=86400
        n="AK-47 | Redline (Field-Tested)"
        now=20000*D
        t=now-25*D
        rows=[[t+8*3600+i,10,.21,i] for i in range(3)]+[[t+14*3600,25,.21,99]]
        def score(exact,days=365):
            return list(day.pattern_priority_scores(n,[(10,.21,99)],[dict(seeds=[99])],rows,now,dict(_audit_exact=exact,pattern_sales_days=days)))
        self.assertFalse(score(False))
        self.assertTrue(score(True))
        rows[0][0]=t+14*3600
        self.assertFalse(score(True))
        rows[0][0]=t+8*3600
        rows.extend([[r[0]-195*D,*r[1:]] for r in rows])
        self.assertFalse(score(True))
        self.assertTrue(score(True,180))
    def test_outer_and_unstable(self):
        import history_lab as lab
        n="AK-47 | Redline (Field-Tested)"
        row=[25,.21,78,[],1]
        t=20000*86400
        nearby=[[t-i-1,v,.21+i*.00001,i] for i,v in enumerate([20,31,32])]
        self.assertEqual(lab.estimate(n,row,nearby,{},t),(31,20,31))
        for x in nearby:x[1]=30
        far=[[t-i-1,10,.21+f,i+10] for i,f in enumerate([-.025,.025,-.03,.03,.021])]
        self.assertEqual(lab.estimate(n,row,nearby+far,{},t)[::2],(10,30))
        m="AK-47 | Redline (Minimal Wear)"
        a={n:[((2,True,0,-1,0),row)],m:[((1,True,0,5,0),row)]}
        d=lab.audit([n,m],{n,m},a,{}, {n:[row]}, {},{n:nearby},dict(fetched={n:t},sales={n:nearby}),t,{})
        self.assertEqual(d["negative_ahead"],[n])
        self.assertEqual(d["multi"]["moved"],2)
        self.assertEqual(lab.audit([],set(),{},{},{},{},{},{},t,{})["status"],"no_input")
