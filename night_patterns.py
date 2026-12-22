"""Extra public pattern coverage inside the existing, serialized cloud publication."""
import os
import time

import harvest
import sources
from float_rules import pattern_base


def enabled(now):
    return 0 <= now.hour < 8


def jobs(catalog, index, cursor, priority, budget):
    bases = sorted(b for b in catalog if b in index and len(index[b]) >= 2)
    if not bases:
        return []
    hot = list(dict.fromkeys(pattern_base(n) for n in priority if pattern_base(n) in index))
    hot = [b for b in hot if b in catalog]
    def rotate(items, offset):
        n = offset % len(items) if items else 0
        return items[n:] + items[:n]
    result = []
    for base in dict.fromkeys(rotate(hot, cursor*2)[:2]+rotate(bases, cursor)):
        seeds = sorted({int(s) for group in catalog[base] for s in group['seeds']})
        if not seeds:
            continue
        chunks = [seeds[i:i+40] for i in range(0,len(seeds),40)]
        selected = chunks[cursor % len(chunks)]
        di,pi = index[base][:2]
        result.append(dict(def_index=di, paint_index=pi, paint_seed=','.join(map(str,selected)),
                           max_price=round(100*budget), sort_by='lowest_price',tag='hunt'))
        if len(result)==3:
            break
    return result


def search(state, catalog, lots, info, budget, key, deadline):
    cursor = state.get('night_cursor',0)
    batch = jobs(catalog,state.get('cf_idx',{}),cursor,state.get('night_priority',[]),budget)
    audit = dict(ts=int(time.time()), available=bool(key), requests=0, unique_lots=0,
                 history_requests=0, history_updated=0, added=0)
    if not batch or not key:
        return audit
    found, result = sources.csfloat_lots(batch,key,reserve=40,require_quota=True,
        deadline=deadline,max_requests=3,log=lambda *_:None)
    audit['requests']=result['requests']
    audit['limited']=bool(result.get('rate_limited'))
    if result['requests']:
        state['night_cursor']=cursor+1
    seen={str(x[4]) for book in lots.values() for x in book}
    for name,offers in found.items():
        valid={int(s) for g in catalog.get(pattern_base(name),[]) for s in g['seeds']}
        for offer in offers:
            lid=str(offer[4])
            if lid in seen or offer[2] not in valid or name.startswith('Souvenir '):
                continue
            seen.add(lid)
            lots.setdefault(name,[]).append(offer)
            audit['unique_lots']+=1
            for field in ('pred','created','details','tags'):
                if lid in result.get(field,{}):
                    info.setdefault(field,{})[lid]=result[field][lid]
    return audit


class Reserve:
    def __init__(self):
        self.stop=False
    def observe(self,left,reset,now):
        self.stop=left is None or left<=40
    def exhausted(self):
        return self.stop


def history_names(data, catalog, priority, now, excluded):
    fetched=data.get('fetched',{})
    others=sorted(data.get('sales',{}), key=lambda n:(fetched.get(n,0),n))
    return [n for n in dict.fromkeys(list(priority)+others)
            if n not in excluded and not n.startswith('Souvenir ') and pattern_base(n) in catalog
            and now-fetched.get(n,0)>=21600 and data.get('retry_after',{}).get(n,0)<=now]


def extra_history(data,catalog,priority,now,excluded,deadline,key,audit):
    if not key or audit.get('limited'):
        return
    names=history_names(data,catalog,priority,now,excluded)[:3]
    requested=set()
    count,added,_=harvest.collect_sales(data,names,deadline,3,attempted=requested,
        bonus=True,quota=Reserve(),api_key=key)
    excluded.update(requested)
    audit.update(history_requests=len(requested),history_updated=count,added=added)


if __name__=='__main__':
    import day
    state=day.load('day_state.json',{})
    catalog=day.load('pat_db.json.gz',{})['db']
    data=harvest.load_sales()
    key=os.environ['CSFLOAT_PATTERN_KEY']
    assert key and key!=harvest.KEY
    now=int(time.time())
    audit=search(state,catalog,{}, {},300,key,now+90)
    extra_history(data,catalog,[],now,set(),now+150,key,audit)
    print('Non-publishing pattern check',audit)
    if not audit['requests'] or not audit['history_updated']:
        raise SystemExit(1)
