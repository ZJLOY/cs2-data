"""Подбор диапазонов float для проверки недорогих лотов CSFloat."""
from bisect import bisect_left, bisect_right
from statistics import median, median_low

import float_rules as rules


ARMS = ("best_deal", "float_target")
WEAR_SUFFIXES = ("(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)")


def has_wear(name):
    return not name.startswith("Souvenir ") and name.endswith(WEAR_SUFFIXES)


def csfloat_net_factor(cfg):
    return (1 - cfg.get("fees", {}).get("csfloat", 0.02)) * (
        1 - cfg.get("withdraw_fees", {}).get("csfloat", 0.025))


def history_priority(cfg, lots, wanted, market, history, fetched, now, every, limit=15, *,
                     near_first=False, rare_seeds=None):
    """Названия с недорогими активными лотами и нехваткой свежих аналогов."""
    ranked = history_lot_scores(cfg, lots, wanted, market, history, fetched, now, every,
                                near_first=near_first, rare_seeds=rare_seeds)
    return sorted(ranked, key=lambda name: ranked[name][0][0], reverse=True)[:limit]


def pending_lots(cfg, name, offers, history, rare, market, now):
    """Only queue lots missing a usable 7/14-day quote, nearest to confirmation first."""
    minimum = cfg.get("float_deal_min_sales", cfg.get("float_confirm_min_sales", 3))
    width_scale = cfg.get("float_deal_width_scale", rules.FLOAT_DEAL_WIDTH_SCALE)
    days = cfg.get("float_deal_days", rules.FLOAT_DEAL_DAYS)
    rows = [r[:4] for r in history if now - days * 86400 <= r[0] <= now and r[2] is not None
            and (len(r) < 5 or (r[4] or 0) <= 0.3 * r[1])]
    base = rules.pattern_base(name)
    catalog = {base: [{"seeds": rare}]} if rare else {}
    rare = set(rare) | rules.ADDITIONAL_PATTERN_SEEDS.get(base, frozenset())

    def ordinary(sample):
        plain = rules.plain_sale_rows(name, sample, catalog)
        usual = median(r[1] for r in plain) if len(plain) >= 3 else None
        copies = rules.latest_float_copies(rules.plain_sale_rows(name, plain, catalog, usual))
        return sorted((r[2], r[1]) for r in copies)

    def close_prices(samples, fl, width):
        start = bisect_left(samples, (fl - width / 2,))
        end = bisect_right(samples, (fl + width / 2, float("inf")))
        return [p for value, p in samples[start:end] if abs(value - fl) <= width / 2]

    recent = ordinary(rows)
    week = ordinary([r for r in rows if now - r[0] <= rules.FLOAT_WEEK_DAYS * 86400])
    fee = 1 - csfloat_net_factor(cfg)
    limits = cfg["filters"]
    for row in offers:
        price, fl = row[:2]
        if fl is None or not rules.float_min_buy(cfg) <= price <= limits["max_price"]:
            continue
        if len(row) > 2 and str(row[2]).isdigit() and int(row[2]) in rare:
            continue
        width = rules.float_deal_window(name, fl, scale=width_scale)
        if not width:
            continue
        fresh = close_prices(week, fl, width)
        close = close_prices(recent, fl, width)
        if len(fresh) >= minimum or (fresh and len(close) >= minimum):
            if not cfg.get("_queue_recheck"):
                continue
            if minimum > 1 and len(fresh) == minimum - 1:
                margin = rules.float_deal_profit(min(fresh), price, fee, cfg)
                if margin is not None:
                    rank = (int(5 <= price < 30), len(fresh)) if cfg.get("float_price_tiers") else len(fresh)
                    yield (minimum-1, True, rank, margin, market.get("v30") or 0, "weekly"), row
                    continue
            pool = week if len(fresh)>=minimum else recent
            lo=bisect_left(pool,(fl-width,))
            hi=bisect_right(pool,(fl+width,float("inf")))
            z=rules.estimate_float_price(pool[lo:hi],fl,width,minimum)
            if z and z.price*(1-fee)>price>=z.conservative*(1-fee):
                rank=(int(5 <= price < 30),len(fresh)) if cfg.get("float_price_tiers") else len(fresh)
                yield (minimum-1,True,rank,z.price*(1-fee)-price,market.get("v30") or 0,"unstable"), row
            continue
        prices = fresh or close
        reference = median_low(prices) if prices else market.get("m7") or market.get("m30")
        profit = rules.float_deal_profit(reference, price, fee, cfg)
        if profit is None:
            continue
        # A stale sample still needs a fresh sale, even when it already contains three copies.
        depth = min(len(close), minimum - 1)
        # Keep distance to confirmation first. Rank the $5–30 band within a depth.
        rank = (int(5 <= price < 30), len(fresh)) if cfg.get("float_price_tiers") else len(fresh)
        yield (depth, bool(fresh), rank, profit, market.get("v30") or 0), row


def history_lot_scores(cfg, lots, wanted, market, history, fetched, now, every, *,
                       near_first=False, rare_seeds=None):
    """По каждому наименованию возвращает подходящие лоты и их приоритет."""
    net = csfloat_net_factor(cfg)
    min_sales = cfg.get("float_deal_min_sales", 3)
    recent = now - 7 * 86400
    older = now - 14 * 86400
    ranked = {}
    for name in sorted(lots.keys() & wanted):
        if name.startswith("Souvenir "):
            continue
        if "Doppler" in name or now - fetched.get(name, 0) < every:
            continue
        rare = (rare_seeds or {}).get(name, ())
        if near_first:
            matches = list(pending_lots(cfg, name, lots[name], history.get(name, ()), rare,
                                        market.get(name, {}), now))
            if matches:
                ranked[name] = matches
            continue
        # Frozen control for the running paired experiment.
        typical = market.get(name, {}).get("m7") or market.get(name, {}).get("m30")
        sales = [(ts, price, fl, seed) for ts, price, fl, seed, *extra in history.get(name, ())
                 if older <= ts <= now and fl is not None and seed not in rare
                 and (not extra or (extra[0] or 0) <= 0.3 * price)]
        for row in lots[name]:
            price, fl, *details = row
            if fl is None or not rules.float_min_buy(cfg) <= price <= cfg["filters"]["max_price"]:
                continue
            if details and details[0] in rare:
                continue
            radius = min(0.003, fl / 4, (1 - fl) / 4) if name.endswith("(Factory New)") else 0.01
            close = {(other, seed): cost for ts, cost, other, seed in sales
                     if ts >= recent and abs(other - fl) <= radius}
            if len(close) >= min_sales:
                continue
            known = close or {(other, seed): cost for _, cost, other, seed in sales if abs(other - fl) <= radius}
            reference = median_low(known.values()) if known else typical
            if not reference:
                continue
            profit = reference * net - price
            if rules.float_deal_profit(reference, price, 1-net, cfg) is not None:
                depth = bool(close)
                score = (depth, profit, market.get(name, {}).get("v30") or 0, -fetched.get(name, 0))
                ranked.setdefault(name, []).append((score, row))
    for matches in ranked.values():
        matches.sort(key=lambda match: match[0], reverse=True)
    return ranked


def buy_cap(sell, net_factor, cfg):
    """Highest passing cent. Each bracket has its own return requirement."""
    top = int(cfg["filters"]["max_price"] * 100)
    starts = [int(lo*100) for lo, _, _ in rules.PRICE_TIERS] if cfg.get("float_price_tiers") else [int(rules.float_min_buy(cfg)*100)]
    for start in reversed(starts):
        low, high = start, top
        while low <= high:
            mid = (low + high) // 2
            if rules.float_deal_profit(sell, mid/100, 1-net_factor, cfg) is None:
                high = mid - 1
            else:
                low = mid + 1
        if high >= start:
            return high
        top = min(top, start - 1)
    return -1


def target_jobs(cfg, wanted, patterns, history, asks, now, count, offset, *, adaptive=False, pool_size=None):
    """По одному диапазону с недавними сравнимыми продажами на название."""
    net_factor = csfloat_net_factor(cfg)
    min_sales = cfg.get("float_deal_min_sales", 3)
    limits = cfg["filters"]
    oldest = now - 7 * 86400
    targets = []
    for name in sorted(wanted & history.keys()):
        if name.startswith("Souvenir "):
            continue
        ask = (asks.get(name) or {}).get("float_ask")
        if not ask or "Doppler" in name:
            continue
        base = name.rsplit(" (", 1)[0].replace("StatTrak™ ", "", 1).removeprefix("Souvenir ")
        rare = {seed for group in patterns.get(base, ()) for seed in group.get("seeds", ())}
        copies = {}
        for ts, price, fl, seed, *extra in history[name]:
            if ts < oldest or ts > now or fl is None or seed in rare or (extra and (extra[0] or 0) > 0.3 * price):
                continue
            key = (fl, seed)
            if key not in copies or ts > copies[key][0]:
                copies[key] = (ts, price)
        if len(copies) < min_sales:
            continue
        ordered = sorted((fl, price) for (fl, _), (_, price) in copies.items())
        values = [fl for fl, _ in ordered]
        best = None
        for fl in dict.fromkeys(values):
            radius = min(0.001, fl / 4, (1 - fl) / 4)
            if adaptive:
                width = rules.float_deal_window(name, fl, scale=cfg.get("float_deal_width_scale", 2))
                radius = (width or 0) / 2
            if not radius:
                continue
            left = bisect_left(values, fl - radius)
            right = bisect_right(values, fl + radius)
            if right - left < min_sales:
                continue
            prices = sorted(price for _, price in ordered[left:right])
            cap = buy_cap(prices[(len(prices) - 1) // 3], net_factor, cfg)
            if cap < rules.float_min_buy(cfg) * 100:
                continue
            score = (round(cap / (100 * ask), 6), len(prices), -fl)
            if best is None or score > best[0]:
                best = (score, {"market_hash_name": name, "sort_by": "lowest_price", "tag": "float_adaptive" if adaptive else "float_target",
                                "min_float": round(fl - radius, 8), "max_float": round(fl + radius, 8),
                                "min_price": int(rules.float_min_buy(cfg) * 100), "max_price": cap})
        if best:
            targets.append(best)
    targets.sort(key=lambda pair: pair[0], reverse=True)
    if cfg.get("float_price_tiers") and count >= 2 and not pool_size and not adaptive:
        return rotate_targets([job for _,job in targets], count, offset)
    # Держим приоритет на верхней части списка и перебираем её между проходами.
    pool = [job for _, job in targets[:pool_size or max(12, count * 4)]]
    if not pool:
        return []
    start = offset % len(pool)
    return (pool[start:] + pool[:start])[:count]


def rotate_targets(jobs, count, offset):
    """Dedicate one slot to the mid-price band, rotating the rest across all prices."""
    middle = [j for j in jobs if 500 <= j["max_price"] < 3000][:12]
    chosen = []
    if middle:
        chosen.append(dict(middle[(offset // count) % len(middle)], min_price=500))
    pool = jobs[:max(12, count*4)]
    if not pool:
        return []
    start = offset % len(pool)
    for job in pool[start:] + pool[:start]:
        if len(chosen) >= count:
            break
        if not any(j["market_hash_name"] == job["market_hash_name"] for j in chosen):
            chosen.append(job)
    return chosen


def paired_targets(cfg, wanted, patterns, history, asks, now, index):
    # Rotate through the same candidate pool, matching name, wear and variant.
    for fixed in target_jobs(cfg, wanted, patterns, history, asks, now, 12, index, pool_size=12):
        adaptive = target_jobs(cfg, {fixed["market_hash_name"]}, patterns, history, asks, now,
                               1, 0, adaptive=True)
        if adaptive:
            jobs = [fixed, adaptive[0]]
            return jobs[::-1] if index % 2 else jobs
    return []

# Interleave the three methods so partial runs still see all three.
LIQUID_CYCLE = "RRRT" * 5
LIQUID_POOL_SIZE = 317
MIN_COPIES = 80
WEEK_BATCHES = 3


def demand_price(close, now):
    """Input is already deduplicated by physical copy within the inner window."""
    batches = {}
    for ts, price, *_ in close:
        if now-14*86400 <= ts < now:
            batches[ts] = min(price, batches.get(ts, price))
    week = {ts:p for ts,p in batches.items() if ts >= now-7*86400}
    if len(week) < WEEK_BATCHES:
        return None
    robust = median_low(sorted(batches.values())[:-1])
    top_day = (max(week, key=week.get)+10800)//86400
    other = max((p for t,p in week.items() if (t+10800)//86400 != top_day), default=0)
    return min(robust, sorted(week.values())[-3], other) or None
WEAR_LIMITS = dict(zip(WEAR_SUFFIXES, ((0,.07),(.07,.15),(.15,.38),(.38,.45),(.45,1))))


PREMIUM_MODEL = "premium90-v1"


def premium_rows(name, raw, patterns, now):
    """Clean one market variant, including the 30-day lead-in for normalization."""
    return sorted(set(rules.plain_sale_rows(name, [
        (r[0], r[1], r[2], int(r[3])) for r in raw
        if len(r)>=4 and now-395*86400<=r[0]<now and r[1]>0
        and r[2] is not None and 0<=r[2]<=1 and str(r[3]).isdigit()
        and (len(r)<5 or (r[4] or 0)<=.3*r[1])], patterns)))


def premiums(name, raw, patterns, now, cfg):
    from bisect import insort
    day=86400
    rows=premium_rows(name, raw, patterns, now)
    copies=rules.latest_float_copies([r for r in rows if r[0]>=now-365*day])
    if sum(t>=now-90*day for t,*_ in copies)<MIN_COPIES:
        return
    week=[r for r in copies if r[0]>=now-7*day]
    if not week:return
    ordinary=week if len(week)>=10 else [r for r in copies if r[0]>=now-30*day]
    if len(ordinary)<10:return
    base=median_low([r[1] for r in ordinary])
    # Prices at the same timestamp never enter each other's baseline.
    prices=[]
    ratios={}
    left=right=0
    for row in rows:
        t=row[0]
        while rows[right][0]<t:
            insort(prices,rows[right][1])
            right+=1
        while left<right and rows[left][0]<t-30*day:
            prices.pop(bisect_left(prices,rows[left][1]))
            left+=1
        if len(prices)>=10:
            ratios[row]=row[1]/prices[(len(prices)-1)//2]
    copies.sort(key=lambda r:r[2])
    xs=[r[2] for r in copies]
    low,high=next(bounds for suffix,bounds in WEAR_LIMITS.items() if name.endswith(suffix))
    for f in sorted({r[2] for r in week}):
        width=rules.float_deal_window(name,f,scale=cfg.get("float_deal_width_scale",2))
        if not width:continue
        lo,hi=max(low,round(f-width/2,8)),min(high,round(f+width/2,8))
        if lo>=hi:continue
        near=copies[bisect_left(xs,lo):bisect_right(xs,hi)]
        if len(near)<5:continue
        vals=[(ratios[r],r[0]) for r in near if r in ratios]
        if len(vals)<5:continue
        hits=[t for v,t in vals if v>=1.05]
        if len(hits)*5<len(vals)*3 or max(hits)-min(hits)<14*day or max(hits)<now-30*day:continue
        days=len({(t+10800)//day for v,t in vals})
        premium=median_low([v for v,t in vals])
        if days<3 or premium<1.10:continue
        recent=[r for r in near if r[0]>=now-14*day]
        fresh=[r for r in recent if r[0]>=now-7*day]
        sample=fresh if len(fresh)>=3 else recent
        sell=min(median_low([r[1] for r in a]) for a in (sample,fresh)) if len(sample)>=3 else None
        # A historical premium alone does not imply a sale price today.
        if sell is not None and sell<=base:sell=None
        yield lo,hi,sell,len(fresh),len(recent),days,base,round(10000*(premium-1)),len(hits),len(vals),min(hits),max(hits),f


def liquid_targets(cfg, wanted, patterns, history, asks, now, count, offset, *, bands=None, quotes=None):
    factor=csfloat_net_factor(cfg)
    minimum=round(100*rules.float_min_buy(cfg))
    ranked=[]
    for name in sorted(wanted & history.keys()):
        if not has_wear(name) or "Doppler" in name:continue
        best=None
        for lo,hi,sell,w,m,days,base,*evidence in premiums(name,history[name],patterns,now,cfg):
            cents=round(sell*100) if sell else None
            cap=buy_cap(cents/100,factor,cfg) if cents else -1
            if quotes is not None:
                quotes.setdefault(name,[]).append([lo,hi,cents,cap if cap>=minimum else None,w,m,days,round(100*base),*evidence])
            if cap<minimum:continue
            if bands is not None:
                bands.setdefault(name,[]).append((lo,hi,cap))
            ask=(asks.get(name) or {}).get("float_ask") or base
            score=(round(cap/(ask*100),4),w,m,-lo)
            if best is None or score>best[0]:
                best=(score,dict(market_hash_name=name,sort_by="lowest_price",tag="float_target",
                                 min_float=lo,max_float=hi,min_price=minimum,max_price=cap))
        if best and not name.startswith(("Souvenir ", "StatTrak", "★ StatTrak")):ranked.append(best)
    ranked.sort(key=lambda pair:pair[0],reverse=True)
    pool=[job for _,job in ranked[:LIQUID_POOL_SIZE]]
    if not pool:return []
    start=offset%len(pool)
    return (pool[start:]+pool[:start])[:count]



def liquid_plan(cfg, wanted, patterns, history, asks, now, size, offset, phase=0, *, fast=None):
    schedule = [LIQUID_CYCLE[(phase+i)%20] for i in range(size)]
    count = schedule.count("T")
    targets = iter(liquid_targets(cfg,wanted,patterns,history,asks,now,count,offset,bands=fast.bands if fast else None) if count or fast else ())
    jobs = []
    for letter in schedule:
        target = next(targets,None) if letter=="T" else None
        if target:
            if fast:
                target["_window"] = [target["min_float"],target["max_float"]]
            # Keep the sales-derived ceiling. Narrow float searches returned no listings.
            target.pop("min_float", None)
            target.pop("max_float", None)
            target["tag"] = "float_target_price"
            jobs.append(target)
            continue
        sort = "most_recent"
        jobs.append(dict(sort_by=sort, tag=sort, resume=True,
                         min_price=int(100*cfg.get("csfloat_scan_min_usd",1)),
                         max_price=int(100*(cfg.get("csfloat_scan_max_usd") or cfg["filters"]["max_price"]))))
    return jobs
