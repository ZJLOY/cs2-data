"""Подбор диапазонов float для проверки недорогих лотов CSFloat."""
from bisect import bisect_left, bisect_right
from math import ceil, floor


ARMS = ("best_deal", "float_target")


def target_jobs(cfg, wanted, patterns, history, asks, now, count, offset):
    """По одному диапазону с недавними сравнимыми продажами на название."""
    fee = 1 - (1 - cfg.get("fees", {}).get("csfloat", 0.02)) * (
        1 - cfg.get("withdraw_fees", {}).get("csfloat", 0.025))
    min_usd = cfg.get("float_confirm_min_usd", 3)
    min_roi = cfg.get("float_confirm_min_roi", 0.10)
    min_sales = cfg.get("float_deal_min_sales", 3)
    limits = cfg["filters"]
    oldest = now - 7 * 86400
    targets = []
    for name in sorted(wanted & history.keys()):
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
            if not radius:
                continue
            left = bisect_left(values, fl - radius)
            right = bisect_right(values, fl + radius)
            if right - left < min_sales:
                continue
            prices = sorted(price for _, price in ordered[left:right])
            net = prices[(len(prices) - 1) // 3] * (1 - fee)
            cap = min(ceil((net - min_usd) * 100) - 1, floor(net * 100 / (1 + min_roi)),
                      int(limits["max_price"] * 100))
            if cap < limits["min_price"] * 100:
                continue
            score = (round(cap / (100 * ask), 6), len(prices), -fl)
            if best is None or score > best[0]:
                best = (score, {"market_hash_name": name, "sort_by": "lowest_price", "tag": "float_target",
                                "min_float": round(fl - radius, 8), "max_float": round(fl + radius, 8),
                                "min_price": int(limits["min_price"] * 100), "max_price": cap})
        if best:
            targets.append(best)
    targets.sort(key=lambda pair: pair[0], reverse=True)
    # Держим приоритет на верхней части списка и перебираем её между проходами.
    pool = [job for _, job in targets[:max(12, count * 4)]]
    if not pool:
        return []
    start = offset % len(pool)
    return (pool[start:] + pool[:start])[:count]
