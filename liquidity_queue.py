"""Mix only eligible history requests. Keep reserved pattern positions intact."""
from collections import deque
from statistics import median_low
import float_rules as rules

DAY = 86400
CYCLE = (0,0,1,0,0,0,2,0,0,0,0,0,1,0,0,0,0,1,0,0)


def tier(name, history, patterns, now, offers):
    rows = rules.latest_float_copies(rules.plain_sale_rows(name, [
        r[:4] for r in history if now-28*DAY <= r[0] < now and r[1] and r[2] is not None
        and str(r[3]).isdigit() and (len(r)<5 or (r[4] or 0)<=.3*r[1])], patterns))
    week = [r for r in rows if r[0]>=now-7*DAY]
    if not week or 'Doppler' in name:
        return 2
    if len(rows)>=200:
        centers = [offer[1] for _,offer in offers if offer[1] is not None][:5]
        for f in centers or [max(week)[2]]:
            radius = (rules.float_deal_window(name,f,scale=2) or 0)/2
            batches = {}
            for ts,p,x,_ in week:
                if radius and abs(x-f)<=radius:
                    batches[ts] = min(p,batches.get(ts,p))
            if len(batches)<5:
                continue
            target = median_low(batches.values())
            hits = [ts for ts,p in batches.items() if p>=target]
            if len(hits)>=5 and len({(ts+10800)//DAY for ts in hits})>=2:
                return 0
    return 1 if len(week)>=5 and 4*len(week)>len(rows) else 2


def mix(names, sales, patterns, reserved, now, checks, labels):
    pools = [deque() for _ in range(3)]
    for name in names:
        if name not in reserved:
            group = tier(name,sales.get(name,()),patterns,now,checks.get(name,()))
            labels[name] = group
            pools[group].append(name)
    result = []
    pos = 0
    for name in names:
        if name in reserved:
            result.append(name)
            continue
        bucket = pools[CYCLE[pos%len(CYCLE)]]
        if not bucket:
            bucket = next(pool for pool in pools if pool)
        result.append(bucket.popleft())
        pos += 1
    return result
