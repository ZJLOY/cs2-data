"""Seven days of per-source observations. Shared histories count once per source."""
from collections import Counter
import cf_trial
import float_rules
from history_lab import estimate


def record(state, now, counts):
    good = state.setdefault("source_last_good", {})
    result = {}
    for key,count in counts.items():
        if count:
            good[key] = now
        result[key] = dict(count=count, last_good=good.get(key),
                           age_seconds=now-good[key] if key in good else None)
        if not count:
            print(f"::warning::{key} returned no usable data this round")
    return result


def measure(state,now,external,before,after,patterns,cfg,pins,order,pattern_names,baseline=None):
    fee = 1-cf_trial.csfloat_net_factor(cfg)
    counters = {k:Counter() for k in ("Lis-Skins","Market.CSGO")}
    for name,item in external.items():
        seen = set()
        for price,f,seed,lid,key in item["offers"]:
            if key not in counters or (key,lid) in seen: continue
            stats = counters[key]
            if key not in seen:
                stats["candidates"] += 1
                stats["requests"] += int(item["attempted"])
                stats["updated"] += int(item["updated"])
                seen.add(key)
            seen.add((key,lid))
            if not item["updated"]: continue
            row = (price,f,seed)
            def evaluate(history):
                z = estimate(name,row,history.get(name,()),patterns,now)
                return bool(z),bool(z and float_rules.float_deal_profit(z[1],price,fee,cfg) is not None)
            old,new = evaluate(before),evaluate(after)
            stats["new_prices"] += int(new[0] and not old[0])
            stats["new_margin_signals"] += int(new[1] and not old[1])
            stats["lost_margin_signals"] += int(old[1] and not new[1])
    counters["queue"] = dict(pattern_requests=len(pattern_names.intersection(order)),
                              reserved_used=len(set(pins).intersection(order)),calls=len(order))
    if baseline is not None:
        # Protected pattern positions survive urgency sorting and liquidity mixing.
        old = pattern_names.intersection(baseline[:len(order)])
        current = pattern_names.intersection(order)
        counters["queue"].update(previous_pattern_slots=len(old),
                                 displaced_patterns=len(old-current),
                                 added_patterns=len(current-old))
    rows = [r for r in state.get("external_rounds",[]) if now-604800<r[0]<now]
    rows.append([now,counters])
    state["external_rounds"] = rows
    totals = {k:Counter() for k in counters}
    for _,data in rows:
        for key,stats in data.items(): totals[key].update(stats)
    rates = {key:{k:round(100*values[k]/values["requests"],2) for k in
                  ("new_prices","new_margin_signals","lost_margin_signals")}
             for key,values in totals.items() if values.get("requests")}
    state["external_week"] = dict(since=rows[0][0],rounds=len(rows),totals=totals,per100=rates)
    print("External checks",dict(counters))
