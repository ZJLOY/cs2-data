"""Budget history per response. Keep private portfolio requests in the private collector."""
from collections import Counter, deque
from day_clock import Quota

DAY = 86400
# 19 public slots per 20 combined requests. Portfolio is served privately.
CYCLE = "EOLPOLOPEOLOPOEOLPO"  # stale 8, liquid 4, patterns 4, external 3


class HistoryBudget(Quota):
    def __init__(self, floor, data, now, auxiliary=False, *, probe=False, automatic=False):
        super().__init__(floor, auxiliary=auxiliary)
        self.trace = data["history_limits"] = [r for r in data.get("history_limits",[])
                                                if r[0] > now-7*DAY][-24999:]
        self.probe = probe and not auxiliary
        self.automatic = automatic and not (probe or auxiliary)
        self.lowest = float("inf")
        self.windows = {}
        self.recent = Counter(r[2] for r in self.trace if r[0]>now-1500 and r[1] is not None)

    def observe(self, remaining, reset, now):
        super().observe(remaining,reset,now)
        self.trace.append([int(now),remaining,self.reset,self.used])
        if remaining is None or remaining <= self.base or not self.reset or not 0<self.reset-now<=DAY:
            self.limit = self.used
            return
        if self.automatic:
            # One overall ceiling. Never sum balances across reported windows.
            self.lowest=min(self.lowest,remaining)
            ceiling=50
            if self.lowest<100:
                ceiling=self.used
            elif self.lowest<150:
                ceiling=20
            elif self.used>=50 and self.lowest>=200:
                ceiling=60
            self.limit=max(self.used,min(ceiling,self.used+remaining-self.base))
            self.floor=max(self.base,remaining+self.used-self.limit)
            return
        # A manual sample measures one batch, not sustainable daily throughput.
        # Avoid consuming the regular reserve even when reset times alternate.
        if self.probe:
            self.limit = self.used if remaining<100 else 50
            self.floor = max(self.base,remaining+self.used-self.limit)
            return
        # Different reset timestamps can be interleaved within seconds.
        # Never add balances together or treat a different timestamp as a refill.
        window = self.windows.setdefault(self.reset,dict(used=0,last=None,cap=20))
        window["used"] += 1
        used = window["used"] + self.recent[self.reset]
        paced = max(1,(remaining+used-self.base)//self.divisor)
        fall = window["last"] is not None and remaining < window["last"]-3
        window["last"] = remaining
        if window["used"]==1 and not self.auxiliary and remaining>=470:
            window["boost"] = 15
        if fall or remaining<450:
            window["boost"] = 0
        cap = min(window["cap"],max(paced,window.get("boost",0)))
        window["cap"] = cap
        room = min(cap-used, remaining-self.base)
        ceiling = 9 if self.auxiliary else 15
        if (not self.auxiliary and len(self.windows)>=2 and
                all(x["last"]>=100 for x in self.windows.values())):
            ceiling = 20
        if any(x["last"]<100 for x in self.windows.values()):
            ceiling = min(ceiling,9)
        self.limit = max(self.used,min(ceiling,self.used+room))
        self.floor = max(self.base,remaining+self.used-self.limit)

    def limited(self, now):
        self.trace.append([int(now),0,None,self.used+1])
        self.limit = self.used


def plan(names,data,now,external,patterns,pattern_order,offset=0,*,size=20,daily=False):
    fetched=data.get("fetched",{})
    windows=data.get("history_windows",{})
    journal=data.get("sale_journal",{})
    retry=data.get("retry_after",{})
    def allowed(n):
        return not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak")) and retry.get(n,0)<=now
    age=lambda n: now-fetched.get(n,0)
    def risk(n):
        span=windows.get(n) or 3*DAY
        checks=journal.get(n,{}).get("checks",[])
        return (bool(checks and checks[-1].get("gap")),age(n)/span)
    def cooldown(n):
        span = windows.get(n) or 3*DAY
        checks = journal.get(n,{}).get("checks",[])
        # Revisit early only when pages fill rapidly or a gap was observed.
        if risk(n)[0] or (span<=6*3600 and checks and checks[-1].get("added",0)>=10):
            return 3600
        return 6*3600
    names=list(dict.fromkeys(n for n in names if allowed(n)))
    # Rotate through eligible names only. Do not query obsolete or excluded items.
    eligible=set(names)
    old=sorted((n for n in names if age(n)>=DAY),key=lambda n:(-age(n),n))
    liquid=sorted((n for n in names if age(n)>=cooldown(n) and
                   (risk(n)[0] or 0<windows.get(n,0)<=2*DAY)),key=lambda n:(risk(n),n),reverse=True)
    # Stable name ordering used to send the same fallback names first after cooldown.
    active_order = list(dict.fromkeys(pattern_order))
    fallback_patterns = sorted(set(patterns)-set(active_order),key=lambda n:(-age(n),n))
    queues=dict(O=deque(old),L=deque(liquid),
                P=deque(n for n in active_order+fallback_patterns
                        if n in eligible and age(n)>=6*3600),
                E=deque(n for n in external if n in eligible and age(n)>=cooldown(n)))
    # When a day of work is overdue, dedicate up to 9 of 10 slots to
    # the oldest eligible names. Keep the others for imminent page gaps.
    overdue = min(9, (len(old)*10+2349)//2350) if daily else 0
    fallback=deque(n for n in names if age(n)>=6*3600)
    seen=set()
    result=[]
    labels={}
    # Two extra active-seed checks per 50, paid from ordinary slots only.
    # No extra requests or changes to retry_after, stale guarantees or rate limits.
    active = set(active_order)
    boosts = 0
    for i in range(size):
        target=CYCLE[(offset+i)%len(CYCLE)]
        if overdue>=8 and i%10==9:
            # Rotate scarce slots even if the offset repeats on every full pass.
            target=("E","P","L","L","E","P")[i//10%6]
        elif overdue and i%10<overdue and queues["O"]:
            target="O"
        elif (daily and overdue < 8 and target == "O" and boosts < min(2,1+i//25)
              and any(n in active and n not in seen for n in queues["P"])):
            target="P"
            boosts += 1
        pools=[(target,queues[target]),("O",queues["O"]),("L",queues["L"]),("other",fallback)]
        if overdue>=8 and i%10==9:
            pools=[(k,queues[k]) for k in (target,"L","P","E")]+pools[1:]
        for label,pool in pools:
            while pool and pool[0] in seen: pool.popleft()
            if pool:
                name=pool.popleft()
                seen.add(name)
                labels[name]=label
                result.append(name)
                break
    return result,labels


def report(data,now,order,labels):
    journal=data.get("sale_journal",{})
    ok=[n for n,r in journal.items() for e in r.get("checks",[]) if e["received"]>=now-DAY and e["ok"]]
    return dict(calls24=len(ok),unique24=len(set(ok)),
                groups=dict(Counter(labels.get(n,"other") for n in order)),
                older7d=sum(data["fetched"].get(n,0)<now-7*DAY for n in data["sales"]))
