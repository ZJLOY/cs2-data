"""Prospective CSFloat audit. The original sales arrays retain their schema."""
import hashlib
from datetime import datetime
import os
import time

DAY = 86400


def seconds(value):
    try:
        if isinstance(value, (int, float)):
            return float(value)
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return d.timestamp() if d.tzinfo else None
    except (ValueError, OverflowError, OSError):
        return None


class Page(list):
    def __init__(self, raw):
        super().__init__()
        self.received = time.time()
        self.events = []
        for s in raw:
            item = s.get("item") or {}
            self.events.append([str(s.get("id") or ""), s.get("sold_at"), self.received,
                                s.get("created_at"), s.get("price"), item.get("float_value"),
                                item.get("paint_seed")])


def trial(data, names, protected, now):
    """Split eligible titles within rank blocks, leave all reserved slots in place."""
    order = list(dict.fromkeys(names))
    slots = [i for i,n in enumerate(order) if n not in protected and not n.startswith("Souvenir ")
             and data.get("retry_after",{}).get(n,0)<=now and data["fetched"].get(n)]
    arms = {}
    def urgency(n):
        span = data.get("history_windows",{}).get(n) or 86400
        return (now-data["fetched"][n])/max(1,span)
    for start in range(0,len(slots),200):
        block = slots[start:start+200]
        block = block[:len(block)//2*2]
        old, new = [], []
        for a,b in zip(block[::2],block[1::2]):
            x,y = order[a],order[b]
            if hashlib.sha256(f"{now}:{x}".encode()).digest()[0]%2:
                x,y = y,x
            old.append(x)
            new.append(y)
        new.sort(key=urgency,reverse=True)
        for i,(x,y) in enumerate(zip(old,new)):
            pair = f"{now}-{start+i}"
            arms[x],arms[y] = ("old",pair),("urgent",pair)
            j,k = block[2*i:2*i+2]
            order[j],order[k] = (x,y) if (now+i)%2 else (y,x)
    return order, arms


def record(data,name,page,previous,added,arm,now):
    journal = data.setdefault("sale_journal",{}).setdefault(name,{})
    events = journal.setdefault("events",{})
    checks = journal.setdefault("checks",[])
    raw = getattr(page,"events",[])
    timestamps = [seconds(e[1]) for e in raw]
    valid = [s for s in timestamps if s is not None]
    gap = None
    if previous and page is not None:
        if len(raw)<40:
            gap = False
        elif len(valid)==len(raw):
            gap = min(valid)>previous
    new_ids = 0
    for event in raw:
        key = event[0] or "missing-"+hashlib.sha256(str(event[1:2]+event[3:]).encode()).hexdigest()[:20]
        if key not in events:
            new_ids += int(bool(event[0]))
            events[key] = event
        elif seconds(events[key][1]) is None and seconds(event[1]) is not None:
            events[key] = event
    check = dict(received=now,previous=previous,ok=page is not None,rows=len(raw),
                 missing_sold=len(raw)-len(valid),missing_id=sum(not e[0] for e in raw),
                 oldest=min(valid,default=None),gap=gap,added=added,new_ids=new_ids,
                 arm=arm[0],pair=arm[1],source="cloud" if os.getenv("GITHUB_ACTIONS") else "pc")
    checks.append(check)
    journal["checks"] = [c for c in checks if c["received"]>=now-30*DAY]
    if gap:
        print(f"Possible history gap: {name}, previous={previous}, oldest={min(valid)}")


def stats(data):
    pairs = {}
    for entry in data.get("sale_journal",{}).values():
        for c in entry["checks"]:
            if c["pair"]:
                pairs.setdefault(c["pair"],{})[c["arm"]]=c
    out = {}
    for arm in ("old","urgent"):
        rows = [p[arm] for p in pairs.values() if len(p)==2]
        known = [r for r in rows if r["gap"] is not None]
        out[arm] = dict(requests=len(rows),errors=sum(not r["ok"] for r in rows),
                        added100=round(100*sum(r["added"] for r in rows)/len(rows),2) if rows else None,
                        eligible=len(known),gaps=sum(r["gap"] for r in known),
                        gap_pct=round(100*sum(r["gap"] for r in known)/len(known),2) if known else None)
    return out
