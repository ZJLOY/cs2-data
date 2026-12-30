import unittest
import forky
import float_rules
import pattern_targets


class CollectibleSeeds(unittest.TestCase):
    def test_supplement(self):
        catalog = forky.linked({}, {})
        pairs = set()
        for base, groups in catalog.items():
            for g in groups:
                if g.get('url') not in forky.SUPPLIERS:
                    continue
                self.assertNotIn('variants',g)
                self.assertTrue(g['url'].startswith('https://'))
                for seed in g['seeds']:
                    self.assertIn(seed, range(1001))
                    self.assertNotIn((base, seed), pairs)
                    pairs.add((base, seed))
        self.assertIn(('P2000 | Granite Marbleized',125), pairs)
        self.assertFalse(any('Chrome Cannon' in b or 'Brake Light' in b for b,s in pairs))
        self.assertEqual(len(pairs),418)
        self.assertIs(forky.linked(catalog,{}),catalog)

    def test_variant_and_sale_identity(self):
        base='P2000 | Granite Marbleized'
        fn=base+' (Factory New)'
        ft=base+' (Field-Tested)'
        sales=[[1800000000,15,.05,125,0],[1800000001,15,.045,126,0]]
        catalog=forky.merge({},{fn:sales,ft:[[1800000001,12,.2,125,0]]})
        group=next(g for g in catalog[base] if 125 in g['seeds'])
        self.assertNotIn('variants',group)
        self.assertEqual(len(group['sales']),2)
        self.assertEqual(float_rules.plain_sale_rows(fn,sales,catalog),sales[1:])
        self.assertEqual(float_rules.plain_sale_rows(ft,sales,catalog),sales[1:])
        self.assertEqual(pattern_targets.select(catalog,{},1800000090,{}),({},{}))

    def test_cheap_baseline(self):
        name='Example (Field-Tested)'
        cat={'Example':[dict(seeds=[11],sales=[])]}
        now=1800000000
        sales=[(now-100,15,.201,11),(now-300,15,.202,11)]
        def caps(price):
            rows=sales+[(now-i,price,.20,i) for i in range(3)]
            return pattern_targets.select(cat,{name:rows},now,{})[0]
        self.assertTrue(caps(.50))
        self.assertTrue(caps(3))
