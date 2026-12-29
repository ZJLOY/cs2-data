"""Fast listing triage only. Final prices and approval stay in the analyzer."""
import json
import random
import time
import urllib.error

import cf_trial
import float_rules as rules


def widen(job):
    """Expand retrieval only. Preserve the sales window, cap and wear in the audit."""
    result = dict(job)
    name = job["market_hash_name"]
    lo, hi = job["min_float"], job["max_float"]
    left, right = next(limits for suffix, limits in cf_trial.WEAR_LIMITS.items() if name.endswith(suffix))
    bounds = rules.skin_float_bounds().get(rules.pattern_base(name), (0, 1))
    pad = (hi-lo)/2
    result.update(min_float=round(max(left,bounds[0],lo-pad),8),
                  max_float=round(min(right,bounds[1],hi+pad),8),
                  _window=[lo,hi], tag="float_target_wide")
    return result


def recent_slot(queue):
    return next((i for i in reversed(range(len(queue))) if isinstance(queue[i],dict)
                 and queue[i].get("tag")=="most_recent"),None)


def retryable(error):
    code = getattr(error, "code", None)
    if code is not None:
        return code in (500,502,503,504)
    return isinstance(error,(TimeoutError,ConnectionError,urllib.error.URLError))


def delay():
    time.sleep(1.0 + random.random())


class Scan:
    def __init__(self, previous, now, checks=1):
        self.seen = {lid:v for lid,v in previous.items() if v[1]>=now-3*86400}
        self.bands = {}
        self.checks = checks
        self.pending = {}
        self.checked = set()
        self.retries = 0

    def annotate(self,page,job,params,cursor,info):
        page["left"] = info.get("left")
        page["reset"] = info.get("reset")
        if page["method"]=="most_recent":
            page["first"] = not cursor
        if page["method"]=="highest_discount":
            page["category"]=params.get("category")
            new, drops = [], {}
            for lid,price in page["prices"].items():
                before = self.seen.get(lid)
                if before is None:
                    new.append(lid)
                elif price < before[0]:
                    drops[lid] = before[0]
                self.seen[lid] = [price,page["ts"]]
            page.update(new_ids=new, dropped_from=drops)
        if page["method"] in ("float_target_price","float_target_wide"):
            page.update(name=params["market_hash_name"],cap=params["max_price"],
                        window=job.get("_window"),query=[params.get("min_float"),params.get("max_float")])

    def inspect(self,page,items,queue,info):
        """Use one of the remaining deep pages for a live ask check on a cache hit."""
        if page["method"] not in ("most_recent","highest_discount","float_target_price","float_target_wide"):
            return
        hits = []
        watched = set(page.get("new_ids",())) | set(page.get("dropped_from",{}))
        for lid,(name,x) in items.items():
            if x is None or name not in self.bands:
                continue
            price = page["prices"][lid]
            cap = max((c for lo,hi,c in self.bands[name] if lo<=x<=hi),default=0)
            if price<=cap:
                hits.append((lid in watched,cap-price,lid,name,price))
        page["shortlist"] = [row[2] for row in hits]
        if not hits or self.checks<=0:
            return
        slot=recent_slot(queue)
        if slot is None:
            return
        for _,_,lid,name,price in sorted(hits,reverse=True):
            if name in self.checked or name in info["done"]:
                continue
            self.checks-=1
            self.checked.add(name)
            self.pending[name]=(lid,price,page["ts"])
            queue.pop(slot)
            queue.insert(0,(name,"lowest_price"))
            break

    def finish(self,page,name):
        if name in self.pending:
            lid,price,stamp=self.pending.pop(name)
            page.update(method="fast_verify",name=name,lot=lid,observed=stamp,
                        expected=price,actual=page["prices"].get(lid))

    def summary(self,info):
        pages=info.get("pages_audit",())
        return dict(names=len(self.bands),bands=sum(map(len,self.bands.values())),
                    first=sum(bool(p.get("first")) for p in pages),
                    hits=len({lid for p in pages for lid in p.get("shortlist",())}),
                    checks=sum(p["method"]=="fast_verify" for p in pages),
                    new=sum(len(p.get("new_ids",())) for p in pages),
                    drops=sum(len(p.get("dropped_from",{})) for p in pages),
                    retries=self.retries, errors=len(info.get("request_errors",())))


def read_cache(path):
    try:
        return json.loads(path.read_text(encoding="utf8"))
    except (OSError,ValueError):
        return {}


def write_cache(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".new")
    tmp.write_text(json.dumps(value,ensure_ascii=False,separators=(",",":")),encoding="utf8")
    tmp.replace(path)
