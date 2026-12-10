"""Подбор диапазонов float для проверки недорогих лотов CSFloat."""
from bisect import bisect_left, bisect_right
from math import ceil, floor
from statistics import median_low


ARMS = ("best_deal", "float_target")
WEAR_SUFFIXES = ("(Factory New)", "(Minimal Wear)", "(Field-Tested)", "(Well-Worn)", "(Battle-Scarred)")


def has_wear(name):
    return name.endswith(WEAR_SUFFIXES)


def csfloat_net_factor(cfg):
    return (1 - cfg.get("fees", {}).get("csfloat", 0.02)) * (
        1 - cfg.get("withdraw_fees", {}).get("csfloat", 0.025))


def history_priority(cfg, lots, wanted, market, history, fetched, now, every, limit=15, *,
                     near_first=False, rare_seeds=None):
    """Названия с недорогими активными лотами и нехваткой свежих аналогов."""
    ranked = history_lot_scores(cfg, lots, wanted, market, history, fetched, now, every,
                                near_first=near_first, rare_seeds=rare_seeds)
    return sorted(ranked, key=lambda name: ranked[name][0][0], reverse=True)[:limit]


def history_lot_scores(cfg, lots, wanted, market, history, fetched, now, every, *,
                       near_first=False, rare_seeds=None):
    """По каждому наименованию возвращает подходящие лоты и их приоритет."""
    net = csfloat_net_factor(cfg)
    min_usd = cfg.get("float_confirm_min_usd", 3)
    min_roi = cfg.get("float_confirm_min_roi", 0.10)
    min_sales = cfg.get("float_confirm_min_sales", 5) if near_first else cfg.get("float_deal_min_sales", 3)
    recent = now - 7 * 86400
    older = now - 14 * 86400
    ranked = {}
    for name in sorted(lots.keys() & wanted):
        if "Doppler" in name or now - fetched.get(name, 0) < every:
            continue
        rare = (rare_seeds or {}).get(name, ())
        typical = market.get(name, {}).get("m7") or market.get(name, {}).get("m30")
        sales = [(ts, price, fl, seed) for ts, price, fl, seed, *extra in history.get(name, ())
                 if older <= ts <= now and fl is not None and seed not in rare
                 and (not extra or (extra[0] or 0) <= 0.3 * price)]
        for row in lots[name]:
            price, fl, *details = row
            if fl is None or not cfg["filters"]["min_price"] <= price <= cfg["filters"]["max_price"]:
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
            if profit > min_usd and profit >= min_roi * price:
                depth = len(close) if near_first else bool(close)
                score = (depth, profit, market.get(name, {}).get("v30") or 0, -fetched.get(name, 0))
                ranked.setdefault(name, []).append((score, row))
    for matches in ranked.values():
        matches.sort(key=lambda match: match[0], reverse=True)
    return ranked


def target_jobs(cfg, wanted, patterns, history, asks, now, count, offset):
    """По одному диапазону с недавними сравнимыми продажами на название."""
    net_factor = csfloat_net_factor(cfg)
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
            net = prices[(len(prices) - 1) // 3] * net_factor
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
