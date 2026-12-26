"""Preselect search requests, never approve a trade. Keep the valuation catalog intact."""
from collections import defaultdict
from datetime import date
from math import floor
from float_rules import pattern_base, float_window

WEARS = dict(FN='Factory New', MW='Minimal Wear', FT='Field-Tested', WW='Well-Worn', BS='Battle-Scarred')


def select(catalog, history, now, cfg):
    market = cfg.get('sell_market', 'csfloat')
    factor = (1-cfg.get('fees', {}).get(market, .02)) * (1-cfg.get('withdraw_fees', {}).get(market, .025))
    minimum = max(3, cfg.get('pattern_min_profit_usd', 3))
    today = int(now // 86400)
    since = today - cfg.get('pattern_sales_days', 365)
    recent = today - cfg.get('pattern_recent_days', 60)
    events = defaultdict(set)
    valid = {}
    def add(name, seed, day, price, fl):
        if fl is None or day < since or day > today or not price:
            return
        limit = floor((price * factor - minimum) * 100 + 1e-8)
        if limit > 0:
            events[name,seed].add((day, round(fl,7), limit))
    for base, groups in catalog.items():
        valid[base] = {int(s) for g in groups for s in g['seeds'] if g.get('source') != 'forky'}
        for group in groups:
            for sale in group.get('sales', ()):
                if len(sale)<6 or sale[1] not in WEARS or sale[2] not in ('normal','st'):
                    continue
                seed, wear, kind, price, stamp, fl = sale[:6]
                name = ('StatTrak™ ' if kind=='st' else '') + base + ' (' + WEARS[wear] + ')'
                name = name.replace('StatTrak™ ★ ', '★ StatTrak™ ')
                add(name, int(seed), date.fromisoformat(stamp).toordinal()-date(1970,1,1).toordinal(), price, fl)
    for name, rows in history.items():
        seeds = valid.get(pattern_base(name))
        if not seeds or name.startswith('Souvenir ') or not float_window(name):
            continue
        for ts,price,fl,seed,*rest in rows:
            if seed in seeds and price and (not rest or (rest[0] or 0)<=.3*price):
                add(name,seed,int(ts//86400),price,fl)
    caps = defaultdict(dict)
    targets = defaultdict(dict)
    for (name,seed), trades in events.items():
        if len(trades)<2:
            continue
        width = float_window(name)
        # One recent sale and one other compatible event. Use the lower price.
        best = 0
        for day,fl,limit in sorted(trades,key=lambda r:-r[2]):
            if day < recent or limit <= best:
                continue
            for other in trades:
                if other != (day,fl,limit) and abs(other[1]-fl)<=width:
                    best=max(best,min(limit,other[2]))
        if best:
            base=pattern_base(name)
            caps[name][seed]=best
            targets[base][seed]=max(best,targets[base].get(seed,0))
    slim={}
    for base, scores in sorted(targets.items(), key=lambda kv:(-max(kv[1].values()),kv[0])):
        slim[base]=[dict(seeds=sorted(scores,key=lambda s:(-scores[s],s)),limits=scores)]
    return dict(caps),slim
