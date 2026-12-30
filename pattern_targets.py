"""Preselect search requests, never approve a trade. Keep the valuation catalog intact."""
from collections import defaultdict
from datetime import date
from math import floor
from float_rules import pattern_base, float_window, plain_sale_rows
from statistics import median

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
        # A cheap second sale still counts when deciding whether to widen.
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
                if "variants" in group and name not in group["variants"]:
                    continue
                add(name, int(seed), date.fromisoformat(stamp).toordinal()-date(1970,1,1).toordinal(), price, fl)
    for name, rows in history.items():
        seeds = valid.get(pattern_base(name))
        if not seeds or name.startswith('Souvenir ') or not float_window(name):
            continue
        for ts,price,fl,seed,*rest in rows:
            if seed in seeds and price and (not rest or (rest[0] or 0)<=.3*price):
                add(name,seed,int(ts//86400),price,fl)
    # For targeted queries only. Never filter the shared market feed by this proxy.
    ordinary = {}
    caps = defaultdict(dict)
    targets = defaultdict(dict)
    for (name,seed), trades in events.items():
        if name.startswith(("Souvenir ", "StatTrak", "★ StatTrak")) or len(trades)<2:
            continue
        width = float_window(name)
        if name not in ordinary:
            rows = [r for r in history.get(name, ()) if now-30*86400 <= r[0] <= now
                    and r[2] is not None and r[1] and (len(r)<5 or (r[4] or 0)<=.3*r[1])]
            ordinary[name] = plain_sale_rows(name,rows,catalog)
        # One recent sale and one other compatible event. Use the lower price.
        best = 0
        for day,fl,limit in sorted(trades,key=lambda r:-r[2]):
            if day < recent or limit <= best:
                continue
            prices = [r[1] for r in ordinary[name] if abs(r[2]-fl)<=width]
            if len(prices)<3:
                prices = [r[1] for r in ordinary[name]]
            baseline = median(prices)*100 if len(prices)>=3 else 0
            if limit + 1e-8 < baseline:
                continue
            # The anchor counts as one sale. Only use the outer band when
            # no second event of this seed and variant fits the normal band.
            other_limits = [v for d,x,v in trades if (d,x,v)!=(day,fl,limit) and abs(x-fl)<=width]
            if not other_limits:
                other_limits = [v for _,x,v in trades if width<abs(x-fl)<=2*width]
            if other_limits and max(other_limits)+1e-8>=baseline:
                best=max(best,min(limit,max(other_limits)))
        if best:
            base=pattern_base(name)
            caps[name][seed]=best
            targets[base][seed]=max(best,targets[base].get(seed,0))
    slim={}
    for base, scores in sorted(targets.items(), key=lambda kv:(-max(kv[1].values()),kv[0])):
        slim[base]=[dict(seeds=sorted(scores,key=lambda s:(-scores[s],s)),limits=scores)]
    return dict(caps),slim
