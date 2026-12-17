import unittest
from day import reserve_external

class QueueTests(unittest.TestCase):
    def test_reserved_names(self):
        now=20000000
        cfg={"fees":{"csfloat":.02},"withdraw_fees":{"csfloat":.025},
             "filters":{"max_price":100},"float_confirm_min_usd":2}
        items=[f"Item {i} (Field-Tested)" for i in range(6)]
        checks={n:[((2,True,2,4,0),[6,.17,500,[],"id"])] for n in items}
        rows=[[now-12*86400,10,.23,i] for i in range(80)]
        sales={n:rows+[[now-j*86400,10,.17,j+100] for j in (1,2)] for n in items}
        sales[items[0]][-1][0]=now-86400
        sales[items[1]][-1][3]=500
        due=["pattern"]+items
        actual,pins=reserve_external(due,items,checks,sales,{},now,{items[2]:now+5},cfg)
        self.assertEqual(pins,items[3:5])
        self.assertEqual(actual[:3],pins+["pattern"])
        self.assertCountEqual(due,actual)
